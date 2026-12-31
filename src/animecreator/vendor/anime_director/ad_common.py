"""Shared helpers for the anime-director scripts. Pure Python + pip wheels; no GPU, no system libraries."""
from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
SHOT_ID = re.compile(r"^SH\d{2,3}[a-z]?$")
AUDIO_RATE = 48000


def die(msg: str) -> None:
    raise SystemExit(f"ERROR: {msg}")


def need(module: str, pip_name: str | None = None):
    """Import a dependency or stop with the exact command that installs it."""
    try:
        return __import__(module)
    except ImportError:
        die(f"Python package '{module}' is missing. Run: {sys.executable} -m pip install {pip_name or module}\n"
            f"       (or everything at once: pip install -r {SKILL_ROOT / 'scripts' / 'requirements.txt'})")


def ffmpeg_exe() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001
        die("ffmpeg not found. Run: pip install imageio-ffmpeg  (bundles a free static ffmpeg)")


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    p = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, encoding="utf-8", errors="replace", **kw)
    if p.returncode != 0:
        die(f"command failed: {' '.join(map(str, cmd[:4]))} ...\n{p.stderr[-1500:]}")
    return p


def load_plan(path: str | Path) -> tuple[dict, Path]:
    need("yaml", "PyYAML")
    import yaml
    path = Path(path).resolve()
    if path.is_dir():
        path = path / "anime.yaml"
    if not path.exists():
        die(f"plan not found: {path}")
    try:
        plan = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        die(f"{path.name} is not valid YAML: {exc}")
    if not isinstance(plan, dict) or not isinstance(plan.get("shots"), list) or not plan["shots"]:
        die(f"{path.name}: needs a top-level 'project' mapping and a non-empty 'shots' list")
    proj = plan.setdefault("project", {})
    proj.setdefault("id", "PROJ")
    proj.setdefault("fps", 24)
    proj.setdefault("size", [1280, 720])
    proj.setdefault("seed", 7)
    proj.setdefault("cadence", 2)
    plan.setdefault("cast", {})
    plan.setdefault("audio", {})
    return plan, path.parent


def digest(*parts) -> str:
    h = hashlib.sha1()
    for p in parts:
        h.update(p if isinstance(p, bytes) else json.dumps(p, sort_keys=True, default=str).encode("utf-8"))
        h.update(b"\0")
    return h.hexdigest()[:16]


# --- easing and keyframes -------------------------------------------------------------------------

def ease(u: float, kind: str = "inout") -> float:
    u = min(1.0, max(0.0, u))
    if kind == "linear":
        return u
    if kind == "hold":
        return 0.0 if u < 1 else 1.0
    if kind == "in":
        return u ** 3
    if kind == "out":
        return 1 - (1 - u) ** 3
    if kind == "snap":            # sakuga timing: almost all of the travel in the first third
        return 1 - (1 - u) ** 6
    if kind == "back":            # anticipation dip, then overshoot and settle
        s = 1.7 * 1.525
        v = u * 2
        if v < 1:
            return 0.5 * (v * v * ((s + 1) * v - s))
        v -= 2
        return 0.5 * (v * v * ((s + 1) * v + s) + 2)
    if kind == "bounce":
        n, d = 7.5625, 2.75
        if u < 1 / d:
            return n * u * u
        if u < 2 / d:
            u -= 1.5 / d
            return n * u * u + 0.75
        if u < 2.5 / d:
            u -= 2.25 / d
            return n * u * u + 0.9375
        u -= 2.625 / d
        return n * u * u + 0.984375
    return 0.5 - 0.5 * math.cos(math.pi * u)   # inout


def key(track, t: float, default=0.0):
    """Sample a keyframe track. track is a constant or [[t, value, ease?], ...]; the ease belongs to the
    segment that ARRIVES at that key. String values step, numbers interpolate."""
    if track is None:
        return default
    if not isinstance(track, list):
        return track
    if not track:
        return default
    if t <= track[0][0]:
        return track[0][1]
    for a, b in zip(track, track[1:]):
        if t < b[0]:
            if isinstance(b[1], str) or isinstance(a[1], str):
                return a[1]
            u = (t - a[0]) / max(1e-6, b[0] - a[0])
            return a[1] + (b[1] - a[1]) * ease(u, b[2] if len(b) > 2 else "inout")
    return track[-1][1]


def is_moving(track) -> bool:
    return isinstance(track, list) and len({str(k[1]) for k in track}) > 1


# --- timing -----------------------------------------------------------------------------------------

def shot_frames(shot: dict, fps: int) -> int:
    return max(1, int(round(float(shot.get("dur", 3)) * fps)))


def timeline(plan: dict) -> list[tuple[dict, int, int]]:
    """[(shot, start_frame, n_frames)]. Transitions never consume running time in this engine."""
    fps, out, at = plan["project"]["fps"], [], 0
    for s in plan["shots"]:
        n = shot_frames(s, fps)
        out.append((s, at, n))
        at += n
    return out


def srt_time(sec: float) -> str:
    ms = int(round(sec * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
