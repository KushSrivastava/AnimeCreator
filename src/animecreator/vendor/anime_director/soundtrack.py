#!/usr/bin/env python3
"""Build the full soundtrack: continuous bed, synthesised effects, music, voices, ducking.

    python soundtrack.py anime.yaml --out build/mix.wav

Everything here is generated from arithmetic, so there is no licence to clear and nothing for Content ID to match.
Any cue can be replaced by a file you own:  sfx: [{at: 1.2, file: audio/door.wav}]
"""
from __future__ import annotations

import argparse
import subprocess
import wave
from pathlib import Path

from ad_common import AUDIO_RATE as SR
from ad_common import die, ffmpeg_exe, load_plan, need, timeline

np = need("numpy")


def noise(n, rng):
    return rng.standard_normal(n).astype(np.float32)


def band(x, lo, hi):
    """Zero-phase band filter with soft edges, in the frequency domain."""
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    g = 1 / (1 + (np.maximum(f, 1e-3) / hi) ** 6) * (1 / (1 + (lo / np.maximum(f, 1e-3)) ** 6) if lo else 1)
    return np.fft.irfft(X * g, len(x)).astype(np.float32)


def env(n, a, d, curve=4.0):
    t = np.arange(n) / SR
    return (np.minimum(1, t / max(a, 1e-4)) * np.exp(-np.maximum(0, t - a) * curve / max(d, 1e-3))).astype(np.float32)


def lfo(n, rng, rate, lo=0.4, hi=1.0):
    k = max(4, int(n / SR * rate) + 4)
    return np.interp(np.linspace(0, k - 1, n), np.arange(k), rng.uniform(lo, hi, k)).astype(np.float32)


def sine(f, n, ph=0.0):
    f = np.broadcast_to(np.asarray(f, np.float64), (n,))
    return np.sin(2 * np.pi * np.cumsum(f) / SR + ph).astype(np.float32)


def norm(x, peak=0.9):
    return x * (peak / (np.abs(x).max() + 1e-9))


BEDS = ["rain", "wind", "city", "room", "forest", "night", "sea", "crowd", "drone", "none"]


