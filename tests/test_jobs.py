"""One heavy job at a time on this laptop, and workers that give their memory back."""
import subprocess
import sys
import time

import psutil
import pytest

from animecreator import files, jobs
from animecreator.errors import AppError

HOLD = """
import sys, time
from pathlib import Path
from animecreator import jobs
jobs.LOCK = Path(sys.argv[1])
with jobs.turn(sys.argv[2], stop_gb=0):
    start = time.time()
    print("in", flush=True)
    time.sleep(float(sys.argv[3]))
    Path(sys.argv[4]).write_text(f"{start} {time.time()}")
"""


def hold(lock, label, seconds, out):
    return subprocess.Popen([sys.executable, "-c", HOLD, str(lock), label, str(seconds), str(out)],
                            stdout=subprocess.PIPE, text=True)


@pytest.fixture
def lock(tmp_path, monkeypatch):
    path = tmp_path / "my [манга] 日本 test" / "heavy.lock"
    monkeypatch.setattr(jobs, "LOCK", path)
    return path


def test_two_processes_never_overlap(lock, tmp_path):
    outs = [tmp_path / "1", tmp_path / "2", tmp_path / "3"]
    for process in [hold(lock, f"job {i}", 0.4, out) for i, out in enumerate(outs)]:
        process.communicate(timeout=30)
        assert process.returncode == 0
    spans = sorted(tuple(map(float, out.read_text().split())) for out in outs)
    assert spans[0][1] <= spans[1][0] and spans[1][1] <= spans[2][0]


def test_a_lock_of_a_dead_process_is_free_again(lock, tmp_path):
    process = hold(lock, "crashed", 60, tmp_path / "never")
    assert process.stdout.readline().strip() == "in"
    process.kill()
    process.communicate()
    start = time.monotonic()
    with jobs.turn("next", stop_gb=0, wait=10):
        assert time.monotonic() - start < 5


def test_waiting_too_long_names_the_running_job(lock, tmp_path):
    process = hold(lock, "render SH04", 60, tmp_path / "never")
    assert process.stdout.readline().strip() == "in"
    try:
        with pytest.raises(AppError) as error, jobs.turn("voice", stop_gb=0, wait=0.3):
            pass
        assert error.value.code == "busy" and error.value.retry and "render SH04" in error.value.message
    finally:
        process.kill()
        process.communicate()


def test_a_turn_inside_a_turn_does_not_wait_for_itself(lock):
    with jobs.turn("outer", stop_gb=0), jobs.turn("inner", stop_gb=0, wait=0.2):
        pass


def test_too_little_memory_waits_and_then_says_so(lock, monkeypatch):
    monkeypatch.setattr(jobs, "free_gb", lambda: 0.5)
    with pytest.raises(AppError) as error, jobs.turn("render", wait=0.3):
        pass
    assert error.value.code == "low_memory" and "0.5 GB" in error.value.message
    with pytest.raises(AppError):  # the lock was given back after the failure
        with jobs.turn("render", wait=0.3):
            pass


def test_low_memory_warns_with_the_biggest_programs(lock, monkeypatch, capsys):
    monkeypatch.setattr(jobs, "free_gb", lambda: 2.0)
    with jobs.turn("render"):
        pass
    said = capsys.readouterr().err
    assert "2.0 GB" in said and "MB" in said


@pytest.fixture
def worker(tmp_path, monkeypatch):
    (tmp_path / "toy_worker.py").write_text(
        "import os, time\nfrom animecreator.errors import AppError\n"
        "def work(job):\n"
        "    if job.get('tell'):\n"
        "        import subprocess, sys\n"
        "        child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        "        open(job['tell'], 'w').write(f'{os.getpid()} {child.pid}')\n"
        "    if job.get('sleep'): time.sleep(job['sleep'])\n"
        "    if job.get('bad'): raise AppError('no_model', 'The model is missing.', 'Run setup.')\n"
        "    if job.get('die'): os._exit(3)\n"
        "    print('noise on stdout')\n"
        "    return {'pid': os.getpid(), 'text': job['text'] * 2}\n", encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    return "toy_worker"


def test_worker_answers_from_its_own_process(worker):
    import os
    result = jobs.run_worker(worker, {"text": "ナ"}, timeout=30)
    assert result["text"] == "ナナ" and result["pid"] != os.getpid()


@pytest.mark.parametrize("job, code", [({"bad": 1}, "no_model"), ({"die": 1}, "worker_died"), ({"sleep": 30}, "worker_timeout")])
def test_worker_problems_become_clear_errors(worker, job, code):
    with pytest.raises(AppError) as error:
        jobs.run_worker(worker, {"text": "", **job}, timeout=4)
    assert error.value.code == code


APP = """
import sys
from pathlib import Path
from animecreator import jobs
jobs.LOCK = Path(sys.argv[1])
with jobs.turn("render", stop_gb=0):
    jobs.run_worker("toy_worker", {"text": "", "tell": sys.argv[2], "sleep": 60}, 90)
"""


def test_a_killed_app_takes_its_programs_along(worker, lock, tmp_path):
    """Otherwise a worker and its FFmpeg go on in the background while the next heavy job already starts."""
    tell = tmp_path / "pids"
    app = subprocess.Popen([sys.executable, "-c", APP, str(lock), str(tell)])
    deadline = time.monotonic() + 20
    while not (tell.exists() and len(tell.read_text().split()) == 2) and time.monotonic() < deadline:
        time.sleep(0.05)
    family = [psutil.Process(int(pid)) for pid in tell.read_text().split()]
    app.kill()
    app.wait()
    alive = psutil.wait_procs(family, timeout=5)[1]
    for process in alive:
        process.kill()
    assert not alive


def test_a_sleeping_laptop_is_not_a_worker_that_takes_too_long(worker, monkeypatch):
    """The clock goes on while the laptop sleeps, the worker does not."""
    real, start = time.monotonic, time.monotonic()

    def clock():
        return real() + (3600 if real() - start > 1 else 0)
    monkeypatch.setattr(time, "monotonic", clock)
    monkeypatch.setattr(subprocess, "_time", clock)
    assert jobs.run_worker(worker, {"text": "ok", "sleep": 2.5}, timeout=20)["text"] == "okok"
