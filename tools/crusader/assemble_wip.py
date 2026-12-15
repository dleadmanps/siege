"""Gather every sculpted layer into assets_src/crusader/wip.blend (for review and baking)."""
from pathlib import Path
import bpy
ROOT = Path(__file__).resolve().parents[2] / "assets_src/crusader"
bpy.ops.wm.open_mainfile(filepath=str(ROOT / "surcoat.blend"))
for f in ("helm.blend", "armour.blend", "props.blend"):
    p = ROOT / f
    if not p.exists():
        continue
    with bpy.data.libraries.load(str(p), link=False) as (src, dst):
        dst.objects = list(src.objects)
    for ob in dst.objects:
        if ob is not None and ob.type == "MESH":
            bpy.context.scene.collection.objects.link(ob)
bpy.ops.wm.save_as_mainfile(filepath=str(ROOT / "wip.blend"))
print("WIP", sorted(o.name for o in bpy.context.scene.objects))
