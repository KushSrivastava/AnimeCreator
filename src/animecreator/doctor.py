"""What is ready on this laptop and what is missing. Looks only, changes nothing."""
import importlib.metadata
import shutil
import subprocess
import tomllib
from pathlib import Path

from animecreator import ROOT, jobs, models
from animecreator.animate import blender, clips
from animecreator.errors import AppError
from animecreator.readers import base
from animecreator.sound import voice

FILTERS = {"ass", "ebur128", "blackdetect", "freezedetect", "alimiter", "fade"}
UNUSED = {"depth"}                                      # no step needs it yet; the template `depth_plate` can use it
FONTS = ("seguisb.ttf", "segoeui.ttf")


def _packages() -> tuple[str, str]:
    wanted = [line.split(">")[0].split("=")[0].split("[")[0].strip() for line in tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]]
    missing = []
    for name in wanted:
        try:
            importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            missing.append(name)
    return ("missing", f"{', '.join(missing)}. Run setup.ps1.") if missing else ("ok", f"{len(wanted)} packages")


def _ffmpeg() -> tuple[str, str]:
    exe = clips.BIN / "ffmpeg.exe"
    if not exe.exists() or not (clips.BIN / "ffprobe.exe").exists():
        return "missing", "Run setup.ps1."
    said = subprocess.run([str(exe), "-hide_banner", "-filters"], capture_output=True, encoding="utf-8", errors="replace").stdout
    absent = FILTERS - {line.split()[1] for line in said.splitlines() if len(line.split()) > 2}
    return ("missing", f"This FFmpeg has no {', '.join(sorted(absent))}. Run setup.ps1.") if absent else ("ok", str(clips.BIN))


def _blender() -> tuple[str, str]:
    try:
        exe = blender.program()
    except AppError as error:
        return "missing", f"{error.message} {error.next_step} Films are made in the simpler tier C until then."
    said = subprocess.run([str(exe), "--version"], capture_output=True, encoding="utf-8", errors="replace").stdout.splitlines()
    return "ok", said[0] if said else str(exe)


def _models() -> tuple[str, str]:
    missing = [entry["name"] for entry in models.entries() if entry["name"] not in UNUSED and not models.is_here(entry["name"])]
    return ("missing", f"{', '.join(missing)}. Run setup.ps1 -Models, or they are fetched when they are needed.") if missing else ("ok", f"{len(models.entries())} files")


def _voices() -> tuple[str, str]:
    return ("ok", str(voice.PYTHON.parent.parent)) if voice.PYTHON.exists() else ("missing", "The voice program is not installed. Run setup.ps1.")


def _fonts() -> tuple[str, str]:
    missing = [name for name in FONTS if not Path("C:/Windows/Fonts", name).exists()]
    return ("missing", f"{', '.join(missing)} for subtitles") if missing else ("ok", "Segoe UI")


def _disk() -> tuple[str, str]:
    free = shutil.disk_usage(ROOT).free / 1e9
    return ("ok" if free > 5 else "low"), f"{free:.0f} GB free{'' if free > 5 else '. A film of ten minutes needs about 5 GB while it is made'}"


def _memory() -> tuple[str, str]:
    free = jobs.free_gb()
    return ("ok" if free > 2.5 else "low"), f"{free:.1f} GB free{'' if free > 2.5 else f'. Close something. Biggest: {jobs._biggest_programs()}'}"


def _readers() -> tuple[str, str]:
    """Only whether a key is there. The key itself is never shown."""
    keys = {name: bool(base.secret(key)) for name, key in (("gemini", "GEMINI_API_KEY"), ("openrouter", "OPENROUTER_API_KEY"))}
    return "ok", f"handoff works without a key. Keys: {', '.join(f"{name} {'yes' if there else 'no'}" for name, there in keys.items())}"


LOOKS = {"packages": _packages, "FFmpeg": _ffmpeg, "Blender": _blender, "models": _models, "voices": _voices, "fonts": _fonts, "disk": _disk, "memory": _memory, "readers": _readers}


def run() -> dict[str, tuple[str, str]]:
    """Name -> (ok, missing, low or unchecked; what a person should know)."""
    found = {}
    for name, look in LOOKS.items():
        try:
            found[name] = look()
        except Exception as error:  # noqa: BLE001 - one look that breaks must not hide the others
            found[name] = "unchecked", f"{type(error).__name__}: {error}"
    return found