def bed(kind, n, rng):
    if kind == "none":
        return np.zeros((n, 2), np.float32)
    ch = []
    for _ in range(2):
        if kind == "rain":
            x = band(noise(n, rng), 900, 9000) * 0.5 + band(noise(n, rng), 150, 700) * 0.6
            drops = np.zeros(n, np.float32)
            drops[rng.integers(0, n, int(n / SR * 70))] = rng.uniform(1, 6, int(n / SR * 70))
            x += band(drops, 1800, 7000) * 9
        elif kind == "wind":
            x = band(noise(n, rng), 120, 520) * lfo(n, rng, 0.5, 0.25, 1) * 2 + band(noise(n, rng), 600, 1500) * lfo(n, rng, 0.8, 0, 0.5)
        elif kind == "city":
            x = band(noise(n, rng), 40, 260) * lfo(n, rng, 0.4, 0.6, 1) * 2.4 + band(noise(n, rng), 300, 1400) * lfo(n, rng, 0.25, 0.1, 0.5)
        elif kind == "room":
            x = band(noise(n, rng), 60, 420) + 0.12 * sine(100, n)
        elif kind == "forest":
            x = band(noise(n, rng), 300, 2600) * lfo(n, rng, 0.6, 0.2, 0.8) * 0.8
            for _ in range(int(n / SR * 0.6)):
                at, m = rng.integers(0, max(1, n - SR // 2)), int(SR * rng.uniform(0.08, 0.22))
                f0 = rng.uniform(2600, 4600)
                x[at:at + m] += (sine(f0 + 700 * np.sin(np.linspace(0, rng.uniform(4, 14), m)), m) * np.hanning(m))[: len(x[at:at + m])] * 0.5
        elif kind == "night":
            t = np.arange(n) / SR
            x = band(noise(n, rng), 100, 600) * 0.6 + sine(4300, n) * (np.maximum(0, np.sin(2 * np.pi * 17 * t)) * (np.sin(2 * np.pi * 0.7 * t + rng.uniform(0, 6)) > 0.1)).astype(np.float32) * 0.16
        elif kind == "sea":
            t = np.arange(n) / SR
            x = band(noise(n, rng), 120, 2800) * (0.25 + 0.75 * np.maximum(0, np.sin(2 * np.pi * t / 7.5 - 0.8)) ** 2).astype(np.float32)
        elif kind == "crowd":
            x = sum(band(noise(n, rng), f, f * 1.7) * lfo(n, rng, 3.2, 0, 1) for f in (240, 420, 700, 1100))
        elif kind == "drone":
            x = sum(sine(f, n, rng.uniform(0, 6)) * lfo(n, rng, 0.3, 0.3, 1) for f in (55, 55.4, 82.4, 110.3)) + band(noise(n, rng), 60, 300) * 0.4
        else:
            die(f"unknown bed '{kind}'. Known: {', '.join(BEDS)}, or give a file path")
        ch.append(x)
    x = np.stack(ch, 1)
    return x / (np.sqrt((x ** 2).mean()) + 1e-9) * 0.03


SFX = ["whoosh", "impact", "sub_drop", "riser", "footstep", "door", "knock", "sword", "heartbeat", "chime", "paper", "thunder", "blip", "sparkle", "glass", "bell", "train"]


def sfx(kind, rng, dur=None):
    N = lambda s: int(SR * s)
    if kind == "whoosh":
        n = N(dur or 0.45)
        return norm(band(noise(n, rng), 300, 5200) * np.sin(np.linspace(0, np.pi, n)) ** 2.4)
    if kind == "impact":
        n = N(0.9)
        return norm(sine(150 * np.exp(-np.arange(n) / SR * 14) + 42, n) * env(n, 0.002, 0.5) * 1.6 + band(noise(n, rng), 200, 6000) * env(n, 0.001, 0.11))
    if kind == "sub_drop":
        n = N(dur or 1.6)
        return norm(sine(np.geomspace(110, 28, n), n) * env(n, 0.01, 1.3, 3))
    if kind == "riser":
        n = N(dur or 2.0)
        u = np.linspace(0, 1, n)
        return norm((band(noise(n, rng), 500, 7000) * u ** 2 + sine(np.geomspace(180, 900, n), n) * u ** 2 * 0.5))
    if kind == "footstep":
        n = N(0.2)
        return norm(band(noise(n, rng), 90, 900) * env(n, 0.004, 0.07) + band(noise(n, rng), 1500, 5000) * env(n, 0.002, 0.025) * 0.35, 0.6)
    if kind == "door":
        n = N(0.9)
        x = band(noise(n, rng), 60, 700) * env(n, 0.003, 0.22) * 2
        x[: N(0.08)] += band(noise(N(0.08), rng), 1200, 5000) * 0.3
        return norm(x)
    if kind == "knock":
        x = np.zeros(N(0.95), np.float32)
        for k in range(3):
            n = N(0.16)
            x[N(0.24) * k: N(0.24) * k + n] += (sine(210, n) + band(noise(n, rng), 300, 2200) * 1.4) * env(n, 0.001, 0.05)
        return norm(x, 0.8)
    if kind == "sword":
        n = N(1.1)
        return norm(sum(sine(f, n) * env(n, 0.002, d) for f, d in ((2380, 0.7), (3710, 0.5), (5230, 0.35), (6890, 0.2))) + band(noise(n, rng), 3000, 11000) * env(n, 0.03, 0.16) * 2.2, 0.7)
    if kind == "heartbeat":
        x = np.zeros(N(dur or 2.0), np.float32)
        for t0 in np.arange(0, len(x) / SR - 0.5, 0.95):
            for off, g in ((0, 1), (0.24, 0.7)):
                n, at = N(0.24), N(t0 + off)
                x[at:at + n] += (sine(58, n) * env(n, 0.012, 0.13) * g)[: len(x[at:at + n])]
        return norm(x)
    if kind in ("chime", "bell"):
        n, f0 = N(2.6), 880 if kind == "chime" else 330
        return norm(sum(sine(f0 * m, n) * env(n, 0.003, d) * g for m, d, g in ((1, 1.9, 1), (2.76, 1.1, 0.5), (5.4, 0.6, 0.25), (8.9, 0.3, 0.12))), 0.6)
    if kind == "sparkle":
        x = np.zeros(N(1.3), np.float32)
        for k, f in enumerate((1568, 1976, 2349, 3136, 3951)):
            n, at = N(0.7), N(0.07 * k)
            x[at:at + n] += (sine(f, n) * env(n, 0.002, 0.35))[: len(x) - at]
        return norm(x, 0.5)
    if kind == "paper":
        n = N(0.5)
        return norm(band(noise(n, rng), 1500, 9000) * lfo(n, rng, 38, 0, 1) ** 2 * np.hanning(n), 0.5)
    if kind == "thunder":
        n = N(dur or 3.5)
        return norm(band(noise(n, rng), 30, 260) * lfo(n, rng, 7, 0.2, 1) * env(n, 0.04, 2.8, 3) + band(noise(n, rng), 200, 2200) * env(n, 0.004, 0.3) * 0.4)
    if kind == "glass":
        n = N(0.9)
        x = band(noise(n, rng), 3500, 12000) * env(n, 0.001, 0.12)
        for _ in range(14):
            m, at = N(0.25), rng.integers(0, N(0.4))
            x[at:at + m] += sine(rng.uniform(2600, 7600), m) * env(m, 0.001, 0.1) * rng.uniform(0.1, 0.5)
        return norm(x, 0.7)
    if kind == "blip":
        n = N(0.12)
        return norm(sine(1240, n) * env(n, 0.002, 0.07), 0.45)
    if kind == "train":
        n = N(dur or 4.0)
        t = np.arange(n) / SR
        return norm((band(noise(n, rng), 60, 900) * (0.6 + 0.5 * ((t * 2.6) % 1 < 0.12) + 0.4 * ((t * 2.6 + 0.2) % 1 < 0.1))).astype(np.float32) * np.sin(np.linspace(0, np.pi, n)) ** 0.8)
    die(f"unknown sfx '{kind}'. Known: {', '.join(SFX)}; or use 'file:'")


MOODS = {  # root midi, chords (semitones), seconds per chord, arpeggio notes per chord, pad, pluck
    "wistful": (57, [(0, 3, 7, 14), (-4, 0, 3, 7), (3, 7, 10, 14), (-2, 2, 5, 12)], 3.6, 6, 0.5, 0.5),
    "hopeful": (60, [(0, 4, 7, 14), (7, 11, 14, 19), (9, 12, 16, 19), (5, 9, 12, 16)], 3.0, 8, 0.5, 0.6),
    "tense": (50, [(0, 7, 12, 13), (0, 6, 12, 15), (1, 8, 13, 16), (0, 7, 12, 13)], 4.0, 0, 0.9, 0.0),
    "action": (52, [(0, 7, 12, 15), (-4, 3, 8, 12), (-2, 5, 10, 14), (-5, 2, 7, 11)], 1.7, 8, 0.45, 0.8),
    "calm": (55, [(0, 4, 7, 11), (5, 9, 12, 16), (0, 4, 7, 14), (-3, 0, 4, 9)], 4.4, 4, 0.55, 0.4),
    "eerie": (49, [(0, 1, 7, 12), (0, 6, 11, 13), (-1, 6, 11, 12), (0, 1, 7, 13)], 5.0, 3, 0.7, 0.25),
}


def music(mood, n, rng):
    if mood not in MOODS:
        die(f"unknown music mood '{mood}'. Known: {', '.join(MOODS)}; or give a file path")
    root, chords, sec, arp, pad, pluck = MOODS[mood]
    hz = lambda m: 440 * 2 ** ((m - 69) / 12)
    x = np.zeros((n + SR * 6, 2), np.float32)
    step = int(sec * SR)
    for c, at in enumerate(range(0, n, step)):
        ch, m = chords[c % len(chords)], step + SR
        shape = np.minimum(1, np.minimum(np.arange(m) / (SR * 0.9), (m - np.arange(m)) / SR)).astype(np.float32)
        for j, s in enumerate(ch):
            f = hz(root + s)
            for det, side in ((0.998, 0), (1.002, 1)):
                x[at:at + m, side] += (sine(f * det, m, j) + 0.3 * sine(f * 2 * det, m) + 0.12 * sine(f * 3 * det, m)) * shape * pad * 0.09
        x[at:at + m] += (sine(hz(root + ch[0] - 12), m) * shape * pad * 0.16)[:, None]
        for k in range(arp):
            q = at + int(step * k / arp)
            f, l = hz(root + 12 + ch[[0, 2, 1, 3, 2, 3, 1, 2][k % 8]]), int(SR * 1.5)
            v = (sine(f, l) + 0.35 * sine(f * 2, l) + 0.1 * sine(f * 4, l)) * env(l, 0.004, 0.9) * pluck * 0.17 * rng.uniform(0.8, 1)
            p = 0.5 + 0.22 * np.sin(k * 1.9)
            x[q:q + l, 0] += (v * (1 - p) * 2)[: len(x) - q]
            x[q:q + l, 1] += (v * p * 2)[: len(x) - q]
        if mood == "action":
            for k in range(4):
                q, h = at + int(step * k / 4), sfx("footstep" if k % 2 else "impact", rng) * (0.10 if k % 2 else 0.2)
                x[q:q + len(h)] += h[: len(x) - q, None]
    for d, g in ((0.031, 0.25), (0.067, 0.2), (0.113, 0.15), (0.171, 0.1)):         # short, cheap room
        k = int(d * SR)
        x[k:] += x[:-k, ::-1] * g
    x = x[:n]
    fade = min(n, int(SR * 1.5))
    x[-fade:] *= np.linspace(1, 0, fade)[:, None]
    return x / (np.sqrt((x ** 2).mean()) + 1e-9) * 0.055


def read_any(path: Path):
    if not path.exists():
        die(f"audio file not found: {path}")
    p = subprocess.run([ffmpeg_exe(), "-loglevel", "error", "-i", str(path), "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"], capture_output=True)
    if p.returncode:
        die(f"cannot decode {path}: {p.stderr.decode(errors='replace')[-300:]}")
    return np.frombuffer(p.stdout, np.float32).reshape(-1, 2).copy()


def db(x):
    return 10 ** (float(x) / 20)


def mix(plan, base: Path, out: Path) -> dict:
    fps = plan["project"]["fps"]
    tl = timeline(plan)
    total = tl[-1][1] + tl[-1][2]
    n = int(round(total / fps * SR))
    rng = np.random.default_rng(plan["project"]["seed"])
    au = plan.get("audio") or {}
    bus = {k: np.zeros((n, 2), np.float32) for k in ("bed", "music", "sfx", "voice")}

    def put(track, x, at, gain):
        if x.ndim == 1:
            x = np.stack([x, x], 1)
        a = int(at * SR)
        if a >= n:
            return
        m = min(len(x), n - a)
        bus[track][a:a + m] += x[:m] * db(gain)

    # one bed runs under everything: it is the cheapest continuity there is
    for b in au.get("beds") or ([{"kind": au.get("bed", "room")}] if au.get("bed", "room") else []):
        b = {"kind": b} if isinstance(b, str) else b
        s0, s1 = float(b.get("from", 0)), float(b.get("to", total / fps))
        m = max(1, int((s1 - s0) * SR))
        if b.get("file"):
            src = read_any(base / b["file"])
            x = np.tile(src, (m // len(src) + 1, 1))[:m]
        else:
            x = bed(b["kind"], m, rng)
        f = min(m // 2, int(SR * 0.6))
        ramp = np.linspace(0, 1, f)[:, None]
        x[:f] *= ramp
        x[-f:] *= ramp[::-1]
        put("bed", x, s0, b.get("gain", 0))
    for mu in au.get("music") if isinstance(au.get("music"), list) else [au["music"]] if au.get("music") else []:
        mu = {"mood": mu} if isinstance(mu, str) else mu
        s0, s1 = float(mu.get("from", 0)), float(mu.get("to", total / fps))
        m = max(1, int((s1 - s0) * SR))
        x = read_any(base / mu["file"])[:m] if mu.get("file") else music(mu.get("mood", "calm"), m, rng)
        f = min(len(x) // 2, int(SR * float(mu.get("fade_in", 1.2))))
        x[:f] *= np.linspace(0, 1, f)[:, None]
        put("music", x, s0, mu.get("gain", 0))
    for s, at, _ in tl:
        for c in s.get("sfx") or []:
            x = read_any(base / c["file"]) if c.get("file") else sfx(c.get("kind"), rng, c.get("dur"))
            put("sfx", x * 0.5, at / fps + float(c.get("at", 0)), c.get("gain", 0))
        for d in s.get("dialogue") or []:
            f = base / "build" / "voice" / f"{d.get('_id', '')}.wav"
            if f.exists():
                put("voice", read_any(f), at / fps + float(d.get("at", 0)), d.get("gain", 0))
    # duck music and bed under speech
    v = np.abs(bus["voice"]).max(1)
    hop = SR // 100
    e = v[: n // hop * hop].reshape(-1, hop).max(1) if n >= hop else np.zeros(1)
    on = np.convolve((e > 0.02).astype(np.float32), np.ones(30) / 30, "same")
    g = np.interp(np.arange(n), np.arange(len(on)) * hop, np.clip(on * 1.6, 0, 1)).astype(np.float32)[:, None]
    master = bus["voice"] + bus["sfx"] + bus["music"] * (1 - g * (1 - db(-9))) + bus["bed"] * (1 - g * (1 - db(-4)))
    for z in au.get("silence") or []:                     # designed silence: everything but voice drops out
        a, b = int(float(z["from"]) * SR), int(float(z["to"]) * SR)
        r = np.ones(n, np.float32)
        r[a:b] = db(z.get("gain", -30))
        k = int(SR * 0.04)
        r = np.convolve(np.pad(r, k, "edge"), np.ones(k) / k, "same")[k:-k]
        master = bus["voice"] + (master - bus["voice"]) * r[:, None]
    peak = np.abs(master).max()
    if peak > 0.95:
        master *= 0.95 / peak
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((master * 32767).astype(np.int16).tobytes())
    return {"seconds": n / SR, "peak": float(peak)}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("plan")
    p.add_argument("--out", default="")
    a = p.parse_args()
    from tts import stamp_ids
    plan, base = load_plan(a.plan)
    stamp_ids(plan)
    out = Path(a.out) if a.out else base / "build" / "mix.wav"
    print(f"wrote {out}: {mix(plan, base, out)}")


if __name__ == "__main__":
    main()
