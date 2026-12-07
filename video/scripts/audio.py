"""Original soundtrack for the Shadow Lap film, synthesized with the Python standard library only.

No samples, stock sounds or downloads: every sound is built here from sine waves, envelopes and seeded noise.
Writes, under video/assets/audio/: bed.wav (music), sfx.wav (effects), mix.wav (both), at 48 kHz stereo 16-bit.

    python video/scripts/audio.py
"""
import array
import math
import os
import random
import struct
import sys
import wave

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from timeline import CUES, DURATION, SILENCE_AFTER_STOP  # noqa: E402

SR = 48_000
N = int(DURATION * SR)
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "audio")
rng = random.Random(20261207)
TAU = 2 * math.pi


def env(t, a, d):
    """Attack-decay envelope: rises over a seconds, falls exponentially with time constant d."""
    if t < 0:
        return 0.0
    if t < a:
        return t / a
    return math.exp(-(t - a) / d)


def add(buf, start_s, samples, gain=1.0):
    i0 = int(start_s * SR)
    for k, v in enumerate(samples):
        i = i0 + k
        if 0 <= i < len(buf):
            buf[i] += v * gain


def tone(freq, dur, a=0.005, d=0.3, harmonics=((1, 1.0),), detune=0.0):
    n = int(dur * SR)
    out = []
    for k in range(n):
        t = k / SR
        s = sum(g * math.sin(TAU * freq * h * t + detune * h) for h, g in harmonics)
        out.append(s * env(t, a, d))
    return out


def noise_sweep(dur, f0, f1, gain=1.0):
    """Noise through a one-pole low-pass whose cutoff glides from f0 to f1: a soft scanning whoosh."""
    n = int(dur * SR)
    out, y = [], 0.0
    for k in range(n):
        t = k / SR
        fc = f0 + (f1 - f0) * (t / dur)
        alpha = 1 - math.exp(-TAU * fc / SR)
        y += alpha * (rng.uniform(-1, 1) - y)
        out.append(y * gain * math.sin(math.pi * t / dur) ** 2)
    return out


def sfx(kind):
    if kind == "tick":
        return [v * 0.5 for v in tone(2400, 0.06, a=0.0005, d=0.012, harmonics=((1, 1.0), (2, 0.3)))]
    if kind == "lock":   # a clean digital click with a low body
        hi = tone(1800, 0.08, a=0.0005, d=0.015)
        lo = tone(140, 0.25, a=0.002, d=0.07)
        return [0.45 * h + 0.6 * l for h, l in zip(hi, lo + [0] * len(hi))] + lo[len(hi):]
    if kind == "scan":
        sw = noise_sweep(1.1, 300, 5200, 0.55)
        tk = tone(3100, 0.05, a=0.0005, d=0.01)
        return [s + (tk[k - int(0.95 * SR)] * 0.35 if int(0.95 * SR) <= k < int(0.95 * SR) + len(tk) else 0)
                for k, s in enumerate(sw)]
    if kind == "degrade":   # irregular wobble and a muted rattle, not an alarm
        n = int(1.4 * SR)
        out = []
        for k in range(n):
            t = k / SR
            wob = math.sin(TAU * 220 * t + 3.0 * math.sin(TAU * 7.3 * t)) * env(t, 0.05, 0.5)
            rat = (rng.uniform(-1, 1) if (int(t * 31) % 3 == 0) else 0) * 0.25 * env(t, 0.01, 0.35)
            out.append(0.35 * wob + rat)
        return out
    if kind == "stop":    # low impact, short and heavy
        n = int(1.2 * SR)
        out = []
        for k in range(n):
            t = k / SR
            f = 38 + 60 * math.exp(-t / 0.05)
            body = math.sin(TAU * f * t) * env(t, 0.002, 0.28)
            crack = rng.uniform(-1, 1) * env(t, 0.0005, 0.012)
            out.append(0.95 * body + 0.35 * crack)
        return out
    if kind == "fail":    # the counterfactual impact: duller, longer
        n = int(1.0 * SR)
        return [0.7 * math.sin(TAU * (55 + 40 * math.exp(-k / SR / 0.08)) * k / SR) * env(k / SR, 0.003, 0.22)
                + 0.2 * rng.uniform(-1, 1) * env(k / SR, 0.001, 0.03) for k in range(n)]
    if kind == "chime":   # verified: three soft notes, A major
        out = [0.0] * int(1.6 * SR)
        for i, f in enumerate((880.0, 1108.73, 1318.51)):
            add(out, i * 0.11, tone(f, 1.2, a=0.004, d=0.45, harmonics=((1, 1.0), (2, 0.15))), 0.22)
        return out
    if kind == "swell":   # opening: a slow low swell
        n = int(5.5 * SR)
        return [0.4 * math.sin(TAU * 55 * k / SR) * math.sin(math.pi * k / n) ** 2 for k in range(n)]
    if kind == "close":   # closing tone with a long natural decay
        out = [0.0] * int(6.0 * SR)
        for f, g in ((110, 0.5), (164.81, 0.3), (220, 0.25), (329.63, 0.12)):
            add(out, 0.0, tone(f, 6.0, a=0.8, d=1.8, harmonics=((1, 1.0), (2, 0.2))), g)
        return out
    raise ValueError(kind)


