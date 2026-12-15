# Downloads CC0 photoscanned rock models (glTF + 2k textures) from Poly Haven into tools/_rocks_raw/.
# Run: uv run --with httpx python tools/fetch_rocks.py
# Then: blender --background --factory-startup --python tools/build_rocks.py
#       godot --headless --path . --import
#       godot --headless --path . --script res://tools/make_rock_scenes.gd
import json
from pathlib import Path
import httpx

RAW = Path(__file__).resolve().parent / "_rocks_raw"
UA = {"User-Agent": "godot-project-rock-fetch"}
RES = "2k"
# Scattered boulders (Terrain3D mesh assets) and the source of the round ammunition stones.
ROCKS = ["boulder_01", "namaqualand_boulder_03", "namaqualand_boulder_04", "namaqualand_boulder_06", "rock_07"]

RAW.mkdir(exist_ok=True)
(RAW / ".gdignore").touch()   # keep the raw scans out of Godot's import
with httpx.Client(headers=UA, timeout=120, follow_redirects=True) as c:
    for a in ROCKS:
        files = c.get(f"https://api.polyhaven.com/files/{a}").json()
        g = files["gltf"][RES]["gltf"]
        d = RAW / a
        d.mkdir(exist_ok=True)
        todo = {f"{a}.gltf": g["url"], **{k: v["url"] for k, v in g["include"].items()}}
        # Ambient occlusion / roughness / metal and the base maps come with the glTF.
        for rel, url in todo.items():
            p = d / rel
            if p.exists() and p.stat().st_size > 0:
                continue
            p.parent.mkdir(parents=True, exist_ok=True)
            r = c.get(url)
            r.raise_for_status()
            p.write_bytes(r.content)
            print("got", a, rel, len(r.content) // 1024, "KiB")
        info = c.get(f"https://api.polyhaven.com/info/{a}").json()
        (d / "info.json").write_text(json.dumps({"name": info.get("name"), "authors": info.get("authors")}))
print("done")
