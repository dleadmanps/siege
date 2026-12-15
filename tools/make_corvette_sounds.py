# Synthesised sounds for the corvette's orbital strike (world/corvette.gd): writes
# assets/sounds/{laser,blast,orbital_boom,charge}.wav. Same approach as tools/make_sounds.py.
# Run: python3 tools/make_corvette_sounds.py
import wave
from pathlib import Path

import numpy as np

SR = 44100
OUT = Path(__file__).resolve().parent.parent / "assets/sounds"
OUT.mkdir(parents=True, exist_ok=True)
rng = np.random.default_rng(11)


def t(sec):
    return np.arange(int(SR * sec)) / SR


def lowpass(x, cutoff):
    """One-pole low-pass, vectorised by filtering in blocks via cumulative sums of a decay kernel."""
    a = np.exp(-2 * np.pi * cutoff / SR)
    from scipy.signal import lfilter  # noqa: PLC0415
    return lfilter([1 - a], [1, -a], x)


def save(name, x, gain=0.9):
    x = x / (np.max(np.abs(x)) + 1e-9) * gain
    data = (x * 32767).astype(np.int16)
    with wave.open(str(OUT / f"{name}.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(data.tobytes())
    print("wrote", name, f"{len(x) / SR:.2f}s")


# Turbolaser bolt: a falling, ringing zap with a metallic body.
d = 0.42
x = t(d)
f = 1500 * np.exp(-x * 7.0) + 170
ph = 2 * np.pi * np.cumsum(f) / SR
zap = np.sin(ph) + 0.45 * np.sin(2.01 * ph) + 0.25 * np.sign(np.sin(0.5 * ph)) * 0.6
zap *= np.minimum(1, x / 0.004) * np.exp(-x * 7.5)
zap += 0.25 * lowpass(rng.standard_normal(len(x)), 3000) * np.exp(-x * 30)
save("laser", zap, 0.8)

# Bolt impact: a sharp crack into a rolling, crumbling boom.
d = 2.6
x = t(d)
crack = rng.standard_normal(len(x)) * np.exp(-x * 45)
body = lowpass(rng.standard_normal(len(x)), 420) * np.exp(-x * 1.6) * 3.0
thump = np.sin(2 * np.pi * (55 * np.exp(-x * 1.2) + 30) * x) * np.exp(-x * 2.4) * 1.4
grit = lowpass(rng.standard_normal(len(x)), 1800) * (0.5 + 0.5 * np.sin(2 * np.pi * 13 * x) ** 2) * np.exp(-x * 2.2) * 0.6
save("blast", crack + body + thump + grit)

# Orbital beam strike: a blinding detonation and a long, shaking roll of thunder.
d = 7.0
x = t(d)
boom = lowpass(rng.standard_normal(len(x)), 160) * np.exp(-x * 0.55) * 6.0
sub = np.sin(2 * np.pi * (34 + 18 * np.exp(-x * 0.8)) * x) * np.exp(-x * 0.7) * 2.2
crack = lowpass(rng.standard_normal(len(x)), 5000) * np.exp(-x * 9.0) * 1.5
roll = lowpass(rng.standard_normal(len(x)), 300) * (0.6 + 0.4 * np.sin(2 * np.pi * 1.7 * x)) * np.exp(-x * 0.45) * 2.0
fade_in = np.minimum(1, x / 0.003)
save("orbital_boom", (boom + sub + crack + roll) * fade_in, 0.95)

# Charge: a rising hum with a fluttering energy whine (3.2 s).
d = 3.4
x = t(d)
f = 60 + 520 * (x / d) ** 2.2
ph = 2 * np.pi * np.cumsum(f) / SR
hum = np.sin(ph) + 0.6 * np.sin(1.5 * ph) + 0.3 * np.sin(3.02 * ph)
hum *= 0.4 + 0.6 * (x / d) ** 1.5
hum *= 0.75 + 0.25 * np.sin(2 * np.pi * (6 + 20 * x / d) * x)
whine = np.sin(2 * np.pi * np.cumsum(900 + 2600 * (x / d) ** 3) / SR) * (x / d) ** 3 * 0.5
tail = np.where(x > d - 0.08, np.clip((d - x) / 0.08, 0, 1), 1.0)
save("charge", (hum + whine) * tail, 0.8)
