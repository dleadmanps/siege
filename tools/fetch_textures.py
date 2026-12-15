# Downloads CC0 textures from Poly Haven and packs terrain sets for Terrain3D.
# Run: uv run --with pillow --with httpx python tools/fetch_textures.py [--heights-only | --terrain-only]
# Height maps (Poly Haven displacement) drive parallax occlusion: see world/surface_relief.gd.
import io, json, sys
from pathlib import Path
import httpx
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent / "assets" / "textures"
UA = {"User-Agent": "godot-project-texture-fetch"}
TERRAIN = ["leafy_grass", "cliff_side", "river_small_rocks", "forrest_ground_01", "stony_dirt_path",
           "dark_rock_02", "snow_field_aerial", "rock_face_03"]   # mountain rock, high snow, bare crags
WOOD = ["weathered_planks", "thatch_roof_angled", "rustic_stone_wall", "raw_plank_wall", "pine_bark"]
RES = "1k"
TERRAIN_RES = "2k"   # the ground fills the screen at walking height

def get(c, url):
    r = c.get(url); r.raise_for_status(); return r.content

def maps(c, asset, res=RES):
    files = c.get(f"https://api.polyhaven.com/files/{asset}").json()
    out = {}
    for key in ("Diffuse", "nor_gl", "Rough", "Displacement"):
        fmt = files[key][res]
        url = (fmt.get("jpg") or fmt.get("png"))["url"]
        out[key] = Image.open(io.BytesIO(get(c, url)))
    return out

HEIGHTS_ONLY = "--heights-only" in sys.argv
TERRAIN_ONLY = "--terrain-only" in sys.argv
# --only a,b: fetch just these terrain sets (e.g. newly added ones) instead of all of them.
ONLY = next((x.split("=", 1)[1].split(",") for x in sys.argv if x.startswith("--only=")), None)

with httpx.Client(headers=UA, timeout=60, follow_redirects=True) as c:
    if HEIGHTS_ONLY:
        for a in WOOD:
            m = maps(c, a)
            m["Displacement"].convert("L").resize(m["Diffuse"].size).save(ROOT / "wood" / f"{a}_height.png")
            print("height", a)
        for a in TERRAIN:
            Image.open(ROOT / "terrain" / f"{a}_albedo_height.png").getchannel("A").save(ROOT / "terrain" / f"{a}_height.png")
            print("height", a)
        sys.exit()
    for a in (ONLY or TERRAIN):
        m = maps(c, a, TERRAIN_RES)
        size = m["Diffuse"].size
        alb = m["Diffuse"].convert("RGB")
        h = m["Displacement"].convert("L").resize(size)
        nrm = m["nor_gl"].convert("RGB").resize(size)
        rough = m["Rough"].convert("L").resize(size)
        Image.merge("RGBA", (*alb.split(), h)).save(ROOT / "terrain" / f"{a}_albedo_height.png")
        Image.merge("RGBA", (*nrm.split(), rough)).save(ROOT / "terrain" / f"{a}_normal_rough.png")
        h.save(ROOT / "terrain" / f"{a}_height.png")
        print("packed", a, size)
    if TERRAIN_ONLY or ONLY:
        sys.exit()
    for a in WOOD:
        m = maps(c, a)
        for key, name in (("Diffuse", "albedo"), ("nor_gl", "normal"), ("Rough", "rough")):
            m[key].convert("RGB").save(ROOT / "wood" / f"{a}_{name}.png")
        m["Displacement"].convert("L").resize(m["Diffuse"].size).save(ROOT / "wood" / f"{a}_height.png")
        print("saved", a)
(ROOT / "CREDITS.md").write_text("Textures from Poly Haven (https://polyhaven.com), CC0:\n" + "".join(f"- {a}\n" for a in TERRAIN + WOOD))
