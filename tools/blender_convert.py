"""
blender_convert.py
------------------
Batch-convert the six "Stone Chess" .obj pieces into clean .glb files for the
game. Run headlessly with Blender:

    blender --background --python tools/blender_convert.py

For each piece it:
  1. Imports the .obj (with its material/texture).
  2. Joins all mesh parts into one object.
  3. Rotates it upright (the source models are Z-up; we make them Y-up so they
     stand correctly in Ursina without a runtime rotation).
  4. Recenters it: centered on X/Z, resting with its base at Y = 0.
  5. Scales the WHOLE SET by one uniform factor so the king reaches a target
     height and the other pieces keep their real relative proportions.
  6. Exports a self-contained .glb (mesh + embedded texture) to assets/glb/.

The uniform scale is computed from the tallest piece (king) so every piece
uses the same factor - this preserves the real size relationships
(pawn short ... king tall).
"""

import bpy
import os
import math
from mathutils import Vector

# ---- Configuration ---------------------------------------------------------
PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(PROJECT, "assets")
OUT_DIR = os.path.join(ASSETS, "glb")

# Source .obj per piece kind (relative to assets/).
SOURCES = {
    "pawn":   "pawn/12944_Stone_Chess_Pawn_Side_A_V2_L3.obj",
    "rook":   "rook/12941_Stone_Chess_Rook_Side_A_V2_l1.obj",
    "knight": "knight/12943_Stone_Chess_Knight_Side_A_v2_l1.obj",
    "bishop": "bishop/12942_Stone_Chess_Bishop_V2_l1.obj",
    "queen":  "queen/12940_Stone_Chess_Queen_Side_A_V2_l1.obj",
    "king":   "king/12939_Stone_Chess_King_Side_A_V2_l1.obj",
}

# Target height (Blender units) for the tallest piece, the king. Every piece
# is scaled by king_target_height / king_native_height so proportions hold.
KING_TARGET_HEIGHT = 1.15


# ---- Helpers ---------------------------------------------------------------
def clear_scene():
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()
    # Purge orphaned data so repeated imports don't accumulate.
    for block in list(bpy.data.meshes):
        bpy.data.meshes.remove(block)
    for block in list(bpy.data.materials):
        bpy.data.materials.remove(block)


def import_obj(path):
    """Import an .obj and return a single joined mesh object, upright (Y-up).

    Before importing, strips the specular texture reference (map_Ks) from the
    .mtl to avoid a Blender 3.0 'Non-Color not found' error in fallback color
    management mode (headless, no OCIO config).
    """
    # Patch the .mtl to remove map_Ks (specular texture, not needed for game).
    mtl_path = path.rsplit(".", 1)[0] + ".mtl"
    if os.path.exists(mtl_path):
        with open(mtl_path, "r") as f:
            lines = f.readlines()
        patched = [l for l in lines if not l.strip().startswith("map_Ks")]
        if len(patched) != len(lines):
            with open(mtl_path, "w") as f:
                f.writelines(patched)

    before = set(bpy.data.objects)
    bpy.ops.import_scene.obj(filepath=path, axis_forward="-Z", axis_up="Y")
    new = [o for o in bpy.data.objects if o not in before]
    meshes = [o for o in new if o.type == "MESH"]
    if not meshes:
        raise RuntimeError("no mesh imported from %s" % path)

    # Join all parts into one object.
    bpy.ops.object.select_all(action="DESELECT")
    for m in meshes:
        m.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    if len(meshes) > 1:
        bpy.ops.object.join()
    return bpy.context.view_layer.objects.active


def world_bounds(obj):
    """Axis-aligned bounding box (min, max Vectors) in world space."""
    corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    mn = Vector((min(c.x for c in corners),
                 min(c.y for c in corners),
                 min(c.z for c in corners)))
    mx = Vector((max(c.x for c in corners),
                 max(c.y for c in corners),
                 max(c.z for c in corners)))
    return mn, mx


def apply_all_transforms(obj):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)


# ---- Main ------------------------------------------------------------------
def measure_native_heights():
    """Import each piece once to find its native height.

    After import the vertical axis is Blender Z, but to be robust against
    axis-conversion surprises we take the largest of the three bbox dimensions
    as the piece's height (chess pieces are tallest along their upright axis).
    """
    heights = {}
    for kind, rel in SOURCES.items():
        clear_scene()
        obj = import_obj(os.path.join(ASSETS, rel))
        apply_all_transforms(obj)
        mn, mx = world_bounds(obj)
        dims = (mx.x - mn.x, mx.y - mn.y, mx.z - mn.z)
        heights[kind] = max(dims)
    return heights


def convert(kind, rel, uniform_scale):
    clear_scene()
    obj = import_obj(os.path.join(ASSETS, rel))
    apply_all_transforms(obj)

    # Uniform scale for the whole set (preserves relative proportions).
    obj.scale = (uniform_scale, uniform_scale, uniform_scale)
    apply_all_transforms(obj)

    # Stand the piece upright and bake it in. The source is modeled with its
    # height along +Z (Blender-Z-up). We rotate -90 about X so the height
    # lands on +Y, then EXPORT with axis flags that keep this orientation, so
    # the game needs no runtime rotation at all (rotation=(0,0,0)).
    obj.rotation_euler = (math.radians(-90), 0.0, 0.0)
    apply_all_transforms(obj)

    # Recenter: piece is now Y-up. Center on the X/Z ground plane, base at Y=0.
    mn, mx = world_bounds(obj)
    cx = (mn.x + mx.x) / 2
    cz = (mn.z + mx.z) / 2
    obj.location.x -= cx
    obj.location.z -= cz
    obj.location.y -= mn.y
    apply_all_transforms(obj)

    # Verify it is genuinely upright: height should be on Y, and X/Z should be
    # the small footprint dimensions.
    mn, mx = world_bounds(obj)
    dims = (mx.x - mn.x, mx.y - mn.y, mx.z - mn.z)
    tallest = "XYZ"[dims.index(max(dims))]
    print("  upright check %-7s dims X=%.2f Y=%.2f Z=%.2f tallest=%s"
          % (kind, dims[0], dims[1], dims[2], tallest))

    # Export a cleaned .obj (the glTF exporter is broken in this Blender
    # build). Ursina loads .obj reliably, and the geometry is now pre-centered,
    # upright, and uniformly scaled, so the game needs no runtime fix-ups.
    out_path = os.path.join(OUT_DIR, kind + ".obj")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    # Keep Blender's world axes verbatim in the exported OBJ (Y-up) so the
    # baked upright orientation is not re-converted during export.
    bpy.ops.export_scene.obj(
        filepath=out_path,
        use_selection=True,
        use_materials=True,
        use_uvs=True,
        axis_forward="Y",
        axis_up="Z",
    )
    mn, mx = world_bounds(obj)
    dims = (mx.x - mn.x, mx.y - mn.y, mx.z - mn.z)
    print("EXPORTED %-7s -> %s  (bbox=%.2f,%.2f,%.2f)"
          % (kind, out_path, dims[0], dims[1], dims[2]))


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    heights = measure_native_heights()
    print("native heights:", {k: round(v, 2) for k, v in heights.items()})

    king_h = heights["king"]
    uniform_scale = KING_TARGET_HEIGHT / king_h
    print("uniform scale = %.5f (king %.2f -> %.2f)"
          % (uniform_scale, king_h, KING_TARGET_HEIGHT))

    for kind, rel in SOURCES.items():
        convert(kind, rel, uniform_scale)

    print("DONE: all pieces exported to", OUT_DIR)


if __name__ == "__main__":
    main()
