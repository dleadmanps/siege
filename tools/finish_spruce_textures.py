#!/usr/bin/env python3
# Finishes the raw spruce renders (tools/_spruce_raw) into game textures (assets/textures/spruce):
# colour is bled out into the transparent areas so needle edges don't go dark in the mipmaps,
# and the normal map gets a flat background.
# Run: python3 tools/finish_spruce_textures.py
from pathlib import Path
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "tools/_spruce_raw"
OUT = ROOT / "assets/textures/spruce"


def bleed(rgb, mask, passes=48):
    rgb = rgb.copy()
    known = mask.copy()
    for _ in range(passes):
        acc = np.zeros_like(rgb)
        cnt = np.zeros(mask.shape, np.float32)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                k = np.roll(np.roll(known, dy, 0), dx, 1)
                acc += np.roll(np.roll(rgb, dy, 0), dx, 1) * k[..., None]
                cnt += k
        grow = (~known) & (cnt > 0)
        rgb[grow] = acc[grow] / cnt[grow][:, None]
        known |= grow
        if known.all():
            break
    mean = rgb[mask].mean(axis=0) if mask.any() else np.zeros(3)
    rgb[~known] = mean
    return rgb


def finish(src, dst, normal=False, ref_alpha=None):
    im = np.asarray(Image.open(RAW / src).convert("RGBA")).astype(np.float32) / 255.0
    alpha = im[..., 3] if ref_alpha is None else ref_alpha
    mask = alpha > 0.02
    rgb = im[..., :3]
    if normal:
        # Un-premultiply the antialiased edge, then flat (0.5, 0.5, 1) where there is nothing.
        rgb = np.where(mask[..., None], rgb / np.maximum(im[..., 3:4], 1e-3), rgb)
        rgb = bleed(np.clip(rgb, 0, 1), mask, passes=6)
        rgb[alpha < 0.02] = (0.5, 0.5, 1.0)
        Image.fromarray((np.clip(rgb, 0, 1) * 255 + 0.5).astype(np.uint8), "RGB").save(OUT / dst)
    else:
        rgb = bleed(rgb, alpha > 0.5)
        out = np.dstack([rgb, alpha])
        Image.fromarray((np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8), "RGBA").save(OUT / dst)
    print("WROTE", dst)
    return alpha


a = finish("atlas_albedo.png", "spruce_atlas_albedo.png")
finish("atlas_normal.png", "spruce_atlas_normal.png", normal=True, ref_alpha=a)
finish("impostor_albedo.png", "spruce_impostor_albedo.png")
