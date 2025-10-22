import bpy
from bpy.types import Panel, Operator, PropertyGroup, UIList
from bpy.props import (
    CollectionProperty, StringProperty, IntProperty, BoolProperty,
    EnumProperty, PointerProperty
)

# -------------------------
# Utils
# -------------------------

def collect_images_from_object(obj):
    """Return a set of bpy.types.Image used by object's material node trees."""
    images = set()
    if obj is None:
        return images

    for slot in obj.material_slots:
        mat = slot.material
        if not mat or not mat.use_nodes:
            continue
        for node in mat.node_tree.nodes:
            if node.type == 'TEX_IMAGE' and node.image:
                img = node.image
                # skip UDIM/tiled
                if getattr(img, "source", "") == 'TILED':
                    continue
                images.add(img)
    return images


def clamp_size_keep_aspect(w, h, max_side):
    if max(w, h) <= max_side:
        return w, h
    if w >= h:
        new_w = max_side
        new_h = max(1, round(h * (max_side / w)))
    else:
        new_h = max_side
        new_w = max(1, round(w * (max_side / h)))
    return int(new_w), int(new_h)


def safe_scale_image(img, new_w, new_h, allow_packed=False):
    if img is None:
        return False, "No image"
    if (img.packed_file is not None) and (not allow_packed):
        return False, "Skipped (packed)"
    try:
        img.scale(new_w, new_h)
        img.update()
        return True, "Resized"
    except Exception as e:
        return False, f"Failed: {e}"


# -------------------------
# Data for UI
# -------------------------

class TR_Item(PropertyGroup):
    image_name: StringProperty(name="Image")
    before_size: StringProperty(name="Before")
    after_size: StringProperty(name="After")
    status: StringProperty(name="Status")


class TR_Props(PropertyGroup):
    target_size: EnumProperty(
        name="Target",
        items=[
            ('256', "256", "Clamp max side to 256"),
            ('512', "512", "Clamp max side to 512"),
            ('1024', "1024", "Clamp max side to 1024"),
            ('2048', "2048", "Clamp max side to 2048"),
            ('4096', "4096", "Clamp max side to 4096"),
        ],
        default='1024'
    )
    include_packed: BoolProperty(
        name="Affect packed images",
        description="Allow resizing packed images (embedded in .blend)",
        default=False
    )
    items: CollectionProperty(type=TR_Item)
    active_index: IntProperty(name="Active Item", default=0)


# -------------------------
# UI List
# -------------------------

class TR_UL_List(UIList):
    bl_idname = "TR_UL_List"

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        if self.layout_type in {'DEFAULT', 'COMPACT'}:
            row = layout.row(align=True)
            row.label(text=item.image_name, icon='IMAGE_DATA')
            row.label(text=item.before_size)
            row.label(text=item.after_size)
            row.label(text=item.status)
        elif self.layout_type in {'GRID'}:
            layout.alignment = 'CENTER'
            layout.label(text="")


# -------------------------
# Operators
# -------------------------

class TR_OT_Scan(Operator):
    bl_idname = "tr.scan_images"
    bl_label = "Scan Images"
    bl_description = "Scan active object's materials for images and list their sizes"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        props = context.scene.tr_props
        props.items.clear()
        props.active_index = 0

        obj = context.view_layer.objects.active
        if obj is None:
            self.report({'WARNING'}, "No active object")
            return {'CANCELLED'}

        images = sorted(list(collect_images_from_object(obj)), key=lambda i: i.name.lower())

        if not images:
            self.report({'INFO'}, "No images found on active object's materials")
            return {'FINISHED'}

        for img in images:
            item = props.items.add()
            item.image_name = img.name
            item.before_size = f"{int(img.size[0])}x{int(img.size[1])}"
            item.after_size = "-"
            item.status = "Pending"

        self.report({'INFO'}, f"Found {len(images)} image(s)")
        return {'FINISHED'}


class TR_OT_Resize(Operator):
    bl_idname = "tr.resize_images"
    bl_label = "Resize (Downscale)"
    bl_description = "Downscale images to the chosen target (max side), keeping aspect. Skips smaller images."
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        props = context.scene.tr_props
        obj = context.view_layer.objects.active
        if obj is None:
            self.report({'WARNING'}, "No active object")
            return {'CANCELLED'}

        max_side = int(props.target_size)
        images = {i.name: i for i in collect_images_from_object(obj)}
        if not images:
            self.report({'INFO'}, "No images found")
            return {'CANCELLED'}

        txt = bpy.data.texts.get("TextureResizeReport") or bpy.data.texts.new("TextureResizeReport")
        txt.clear()
        txt.write(f"# Texture Resize Report (object: {obj.name})\n")
        txt.write(f"Target max side: {max_side}\n")
        txt.write(f"Affect packed: {props.include_packed}\n\n")
        txt.write(f"{'Image':40}  {'Before':>12}  {'After':>12}  Status\n")
        txt.write("-" * 80 + "\n")

        # mapping for UI rows
        rows = {it.image_name: it for it in props.items}
        changed_count = 0

        for name, img in images.items():
            w0, h0 = int(img.size[0]), int(img.size[1])
            new_w, new_h = clamp_size_keep_aspect(w0, h0, max_side)
            status = "Skipped (<= target)"
            w1, h1 = w0, h0
            if (new_w, new_h) != (w0, h0):
                ok, msg = safe_scale_image(img, new_w, new_h, allow_packed=props.include_packed)
                status = msg
                if ok:
                    changed_count += 1
                    w1, h1 = new_w, new_h
            txt.write(f"{name:40}  {w0}x{h0:<12}  {w1}x{h1:<12}  {status}\n")

            it = rows.get(name)
            if it:
                it.after_size = f"{w1}x{h1}"
                it.status = status
            else:
                it = props.items.add()
                it.image_name = name
                it.before_size = f"{w0}x{h0}"
                it.after_size = f"{w1}x{h1}"
                it.status = status

        self.report({'INFO'}, f"Done. Resized {changed_count} image(s). See Text: TextureResizeReport")
        return {'FINISHED'}


# -------------------------
# Panel
# -------------------------

class TR_PT_Panel(Panel):
    bl_idname = "TR_PT_Panel"
    bl_label = "Texture Resize"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Tex Resize"

    def draw(self, context):
        layout = self.layout
        props = context.scene.tr_props

        col = layout.column(align=True)
        col.prop(props, "target_size", text="Target")
        col.prop(props, "include_packed")
        row = col.row(align=True)
        row.operator("tr.scan_images", icon='VIEWZOOM')
        row.operator("tr.resize_images", icon='IMAGE_ZDEPTH')

        layout.label(text="Images on Active Object:")
        layout.template_list("TR_UL_List", "", props, "items", props, "active_index", rows=6)


# -------------------------
# Register
# -------------------------

classes = (
    TR_Item,
    TR_Props,
    TR_UL_List,
    TR_OT_Scan,
    TR_OT_Resize,
    TR_PT_Panel,
)

def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Scene.tr_props = PointerProperty(type=TR_Props)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
    del bpy.types.Scene.tr_props

if __name__ == "__main__":
    register()

