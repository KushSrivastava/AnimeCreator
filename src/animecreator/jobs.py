"""One heavy program at a time, and workers that give their memory back by ending."""
import importlib
import msvcrt
import os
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
    deadline = time.monotonic() + wait
    with open(LOCK, "r+b") as file:
        while not _try_lock(file):
            if time.monotonic() > deadline:
                file.seek(0)
                owner = file.read(200).split(b"\n")[0].decode(errors="replace")
                raise AppError("busy", f"Another heavy job is still running: {owner}.", "Wait for it to end and try again.", retry=True)
            time.sleep(0.1)
        try:
            file.seek(0)
            file.write(f"{label} (process {os.getpid()})\n".encode())
            file.flush()
            _wait_for_memory(label, warn_gb, stop_gb, deadline)
            _mine.held = True
            yield
        finally:
            _mine.held = False
            file.seek(_BYTE)
            msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)


def _wait_for_memory(label: str, warn_gb: float, stop_gb: float, deadline: float) -> None:
    free = free_gb()
    if free < warn_gb:
        print(f"Only {free:.1f} GB of memory is free, so {label} may be slow. Biggest programs: {_biggest_programs()}.",
              file=sys.stderr, flush=True)
    while (free := free_gb()) < stop_gb:
        if time.monotonic() > deadline:
            raise AppError("low_memory", f"{label} needs {stop_gb:.1f} GB of free memory and only {free:.1f} GB is free.",
                           f"Close a program and try again. Biggest now: {_biggest_programs()}.", retry=True)
        time.sleep(min(2, max(0.1, deadline - time.monotonic())))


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
        process = subprocess.Popen([sys.executable, "-m", "animecreator.jobs", module, str(ask), str(answer)],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, encoding="utf-8", errors="replace")
        try:
            said = process.communicate(timeout=timeout)[1]
        except subprocess.TimeoutExpired:
            stop_tree(process.pid)
            process.communicate()
            raise AppError("worker_timeout", f"{module} did not finish within {timeout} seconds.", "Try again.", retry=True) from None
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
