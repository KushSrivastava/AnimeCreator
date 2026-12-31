"""The model files: where they are, fetching what is missing, and never using a damaged or a forbidden one."""
import hashlib
import shutil
import sys
import urllib.error
import urllib.request
from pathlib import Path

from animecreator import ROOT, files
from animecreator.errors import AppError

MANIFEST, FILES = ROOT / "models/manifest.json", ROOT / "models/files"
ALLOWED = {"Apache-2.0", "MIT", "BSD-3-Clause", "CC0-1.0", "CC-BY-4.0"}      # all of them allow films that earn money


def entries() -> list[dict]:
    return files.read_json(MANIFEST)["models"]


def _entry(name: str) -> dict:
    entry = next((e for e in entries() if e["name"] == name), None)
    if entry is None:
        raise AppError("model_unknown", f"There is no model '{name}' in {MANIFEST.name}.", "Use a name from that file.")
    for field in ("code_licence", "weights_licence"):
        if entry[field] not in ALLOWED:
            raise AppError("licence", f"{entry['file']} has the {field.replace('_', ' ')} {entry[field]}, which is not allowed here.",
                           f"Allowed: {', '.join(sorted(ALLOWED))}. Choose another model.")
    return entry


def is_here(name: str) -> bool:
    entry = _entry(name)
    target = FILES / entry["file"]
    return target.exists() and target.stat().st_size == entry["bytes"]


def path(name: str) -> Path:
    """The file of this model. It is fetched the first time, and an interrupted download goes on where it stopped."""
    entry = _entry(name)
    target = FILES / entry["file"]
    if not is_here(name):
        part = target.with_name(target.name + ".part")
        part.parent.mkdir(parents=True, exist_ok=True)
        if entry.get("copy_from") and Path(entry["copy_from"]).exists():
            shutil.copyfile(entry["copy_from"], part)
        else:
            _download(entry, part)
        with open(part, "rb") as file:
            right = not entry["sha256"] or hashlib.file_digest(file, "sha256").hexdigest() == entry["sha256"]
        if not right or part.stat().st_size != entry["bytes"]:
            part.unlink()
            raise AppError("model_damaged", f"{entry['file']} arrived damaged and was removed.", "Run the command again to fetch it again.", retry=True)
        files.replace(part, target)
    return target


def _download(entry: dict, part: Path) -> None:
    have = part.stat().st_size if part.exists() else 0
    if have >= entry["bytes"]:
        part.unlink()
        have = 0
    print(f"Fetching {entry['file']} ({(entry['bytes'] - have) / 1e6:.0f} MB, once)", file=sys.stderr, flush=True)
    try:
        ask = urllib.request.Request(entry["url"], headers={"Range": f"bytes={have}-"} if have else {})
        with urllib.request.urlopen(ask, timeout=30) as answer, open(part, "ab" if answer.status == 206 else "wb") as file:
            shutil.copyfileobj(answer, file, 1 << 20)
    except (urllib.error.URLError, OSError) as error:
        raise AppError("offline", f"{entry['file']} is missing and could not be fetched: {error}.",
                       "Connect to the internet and run the command again. It goes on where it stopped.", retry=True) from error


def session(name: str, threads: int = 6):
    """An ONNX model on the processor. Without its memory pool it gives memory back between pictures of different sizes."""
    import onnxruntime
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads, options.log_severity_level, options.enable_cpu_mem_arena = threads, 3, False
    return onnxruntime.InferenceSession(str(path(name)), options, providers=["CPUExecutionProvider"])
