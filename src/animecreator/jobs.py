"""One heavy program at a time, and workers that give their memory back by ending."""
import ctypes
import importlib
import msvcrt
import os
import struct
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

import psutil

from animecreator import ROOT, files
from animecreator.errors import AppError

LOCK = ROOT / "tools" / "heavy.lock"
_BYTE = 1 << 20                     # the locked byte lies behind the label, so others can still read the label
_mine = threading.local()
_kernel = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel.CreateJobObjectW.restype = ctypes.c_void_p


def free_gb() -> float:
    return psutil.virtual_memory().available / 1024 ** 3


def _biggest_programs(count: int = 3) -> str:
    use = Counter()
    for process in psutil.process_iter(["name", "memory_info"]):
        if process.info["memory_info"]:
            use[process.info["name"]] += process.info["memory_info"].rss
    return ", ".join(f"{name} {size / 1024 ** 2:.0f} MB" for name, size in use.most_common(count))


def _try_lock(file) -> bool:
    file.seek(_BYTE)
    try:
        msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        return True
    except OSError:
        return False


@contextmanager
def turn(label: str, warn_gb: float = 2.5, stop_gb: float = 1.2, wait: float = 3600):
    """Wait for this laptop's one heavy slot. Windows frees the lock by itself when its owner ends or crashes."""
    if getattr(_mine, "held", False):
        yield
        return
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    LOCK.touch()
    clock = Awake()                                     # hours of sleep do not count as waiting
    with open(LOCK, "r+b") as file:
        while not _try_lock(file):
            if clock.look() > wait:
                file.seek(0)
                owner = file.read(200).split(b"\n")[0].decode(errors="replace")
                raise AppError("busy", f"Another heavy job is still running: {owner}.", "Wait for it to end and try again.", retry=True)
            time.sleep(0.1)
        try:
            file.seek(0)
            file.write(f"{label} (process {os.getpid()})\n".encode())
            file.flush()
            _wait_for_memory(label, warn_gb, stop_gb, clock, wait)
            _mine.held = True
            yield
        finally:
            _mine.held = False
            file.seek(_BYTE)
            msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)


@contextmanager
def only_one(folder: Path):
    """Two commands must not work on the same project at once."""
    path = folder / "state" / "in-use.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()
    with open(path, "r+b") as file:
        if not _try_lock(file):
            raise AppError("busy", f"Another command is already working on {folder.name}.", "Wait for it to end, or stop it.", retry=True)
        try:
            yield
        finally:
            file.seek(_BYTE)
            msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)


def _wait_for_memory(label: str, warn_gb: float, stop_gb: float, clock: "Awake", wait: float) -> None:
    free = free_gb()
    if free < warn_gb:
        print(f"Only {free:.1f} GB of memory is free, so {label} may be slow. Biggest programs: {_biggest_programs()}.",
              file=sys.stderr, flush=True)
    while (free := free_gb()) < stop_gb:
        if clock.look() > wait:
            raise AppError("low_memory", f"{label} needs {stop_gb:.1f} GB of free memory and only {free:.1f} GB is free.",
                           f"Close a program and try again. Biggest now: {_biggest_programs()}.", retry=True)
        time.sleep(min(2, max(0.1, wait - clock.passed)))


class Awake:
    """Seconds that this program was really running. While the laptop sleeps nobody looks at it, so a long gap is not counted."""

    def __init__(self):
        self.passed, self._last = 0.0, time.monotonic()

    def look(self) -> float:
        now = time.monotonic()
        self.passed, self._last = self.passed + min(now - self._last, 3.0), now
        return self.passed


def _family() -> ctypes.c_void_p:
    """A Windows job object. Windows ends everything in it when its last owner is gone, and this program is the only owner."""
    if not hasattr(_family, "handle"):
        limits = ctypes.create_string_buffer(144)                   # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        struct.pack_into("<I", limits, 16, 0x2000)                  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        handle = ctypes.c_void_p(_kernel.CreateJobObjectW(None, None))
        if not handle or not _kernel.SetInformationJobObject(handle, 9, limits, len(limits)):
            raise ctypes.WinError(ctypes.get_last_error())
        _family.handle = handle
    return _family.handle


def start(command: list[str], creationflags: int = 0, **options) -> subprocess.Popen:
    """Start a program that ends when this one ends, also when this one is killed."""
    process = subprocess.Popen(command, creationflags=creationflags | 0x4, **options)       # it waits, so nothing escapes the family
    if not _kernel.AssignProcessToJobObject(_family(), ctypes.c_void_p(int(process._handle))):
        problem = ctypes.WinError(ctypes.get_last_error())
        process.kill()
        raise problem
    psutil.Process(process.pid).resume()
    return process


def stop_tree(pid: int) -> None:
    """End a program that we started, with everything it started."""
    try:
        family = [psutil.Process(pid)]
        family += family[0].children(recursive=True)
    except psutil.NoSuchProcess:
        return
    for process in family:
        try:
            process.kill()
        except psutil.NoSuchProcess:
            pass
    psutil.wait_procs(family, timeout=10)


def run_worker(module: str, job: dict, timeout: int) -> dict:
    """Call `module.work(job)` in a new Python process and return its answer."""
    with tempfile.TemporaryDirectory(prefix="ac-") as folder:
        ask, answer = Path(folder, "ask.json"), Path(folder, "answer.json")
        files.write_json(ask, job)
        process = start([sys.executable, "-m", "animecreator.jobs", module, str(ask), str(answer)],
                        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, encoding="utf-8", errors="replace")
        clock, said = Awake(), None
        try:
            while said is None:
                try:
                    said = process.communicate(timeout=1)[1]
                except subprocess.TimeoutExpired:
                    if clock.look() > timeout:
                        raise AppError("worker_timeout", f"{module} did not finish within {timeout} seconds.", "Try again.", retry=True) from None
        finally:
            if process.poll() is None:
                stop_tree(process.pid)
                process.communicate()
        if not answer.exists():
            last = said.strip().splitlines()[-1] if said.strip() else f"exit code {process.returncode}"
            raise AppError("worker_died", f"{module} stopped without an answer: {last}.", "Free some memory and try again.", retry=True)
        result = files.read_json(answer)
    if "error" in result:
        raise AppError(**result["error"])
    return result["ok"]


def _worker_main(module: str, ask: str, answer: str) -> None:
    try:
        result = {"ok": importlib.import_module(module).work(files.read_json(Path(ask)))}
    except AppError as error:
        result = {"error": error.as_dict()}
    files.write_json(Path(answer), result)


if __name__ == "__main__":
    _worker_main(*sys.argv[1:4])
