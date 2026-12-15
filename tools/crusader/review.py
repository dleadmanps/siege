"""Sculpt review renders: clay matcap views (front, three-quarter, side, back) of the given objects,
like checking a sculpt in the viewport. Workbench only, so it is light on the GPU.

    blender -b file.blend --python tools/crusader/review.py -- OUT_PREFIX [object names...] [--zoom z cx cz]
"""
import math
import sys

import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
out = argv[0]
rest = argv[1:]
zoom = None
if "--zoom" in rest:
    i = rest.index("--zoom")
    zoom = tuple(float(x) for x in rest[i + 1:i + 4])
    rest = rest[:i]
names = rest
scene = bpy.context.scene
for ob in scene.objects:
    if ob.type == "MESH":
        ob.hide_render = bool(names) and ob.name not in names

scene.render.engine = "BLENDER_WORKBENCH"
sh = scene.display.shading
sh.light = "MATCAP"
try:
    sh.studio_light = "basic_1.exr"
except Exception:
    pass
sh.color_type = "SINGLE"
sh.single_color = (0.8, 0.78, 0.74)
sh.show_cavity = True
sh.cavity_type = "BOTH"
sh.show_shadows = False
scene.render.resolution_x = 700
scene.render.resolution_y = 1000
scene.render.film_transparent = False
scene.world = scene.world or bpy.data.worlds.new("w")

cam_data = bpy.data.cameras.new("rev")
cam_data.type = "ORTHO"
h, cx, cz = (2.0, 0.0, 0.93) if zoom is None else zoom
cam_data.ortho_scale = h
cam = bpy.data.objects.new("rev", cam_data)
scene.collection.objects.link(cam)
scene.camera = cam
shots = []
for label, ang in (("front", 0), ("q", 40), ("side", 90), ("back", 180)):
    a = math.radians(ang)
    d = Vector((math.sin(a), -math.cos(a), 0.0))      # he faces -Y
    cam.location = Vector((cx, 0, cz)) + d * 6
    cam.rotation_euler = (math.pi / 2, 0, a)
    scene.render.filepath = f"{out}_{label}.png"
    bpy.ops.render.render(write_still=True)
    shots.append(scene.render.filepath)
try:
    from PIL import Image  # noqa: F401
except Exception:
    pass
print("REVIEW", " ".join(shots))
