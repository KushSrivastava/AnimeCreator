"""Tier B: starts Blender for one shot, watches it, and starts it again where it stopped."""
import os
import queue
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

import psutil

from animecreator import ROOT, files, jobs
from animecreator.errors import AppError
from animecreator.schema import BlenderJob, RenderResult, Shot, ShotArt

SCRIPTS = ROOT / "blender"
FFMPEG = ROOT / "tools" / "ffmpeg" / "bin" / "ffmpeg.exe"
RESTARTS = 2
SILENCE = 300                       # seconds without a new frame before Blender counts as stuck
_PNG_END = b"\0\0\0\0IEND\xaeB`\x82"


def program() -> Path:
    """The newest installed Blender, or the one that AC_BLENDER names."""
    named = os.environ.get("AC_BLENDER")
    found = [Path(named)] if named else sorted(Path("C:/Program Files/Blender Foundation").glob("Blender 5.*/blender.exe"))
    if not found or not found[-1].exists():
        raise AppError("blender_missing", f"Blender was not found{f' at {named}' if named else ''}.",
                       "Install Blender 5.3 from blender.org, or set AC_BLENDER to the path of blender.exe.")
    return found[-1]


def is_whole(path: Path, width: int, height: int) -> bool:
    """A finished PNG of the right size. Looks only at its first and last bytes, so it is quick."""
    try:
        with open(path, "rb") as file:
            head = file.read(24)
            if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n" or struct.unpack(">II", head[16:24]) != (width, height):
                return False
            file.seek(-len(_PNG_END), os.SEEK_END)
            return file.read() == _PNG_END
    except OSError:
        return False


def plan(shot: Shot, art: ShotArt, draft: bool = False) -> BlenderJob:
    """The job for one shot: 1080p at 24 frames a second, or half of that size as a draft."""
    width, height, fps = (1280, 720, 24) if draft else (1920, 1080, 24)
    return BlenderJob(shot=shot.id, width=width, height=height, fps=fps, frames=round(shot.seconds * fps), cadence=shot.cadence,
                      template=shot.template, art=(art.width, art.height), layers=art.layers, camera=shot.camera, params=shot.params, seed=shot.seed)


def _pictures(value) -> list[Path]:
    """The files that params name: masks and depth maps."""
    if isinstance(value, dict | list):
        return [path for part in (value.values() if isinstance(value, dict) else value) for path in _pictures(part)]
    return [Path(value)] if isinstance(value, str) and value.lower().endswith(".png") and Path(value).exists() else []


def _keep_what_fits(job: BlenderJob, out: Path) -> None:
    """Frames of another job, damaged frames and frames past the end go. The rest is kept."""
    out.mkdir(parents=True, exist_ok=True)
    stamp = files.digest(job.model_dump(mode="json"), SCRIPTS, *[layer.png for layer in job.layers], *_pictures(job.params))
    mark = out / "job.json"
    same = mark.exists() and files.read_json(mark)["stamp"] == stamp
    for path in out.glob("*.png"):
        fits = path.stem.isdigit() and 1 <= int(path.stem) <= job.frames
        if not (same and fits and is_whole(path, job.width, job.height)):
            path.unlink()
    files.write_json(mark, {**job.model_dump(mode="json"), "stamp": stamp})


def _missing(job: BlenderJob, out: Path) -> int:
    return sum(not is_whole(out / f"{n:05}.png", job.width, job.height) for n in range(1, job.frames + 1))


