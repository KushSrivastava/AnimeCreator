#!/usr/bin/env python3
"""Speak every dialogue line in anime.yaml, locally and for free.

    python tts.py anime.yaml            speak new or changed lines into build/voice/
    python tts.py --voices              list voices

Engines (cast.<name>.voice.engine):
  kokoro   default. Kokoro-82M runs on the CPU, Apache-2.0 model, fine for monetised video. ~120 MB, downloaded once.
  piper    set 'model: path/to/voice.onnx'. Check the licence of the individual voice.
  file     you recorded it: set 'file: audio/line.wav' on the dialogue line.
  none     no voice; the line is timed from its length and shown as a subtitle.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import urllib.request
import wave
from pathlib import Path

from ad_common import AUDIO_RATE, digest, die, ffmpeg_exe, load_plan, need, run

KOKORO_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
KOKORO_FILES = {"kokoro-v1.0.int8.onnx": 92361271, "voices-v1.0.bin": 28214398}
LANG = {"a": "en-us", "b": "en-gb", "e": "es", "f": "fr-fr", "h": "hi", "i": "it", "j": "ja", "p": "pt-br", "z": "cmn"}
VOICES = """English (US)  female: af_heart af_bella af_nicole af_sarah af_sky     male: am_adam am_michael am_fenrir am_puck
English (UK)  female: bf_emma bf_isabella bf_alice                   male: bm_george bm_lewis bm_daniel
Hindi         female: hf_alpha hf_beta                               male: hm_omega hm_psi
Japanese      female: jf_alpha jf_gongitsune jf_nezumi jf_tebukuro   male: jm_kumo   (rougher; check by ear)
Spanish ef_dora em_alex | French ff_siwis | Italian if_sara im_nicola | Portuguese pf_dora pm_alex"""


def voice_of(plan, who) -> dict:
    c = plan["cast"].get(who) or {}
    v = c.get("voice")
    v = {"engine": "kokoro", "name": v} if isinstance(v, str) else dict(v or {})
    v.setdefault("engine", "kokoro" if v.get("name") else "none")
    return v


def stamp_ids(plan) -> None:
    """Give each line a stable id from what is said and how, so unchanged lines are never spoken twice."""
    for s in plan["shots"]:
        for d in s.get("dialogue") or []:
            v = {**voice_of(plan, d.get("who")), **(d.get("voice") or {})}
            if d.get("file"):
                v = {"engine": "file", "file": d["file"]}
            d["_voice"] = v
            d["_id"] = f"{s['id']}_{digest(d.get('text', ''), v)}"


def cache_dir() -> Path:
    d = Path(os.environ.get("ANIME_DIRECTOR_CACHE", Path.home() / ".cache" / "anime-director"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def kokoro_engine():
    need("kokoro_onnx", "kokoro-onnx")
    from kokoro_onnx import Kokoro
    d = cache_dir()
    for name, size in KOKORO_FILES.items():
        f = d / name
        if not f.exists() or f.stat().st_size != size:
            print(f"  downloading {name} ({size // 1_000_000} MB, one time) ...", flush=True)
            try:
                urllib.request.urlretrieve(KOKORO_URL + name, f.with_suffix(".part"))
            except OSError as exc:
                die(f"could not download the Kokoro voice model: {exc}\n       Set voice engine to 'none' to continue without voices.")
            if f.with_suffix(".part").stat().st_size != size:
                die(f"{name} downloaded incompletely; run again")
            f.with_suffix(".part").replace(f)
    return Kokoro(str(d / "kokoro-v1.0.int8.onnx"), str(d / "voices-v1.0.bin"))


def to_wav(src: Path, dst: Path, pitch: float = 1.0) -> None:
    """48 kHz mono, silence trimmed, peak-limited; pitch shifts without changing length."""
    f = "silenceremove=start_periods=1:start_threshold=-48dB,areverse,silenceremove=start_periods=1:start_threshold=-48dB,areverse"
    if abs(pitch - 1) > 0.005:
        f += f",aresample={AUDIO_RATE},asetrate={int(AUDIO_RATE * pitch)},aresample={AUDIO_RATE},atempo={1 / pitch:.4f}"
    f += ",loudnorm=I=-18:TP=-3:LRA=9,alimiter=limit=0.8"
    run([ffmpeg_exe(), "-y", "-loglevel", "error", "-i", src, "-af", f, "-ar", str(AUDIO_RATE), "-ac", "1", "-c:a", "pcm_s16le", dst])


def speak(plan, base: Path) -> int:
    stamp_ids(plan)
    out = base / "build" / "voice"
    out.mkdir(parents=True, exist_ok=True)
    engine, made = None, 0
    for s in plan["shots"]:
        for d in s.get("dialogue") or []:
            v, dst, tmp = d["_voice"], out / f"{d['_id']}.wav", out / f"{d['_id']}.raw.wav"
            if dst.exists() or v["engine"] == "none" or not d.get("text") and v["engine"] != "file":
                continue
            say = d.get("say") or re.sub(r"[*_~]", "", d.get("text", ""))
            if v["engine"] == "file":
                src = base / v["file"]
                if not src.exists():
                    die(f"{s['id']}: voice file not found: {v['file']}")
                shutil.copy(src, tmp)
            elif v["engine"] == "kokoro":
                np = need("numpy")
                engine = engine or kokoro_engine()
                name = v.get("name", "af_heart")
                if name not in engine.get_voices():
                    die(f"unknown Kokoro voice '{name}'.\n{VOICES}")
                samples, rate = engine.create(say, voice=name, speed=float(v.get("speed", 1.0)), lang=v.get("lang") or LANG.get(name[0], "en-us"))
                with wave.open(str(tmp), "wb") as w:
                    w.setnchannels(1)
                    w.setsampwidth(2)
                    w.setframerate(rate)
                    w.writeframes((np.clip(samples, -1, 1) * 32767).astype(np.int16).tobytes())
            elif v["engine"] == "piper":
                if not v.get("model"):
                    die("piper needs voice.model: path/to/voice.onnx")
                p = subprocess.run([sys.executable, "-m", "piper", "-m", str(base / v["model"]), "-f", str(tmp)], input=say, text=True, capture_output=True, encoding="utf-8")
                if p.returncode:
                    die(f"piper failed: {p.stderr[-400:]}")
            else:
                die(f"unknown voice engine '{v['engine']}' (kokoro, piper, file, none)")
            to_wav(tmp, dst, float(v.get("pitch", 1.0)))
            tmp.unlink()
            made += 1
            print(f"  {s['id']} {d.get('who')}: {length(dst):.2f}s  \"{d.get('text', '')[:50]}\"", flush=True)
    return made


def length(f: Path) -> float:
    with wave.open(str(f)) as w:
        return w.getnframes() / w.getframerate()


def line_seconds(base: Path, d: dict) -> float:
    f = base / "build" / "voice" / f"{d.get('_id', '')}.wav"
    return length(f) if f.exists() else max(0.8, len(d.get("text", "")) / 14)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("plan", nargs="?")
    p.add_argument("--voices", action="store_true")
    a = p.parse_args()
    if a.voices or not a.plan:
        print(VOICES)
        return
    plan, base = load_plan(a.plan)
    print(f"{speak(plan, base)} line(s) spoken")


if __name__ == "__main__":
    main()
