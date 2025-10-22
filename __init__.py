bl_info = {
    "name": "Texture Resize (per active object)",
    "author": "Viktor Kom",
    "version": (1, 0, 1),
    "blender": (4, 0, 0),
    "location": "View3D > N-panel > Tex Resize",
    "description": "Find & resize images used by the active object's materials. Only downsizes if larger.",
    "category": "Material",
}

from . import texture_resizer


def register():
    texture_resizer.register()


def unregister():
    texture_resizer.unregister()


if __name__ == "__main__":
    register()

