# Downloads CC0 fabric textures from Poly Haven for banners, pennants and tent canvas.
# Run: uv run --with pillow --with httpx python tools/fetch_fabric.py
# The albedo is saved twice: as is, and as a neutral "dye base" (luminance only, mean ~0.7) that
# world/cloth.gdshader tints with each banner's house colour.
import io
from pathlib import Path
import httpx
from PIL import Image, ImageOps, ImageStat

OUT = Path(__file__).resolve().parent.parent / "assets" / "textures" / "fabric"
OUT.mkdir(parents=True, exist_ok=True)
UA = {"User-Agent": "godot-project-texture-fetch"}
SETS = {"rough_linen": "1k", "hessian_380": "1k"}

with httpx.Client(headers=UA, timeout=60, follow_redirects=True) as c:
    for asset, res in SETS.items():
        files = c.get(f"https://api.polyhaven.com/files/{asset}").json()
        for key, name in (("Diffuse", "albedo"), ("nor_gl", "normal"), ("Rough", "rough")):
            fmt = files[key][res]
            url = (fmt.get("jpg") or fmt.get("png"))["url"]
            img = Image.open(io.BytesIO(c.get(url).content)).convert("RGB").resize((1024, 1024), Image.LANCZOS)
            img.save(OUT / f"{asset}_{name}.png")
            if name == "albedo":
                g = ImageOps.grayscale(img)
                mean = ImageStat.Stat(g).mean[0]
                g = g.point(lambda v: max(0, min(255, int(v * 178.0 / max(mean, 1.0)))))
                g.save(OUT / f"{asset}_dye.png")
            print("saved", asset, name, img.size)
(OUT / "CREDITS.md").write_text("Fabric textures from Poly Haven (https://polyhaven.com), CC0:\n"
                                + "".join(f"- {a}\n" for a in SETS))