def bed():
    """The music bed: a low pulse with a slow chord pad, ducked to silence after the STOP."""
    out = array.array("f", [0.0] * N)
    pad_freqs = (55.0, 82.41, 110.0, 164.81)
    y = 0.0
    s0, s1 = SILENCE_AFTER_STOP
    for k in range(N):
        t = k / SR
        pulse_rate = 1.0 if t < 29 else (1.6 if t < 64 else 1.2)
        ph = (t * pulse_rate) % 1.0
        pulse = math.sin(TAU * 49 * t) * math.exp(-ph / 0.12)
        pad = sum(math.sin(TAU * f * t + i) for i, f in enumerate(pad_freqs)) / len(pad_freqs)
        y += 0.02 * (rng.uniform(-1, 1) - y)
        v = 0.30 * pulse + 0.12 * pad * (0.6 + 0.4 * math.sin(TAU * 0.07 * t)) + 0.05 * y
        # level: in from silence, softer under the limits, out at the close
        lvl = min(1.0, t / 2.5) * (0.55 if 77 <= t < 84 else 1.0) * max(0.0, min(1.0, (DURATION - t) / 3.0))
        if s0 <= t < s1:
            lvl = 0.0
        elif s1 <= t < s1 + 2.0:
            lvl *= (t - s1) / 2.0
        out[k] = v * lvl
    return out


def write(path, mono, gain):
    peak = max(1e-9, max(abs(v) for v in mono))
    g = gain / peak
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        frames = bytearray()
        for v in mono:
            s = int(max(-1.0, min(1.0, v * g)) * 32767)
            frames += struct.pack("<hh", s, s)
        w.writeframes(bytes(frames))


def main():
    os.makedirs(OUT, exist_ok=True)
    b = bed()
    fx = array.array("f", [0.0] * N)
    for t, kind in CUES:
        add(fx, t, sfx(kind))
    write(os.path.join(OUT, "bed.wav"), b, 0.5)
    write(os.path.join(OUT, "sfx.wav"), fx, 0.8)
    bp = max(abs(v) for v in b) or 1.0
    fp = max(abs(v) for v in fx) or 1.0
    mix = array.array("f", (0.42 * bv / bp + 0.75 * fv / fp for bv, fv in zip(b, fx)))
    write(os.path.join(OUT, "mix.wav"), mix, 0.89)
    print("wrote bed.wav, sfx.wav, mix.wav to", OUT)


if __name__ == "__main__":
    main()
