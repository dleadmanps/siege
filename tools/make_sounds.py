# Synthesised sound effects for the siege game (no recordings needed): writes assets/sounds/*.wav.
# Run: python3 tools/make_sounds.py
import wave
from pathlib import Path

import numpy as np

SR = 44100
OUT = Path(__file__).resolve().parent.parent / "assets/sounds"
OUT.mkdir(parents=True, exist_ok=True)
rng = np.random.default_rng(7)


def t(sec):
    return np.arange(int(SR * sec)) / SR


def env(n, attack, decay):
    x = np.arange(n) / SR
    return np.minimum(1.0, x / max(attack, 1e-4)) * np.exp(-x / decay)


def lowpass(x, cutoff):
    a = np.exp(-2 * np.pi * cutoff / SR)
    y = np.empty_like(x)
    acc = 0.0
    for i, v in enumerate(x):
        acc = (1 - a) * v + a * acc
        y[i] = acc
    return y


def save(name, x, gain=0.9):
    x = x / (np.max(np.abs(x)) + 1e-9) * gain
    data = (x * 32767).astype(np.int16)
    with wave.open(str(OUT / f"{name}.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(data.tobytes())
    print("wrote", name, f"{len(x) / SR:.2f}s")


def knock(freq, dur, noise=0.4):
    n = int(SR * dur)
    x = np.sin(2 * np.pi * freq * t(dur)) * env(n, 0.001, dur / 4)
    x += noise * lowpass(rng.standard_normal(n), freq * 4) * env(n, 0.0005, dur / 8)
    return x


# Ratchet: one pawl click.
save("ratchet", knock(900, 0.12, 0.8))

# Wood creak, loopable (2 s): stick-slip pulses through a resonance.
dur = 2.0
n = int(SR * dur)
pulses = np.zeros(n)
rate = 38 + 10 * np.sin(2 * np.pi * 0.5 * t(dur))
phase = np.cumsum(rate / SR)
pulses[np.nonzero(np.diff(np.floor(phase)))[0]] = 1.0
creak = np.convolve(pulses, np.sin(2 * np.pi * 260 * t(0.03)) * env(int(SR * 0.03), 0.0005, 0.008), mode="same")
creak += 0.2 * lowpass(rng.standard_normal(n), 300)
creak *= 0.6 + 0.4 * np.sin(2 * np.pi * 0.5 * t(dur)) ** 2
save("creak", creak, 0.6)

# Latch: heavy iron hook dropping into place.
latch = knock(320, 0.35, 0.6)
latch[: int(SR * 0.08)] += 0.5 * knock(1400, 0.08, 0.3)
save("latch", latch)

# Release: trigger bang, the arm's rush and the frame's deep thump as the counterweight drops.
dur = 3.0
n = int(SR * dur)
x = knock(180, 0.5, 1.0)
rel = np.zeros(n)
rel[: len(x)] += x
sweep = lowpass(rng.standard_normal(n), 900) * env(n, 0.35, 0.6)
rel += 0.8 * sweep
boom = np.sin(2 * np.pi * 42 * t(dur)) * env(n, 0.01, 0.5)
rel[int(SR * 0.9):] += 1.2 * boom[: n - int(SR * 0.9)]
save("release", rel)

# Whoosh: a stone going past.
dur = 1.2
n = int(SR * dur)
w = lowpass(rng.standard_normal(n), 700) * np.hanning(n)
save("whoosh", w, 0.7)

# Wood smash: splintering crack plus rumble of falling timber.
dur = 3.5
n = int(SR * dur)
crack = rng.standard_normal(n) * env(n, 0.001, 0.06)
crack += 0.7 * lowpass(rng.standard_normal(n), 2500) * env(n, 0.002, 0.25)
for k in range(14):
    s = int(SR * rng.uniform(0.05, 2.4))
    c = knock(rng.uniform(120, 420), 0.3, 0.9)
    crack[s:s + len(c)] += 0.5 * c[: max(0, n - s)] * rng.uniform(0.3, 1.0)
crack += 0.9 * lowpass(rng.standard_normal(n), 120) * env(n, 0.02, 1.2)
save("smash", crack)

# Ground thud.
dur = 1.5
n = int(SR * dur)
thud = np.sin(2 * np.pi * 55 * t(dur)) * env(n, 0.002, 0.18)
thud += 0.6 * lowpass(rng.standard_normal(n), 400) * env(n, 0.002, 0.25)
save("thud", thud)

# Collapse rumble, long.
dur = 4.0
n = int(SR * dur)
rum = lowpass(rng.standard_normal(n), 90) * env(n, 0.3, 1.6)
for k in range(20):
    s = int(SR * rng.uniform(0.1, 3.2))
    c = knock(rng.uniform(90, 300), 0.25, 1.0)
    rum[s:s + len(c)] += 0.35 * c[: max(0, n - s)]
save("collapse", rum)