class _Run:
    """One start of Blender."""

    def __init__(self, exe: Path, out: Path, on_frame):
        self.drawn, self.peak_mb, self.lines = 0, 0.0, []
        self.process = subprocess.Popen(
            [str(exe), "--background", "--factory-startup", "--gpu-backend", "vulkan", "--python-exit-code", "1",
             "--python", str(SCRIPTS / "render_shot.py"), "--", str(out / "job.json"), str(out)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS)
        heard: queue.Queue = queue.Queue()
        threading.Thread(target=lambda: [heard.put(line) for line in self.process.stdout] + [heard.put(None)], daemon=True).start()
        try:
            self._watch(heard, on_frame)
        finally:
            if self.process.poll() is None:
                jobs.stop_tree(self.process.pid)
            self.process.wait()

    def _watch(self, heard: queue.Queue, on_frame) -> None:
        watched, last = psutil.Process(self.process.pid), time.monotonic()
        while True:
            try:
                self.peak_mb = max(self.peak_mb, watched.memory_info().peak_wset / 1024 ** 2)
            except psutil.NoSuchProcess:
                pass
            try:
                line = heard.get(timeout=0.5)
            except queue.Empty:
                if time.monotonic() - last > SILENCE:
                    self.lines.append(f"no new frame for {SILENCE} seconds")
                    return
                continue
            if line is None:
                return
            if line.startswith("AC_FRAME "):
                last = time.monotonic()
                _, number, kind = line.split()
                self.drawn += kind == "drawn"
                if on_frame:
                    on_frame(int(number))
            elif line.strip():
                self.lines = [*self.lines[-60:], line.rstrip()]

    @property
    def script_error(self) -> str | None:
        """The last line of a Python error. Starting again would give the same error."""
        start = next((i for i, line in enumerate(self.lines) if line.startswith("Traceback")), None)
        errors = [line for line in self.lines[start or 0:] if line[:1].isalpha() and ": " in line]
        return errors[0] if start is not None and errors else None


def render(job: BlenderJob, out: Path, on_frame=None) -> RenderResult:
    """Fill `out` with one PNG for each frame. Frames that exist already are kept, so a stopped render goes on."""
    exe, start = program(), time.monotonic()
    out = Path(out).resolve()
    _keep_what_fits(job, out)
    drawn, peak, restarts = 0, 0.0, 0
    if _missing(job, out):
        with jobs.turn(f"Blender, shot {job.shot}"):
            start = time.monotonic()
            for restarts in range(RESTARTS + 1):
                run = _Run(exe, out, on_frame)
                drawn, peak = drawn + run.drawn, max(peak, run.peak_mb)
                if run.script_error:
                    raise AppError("blender_failed", f"Shot {job.shot}: {run.script_error}.", "Correct the shot, or use tier C for it.")
                if not _missing(job, out):
                    break
                print(f"Blender stopped during shot {job.shot}. Exit code {run.process.returncode}.", file=sys.stderr)
            else:
                last = run.lines[-1] if run.lines else "it said nothing"
                raise AppError("blender_failed", f"Blender stopped {RESTARTS + 1} times during shot {job.shot}. Last message: {last}.",
                               "Close other programs and try again, or use tier C for this shot.", retry=True)
    seconds = time.monotonic() - start
    return RenderResult(frames=job.frames, drawn=drawn, seconds=round(seconds, 2), seconds_per_frame=round(seconds / job.frames, 3),
                        peak_mb=round(peak), restarts=restarts)


def clip(frames_dir: Path, out: Path, fps: int) -> Path:
    """The numbered frames as one H.264 clip."""
    out.parent.mkdir(parents=True, exist_ok=True)
    fresh = out.with_name(f"{out.stem}.part.mp4")
    done = subprocess.run(
        [str(FFMPEG), "-y", "-v", "error", "-framerate", str(fps), "-i", str(frames_dir / "%05d.png"),
         "-vf", "scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int,format=yuv420p",
         "-c:v", "libx264", "-crf", "15", "-preset", "medium", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
         "-color_range", "tv", "-movflags", "+faststart", str(fresh)], capture_output=True, encoding="utf-8", errors="replace")
    if done.returncode:
        raise AppError("clip_failed", f"The frames in {frames_dir} could not be joined: {done.stderr.strip()[-300:]}", "Render the shot again.")
    files.replace(fresh, out)
    return out
