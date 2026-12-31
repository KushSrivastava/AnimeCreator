"""Reading and writing files so that a crash never leaves half a file."""
import hashlib
import json
import os
import time
from pathlib import Path

from animecreator.errors import AppError


def replace(source: Path, target: Path) -> None:
    """Swap a finished file in. A virus scanner can hold a fresh file for a moment, so try for two seconds."""
    for attempt in range(20):
        try:
            return os.replace(source, target)
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.1)


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        with open(fresh, "w", encoding="utf-8", newline="\n") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        replace(fresh, path)
    finally:
        fresh.unlink(missing_ok=True)


def write_json(path: Path, data) -> None:
    write_text(path, json.dumps(data, ensure_ascii=False, indent=1) + "\n")


def read_json(path: Path):
    for attempt in range(20):
        try:
            return json.loads(path.read_text(encoding="utf-8-sig"))         # PowerShell puts a mark before the text
        except PermissionError:  # someone is swapping the file in right now
            if attempt == 19:
                raise
            time.sleep(0.05)
        except ValueError as error:
            raise AppError("file_broken", f"{path.name} cannot be read: {error}.",
                           f"Correct or delete {path} and run the step again.") from error


def digest(*parts) -> str:
    """A short hash of values and of the content behind paths. A folder counts all its files."""
    total = hashlib.sha256()
    for part in parts:
        if isinstance(part, Path):
            _add_path(total, part)
        else:
            _add(total, b"value", json.dumps(part, ensure_ascii=False, sort_keys=True, default=str).encode())
    return total.hexdigest()[:20]


def _add(total, kind: bytes, data: bytes) -> None:
    total.update(kind + len(data).to_bytes(8, "big") + data)


def _add_path(total, path: Path) -> None:
    if path.is_file():
        with open(path, "rb") as file:
            _add(total, b"file", hashlib.file_digest(file, "sha256").digest())
    elif path.is_dir():
        for child in sorted(p for p in path.rglob("*") if p.is_file()):
            _add(total, b"name", child.relative_to(path).as_posix().encode())
            _add_path(total, child)
    else:
        _add(total, b"missing", b"")
