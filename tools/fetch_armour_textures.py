#!/usr/bin/env python3
"""Textures for the crusader soldiers (tools/build_crusader.py), into assets/textures/armour/.

  - Poly Haven CC0 (1k): worn steel for the great helm and plates, brown and red leather.
  - Riveted ring mail, generated here (Poly Haven has none): a tileable albedo / normal / roughness
    set of interlocking rings in alternating rows, the way European mail is linked.

Run: uv run --with pillow --with httpx --with numpy python tools/fetch_armour_textures.py
"""
import io
from pathlib import Path

import httpx
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets/textures/armour"
OUT.mkdir(parents=True, exist_ok=True)
RES = "1k"
SETS = {"metal_plate_02": "steel", "fabric_leather_02": "leather"}
MAPS = {"Diffuse": "albedo", "nor_gl": "normal", "Rough": "rough"}


def fetch(c: httpx.Client) -> None:
    for asset, name in SETS.items():
        files = c.get(f"https://api.polyhaven.com/files/{asset}").json()
        for key, suffix in MAPS.items():
            fmt = files[key][RES]
            url = (fmt.get("png") or fmt.get("jpg"))["url"]
            img = Image.open(io.BytesIO(c.get(url).content))
            img = img.convert("L" if suffix == "rough" else "RGB")
            img.save(OUT / f"{name}_{suffix}.png")
            print("got", asset, key)


def red_leather() -> None:
    """Dyed red leather for the belt: the brown leather's grain, recoloured."""
    img = np.asarray(Image.open(OUT / "leather_albedo.png").convert("L"), np.float32) / 255.0
    lum = img / max(img.mean(), 1e-3)
    red = np.array([0.42, 0.06, 0.04], np.float32)
    out = np.clip(red[None, None, :] * lum[..., None] ** 1.2, 0, 1)
    Image.fromarray((out ** (1 / 2.2) * 255).astype(np.uint8)).save(OUT / "leather_red_albedo.png")
    print("made red leather")


def prep() -> None:
    """Colour sets for the crusader: grey forged steel (the scan is quite rusty: keep its pitting,
    pull the colour back toward steel), an off-white linen surcoat and red linen for the crosses."""
    st = np.asarray(Image.open(OUT / "steel_albedo.png").convert("RGB"), np.float32) / 255.0
    lum = st.mean(axis=2, keepdims=True)
    grey = np.clip(0.75 * lum + 0.25 * st, 0, 1) * np.array([0.92, 0.93, 0.97], np.float32)
    # Metals use the base colour as reflectance: aged forged iron sits around 0.55-0.6.
    grey = np.clip(grey * (0.58 / max(float(grey.mean()), 1e-3)), 0, 1)
    Image.fromarray((grey * 255).astype(np.uint8)).save(OUT / "steel_grey_albedo.png")
    dye = np.asarray(Image.open(ROOT / "assets/textures/fabric/rough_linen_dye.png").convert("L"), np.float32) / 255.0
    dye = dye / max(dye.mean(), 1e-3)
    for name, col in (("linen_white", (0.80, 0.76, 0.66)), ("linen_red", (0.50, 0.035, 0.03))):
        lin = np.clip(np.array(col, np.float32)[None, None, :] * dye[..., None], 0, 1)
        Image.fromarray((lin ** (1 / 2.2) * 255).astype(np.uint8)).save(OUT / f"{name}_albedo.png")
    print("prepared steel and linen")


def ring_mail(size: int = 512, rings: int = 16) -> None:
    """Rings of outer radius ~0.62 cell, wire 0.16 cell, every other row shifted half a cell and
    tilted the other way, so each ring passes through four neighbours."""
    cell = size / rings                      # ring pitch across
    rows = 2 * round(rings * 0.62)           # even, so the half-cell shift wraps cleanly
    row_h = size / rows                      # rows overlap: each ring hangs through the row below
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) + 0.5
    height = np.zeros((size, size), np.float32)
    shade = np.zeros((size, size), np.float32)
    r_mid, wire = 0.55 * cell, 0.12 * cell
    for row in range(rows):
        shift = (row % 2) * 0.5
        tilt = 0.4 if row % 2 else -0.4
        for col in range(rings):
            cx = (col + 0.5 + shift) * cell
            cy = (row + 0.5) * row_h
            for ox in (-size, 0, size):          # wrap so the tile repeats
                for oy in (-size, 0, size):
                    x0, y0 = cx + ox, cy + oy
                    if not (-cell < x0 < size + cell and -cell < y0 < size + cell):
                        continue
                    dx = xx - x0
                    dy = (yy - y0) * 1.25        # rings seen slightly edge-on: ovals
                    d = np.sqrt(dx * dx + dy * dy)
                    t = 1.0 - np.clip(np.abs(d - r_mid) / wire, 0.0, 1.0)
                    h = np.sqrt(t) * (1.0 + tilt * dx / cell) * (t > 0)  # tilted: one side on top
                    over = h > height
                    height = np.where(over, h, height)
                    shade = np.where(over, t, shade)
    gy, gx = np.gradient(height)
    n = np.dstack([-gx * 6.0, gy * 6.0, np.ones_like(height)])     # OpenGL-style (green up)
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    Image.fromarray(((n * 0.5 + 0.5) * 255).astype(np.uint8)).save(OUT / "mail_normal.png")
    gaps = height <= 0.01
    steel = np.array([0.30, 0.30, 0.31], np.float32)
    alb = steel[None, None, :] * (0.55 + 0.6 * shade[..., None])
    alb[gaps] = (0.035, 0.032, 0.03)         # dark gambeson showing between the rings
    Image.fromarray((np.clip(alb, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8)).save(OUT / "mail_albedo.png")
    rough = np.where(gaps, 0.95, 0.42 - 0.12 * shade)
    Image.fromarray((rough * 255).astype(np.uint8)).save(OUT / "mail_rough.png")
    # Mask: 1 on the rings (metal), 0 in the gaps; the mail material uses it for metallic.
    Image.fromarray(((~gaps).astype(np.float32) * 255).astype(np.uint8)).save(OUT / "mail_metal.png")
    print("made ring mail")


if __name__ == "__main__":
    with httpx.Client(timeout=60, follow_redirects=True, headers={"User-Agent": "game-asset-fetch/1.0"}) as c:
        fetch(c)
    red_leather()
    prep()
    ring_mail()
    with open(OUT / "CREDITS.md", "w") as f:
        f.write("# Armour textures\n\nPoly Haven (CC0): metal_plate_02 (steel), fabric_leather_02 (leather; also recoloured "
                "into leather_red).\nRing mail: generated by tools/fetch_armour_textures.py.\n")
