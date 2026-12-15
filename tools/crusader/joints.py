"""The man's joints, measured from the posed base body by s1_body.py (assets_src/crusader/joints.json),
so every later stage (plates, fists, spear, rig) lines up with the real anatomy.

    from joints import J      # J["shoulder.L"] -> Vector, J["wrist.R"], J["knee.L"], ...
"""
import json
from pathlib import Path

from mathutils import Vector

_P = Path(__file__).resolve().parents[2] / "assets_src/crusader/joints.json"
J = {k: Vector(v) for k, v in json.loads(_P.read_text()).items()} if _P.exists() else {}
