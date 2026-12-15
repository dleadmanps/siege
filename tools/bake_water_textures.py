"""Bake tileable river textures for world/water.gdshader.

water_normal.png : RGB tangent-space normal of choppy ripples (crests run across the flow, +V downstream).
water_noise.png  : R = soft fbm, G = cellular foam bubbles, B = streak noise stretched along V.
Run: uv run --with numpy --with pillow python tools/bake_water_textures.py
"""
import numpy as np
from PIL import Image

N = 1024
rng = np.random.default_rng(7)
k = np.fft.fftfreq(N) * N              # integer wave numbers -> perfectly tileable
kx, ky = np.meshgrid(k, k)             # kx across (U), ky along flow (V)
kk = np.sqrt(kx * kx + ky * ky) + 1e-6


def spectral(power, seed=0):
    r = np.random.default_rng(seed)
    amp = kk ** -power
    amp[0, 0] = 0
    ph = r.uniform(0, 2 * np.pi, (N, N))
    f = amp * np.exp(1j * ph)
    h = np.real(np.fft.ifft2(f))
    return (h - h.mean()) / h.std()


def norm01(a):
    return (a - a.min()) / (a.max() - a.min())


# --- ripples: spectrum band 4..90 cycles per tile, favouring crests across the flow.
ang = np.arctan2(kx, ky)                        # 0 = wave travelling along the flow
spread = np.cos(ang) ** 2 * 0.75 + 0.25
band = np.exp(-((np.log(kk) - np.log(22.0)) ** 2) / 1.3)
amp = band * spread * kk ** -1.1
amp[0, 0] = 0
ph = rng.uniform(0, 2 * np.pi, (N, N))
h = np.real(np.fft.ifft2(amp * np.exp(1j * ph)))
h = (h - h.mean()) / h.std()
# Choppy: sharpen crests, flatten troughs.
h = np.sign(h) * np.abs(h) ** 0.8
gx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * 0.5
gy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * 0.5
s = 5.0
nx, ny, nz = -gx * s, -gy * s, np.ones_like(h)
l = np.sqrt(nx * nx + ny * ny + nz * nz)
nrm = np.stack([nx / l, ny / l, nz / l], -1) * 0.5 + 0.5
Image.fromarray((nrm * 255 + 0.5).astype(np.uint8)).save("assets/textures/water/water_normal.png")

# --- noise channels
fbm = norm01(spectral(1.6, seed=3))
# cellular foam: tileable worley
pts = rng.uniform(0, N, (700, 2))
yy, xx = np.mgrid[0:N, 0:N].astype(np.float32)
d1 = np.full((N, N), 1e9, np.float32)
for px, py in pts:
    dx = np.abs(xx - px); dx = np.minimum(dx, N - dx)
    dy = np.abs(yy - py); dy = np.minimum(dy, N - dy)
    d1 = np.minimum(d1, dx * dx + dy * dy)
cell = 1.0 - norm01(np.sqrt(d1))
cell = norm01(cell * 0.7 + 0.3 * norm01(spectral(1.2, seed=5)))
# streaks: spectrum stretched along V (low ky, higher kx)
sa = np.exp(-(ky / 2.5) ** 2) * np.exp(-((kx - 0) / 60.0) ** 2) * (np.abs(kx) + 1) ** -0.6
sa[0, 0] = 0
sp = rng.uniform(0, 2 * np.pi, (N, N))
st = np.real(np.fft.ifft2(sa * np.exp(1j * sp)))
st = norm01(st)
img = np.stack([fbm, cell, st], -1)
Image.fromarray((img * 255 + 0.5).astype(np.uint8)).save("assets/textures/water/water_noise.png")
print("baked")
