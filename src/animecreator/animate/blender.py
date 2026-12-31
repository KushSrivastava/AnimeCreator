"""Tier B: starts Blender for one shot, watches it, and starts it again where it stopped."""
import os
import queue
import re
import struct
import subprocess
import sys
import threading
import zlib
from pathlib import Path

import psutil

from animecreator import ROOT, files, jobs, screen
from animecreator.animate import clips
from animecreator.errors import AppError
from animecreator.schema import BlenderJob, RenderResult, Shot, ShotArt

SCRIPTS = ROOT / "blender"
FIGURES = ROOT / "figures"          # people, dragons and their movements, for scenes of their own
RESTARTS = 2
SILENCE = 300                       # seconds without a new frame before Blender counts as stuck. Sleep does not count.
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
    """A finished PNG of the right size. A PNG has a checksum for each of its parts, so damage in the middle is found too."""
    try:
        data = memoryview(path.read_bytes())
    except OSError:
        return False
    if len(data) < 45 or data[:8] != b"\x89PNG\r\n\x1a\n" or struct.unpack(">II", data[16:24]) != (width, height) or data[-12:] != _PNG_END:
        return False
    at = 8
    while at < len(data):
        end = at + 8 + int.from_bytes(data[at:at + 4], "big")
        if zlib.crc32(data[at + 4:end]) != int.from_bytes(data[end:end + 4], "big"):
            return False
        at = end + 4
    return True


def plan(shot: Shot, art: ShotArt, draft: bool = False, form: screen.Screen = screen.WIDE) -> BlenderJob:
    """The job for one shot: 1080p at 24 frames a second, or 720p as a draft."""
    (width, height), fps = form.sized(draft), 24
    return BlenderJob(shot=shot.id, width=width, height=height, fps=fps, frames=round(shot.seconds * fps), cadence=shot.cadence,
                      template=shot.template, art=(art.width, art.height), layers=art.layers, camera=shot.camera, params=shot.params, seed=shot.seed)


def _pictures(value) -> list[Path]:
    """The files that params name: masks and depth maps."""
    if isinstance(value, dict | list):
        return [path for part in (value.values() if isinstance(value, dict) else value) for path in _pictures(part)]
    return [Path(value)] if isinstance(value, str) and value.lower().endswith(".png") and Path(value).exists() else []


def scene_files(template: str) -> list[Path]:
    """What the picture of a shot with a scene of its own depends on: the figures, the scene, and every file beside it that its code names."""
    if not template.endswith(".py"):
        return []
    beside = sorted(path for path in Path(template).parent.glob("*") if path.is_file())
    found, todo = [], [Path(template)]
    while todo:
        path = todo.pop()
        found.append(path)
        words = set(re.findall(r"\w+", path.read_text(encoding="utf-8"))) if path.suffix == ".py" and path.exists() else set()
        todo += [other for other in beside if other.stem in words and other not in found and other not in todo]
    return [*sorted(found), FIGURES]


def _stamp(job: BlenderJob) -> str:
    return files.digest(job.model_dump(mode="json"), SCRIPTS, *scene_files(job.template), *[layer.png for layer in job.layers], *_pictures(job.params))


def _is_from(out: Path, stamp: str) -> bool:
    return (out / "job.json").exists() and files.read_json(out / "job.json")["stamp"] == stamp


def _keep_what_fits(job: BlenderJob, out: Path, stamp: str) -> None:
    """Frames of another job, damaged frames and frames past the end go. The rest is kept. Only for the owner of the heavy slot."""
    out.mkdir(parents=True, exist_ok=True)
    same = _is_from(out, stamp)
    for path in out.glob("*.png"):
        fits = path.stem.isdigit() and 1 <= int(path.stem) <= job.frames
        if not (same and fits and is_whole(path, job.width, job.height)):
            path.unlink()
    files.write_json(out / "job.json", {**job.model_dump(mode="json"), "stamp": stamp})


def _frames(job: BlenderJob, out: Path) -> list[Path]:
    return [out / f"{number:05}.png" for number in range(1, job.frames + 1)]


class _Run:
    """One start of Blender."""

    def __init__(self, exe: Path, out: Path, on_frame):
        self.drawn, self.peak_mb, self.lines = 0, 0.0, []
        self.process, self.clock = jobs.start(
            [str(exe), "--background", "--factory-startup", "--gpu-backend", "vulkan", "--python-exit-code", "1",
             "--python", str(SCRIPTS / "render_shot.py"), "--", str(out / "job.json"), str(out)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS), jobs.Awake()
        heard: queue.Queue = queue.Queue()
        threading.Thread(target=lambda: [heard.put(line) for line in self.process.stdout] + [heard.put(None)], daemon=True).start()
        try:
            self._watch(heard, on_frame)
        finally:
            if self.process.poll() is None:
                jobs.stop_tree(self.process.pid)
            self.process.wait()

    def _watch(self, heard: queue.Queue, on_frame) -> None:
        watched, last = psutil.Process(self.process.pid), 0.0
        while True:
            now = self.clock.look()
            try:
                self.peak_mb = max(self.peak_mb, watched.memory_info().peak_wset / 1024 ** 2)
            except psutil.NoSuchProcess:
                pass
            try:
                line = heard.get(timeout=0.5)
            except queue.Empty:
                if now - last > SILENCE:
                    self.lines.append(f"no new frame for {SILENCE} seconds")
                    return
                continue
            if line is None:
                return
            if line.startswith("AC_FRAME "):
                last = now
                _, number, kind = line.split()
                self.drawn += kind == "drawn"
                if on_frame:
                    on_frame(int(number))
            elif line.strip():
                self.lines = [*self.lines[-60:], line.rstrip()]

    @property
    def script_error(self) -> str | None:
        """The last line of a Python error. Starting again would give the same error, unless another program only held a file."""
        start = next((i for i, line in enumerate(self.lines) if line.startswith("Traceback")), None)
        errors = [line for line in self.lines[start or 0:] if line[:1].isalpha() and ": " in line]
        return errors[0] if start is not None and errors and not errors[0].startswith("PermissionError") else None


def render(job: BlenderJob, out: Path, on_frame=None) -> RenderResult:
    """Fill `out` with one PNG for each frame. Frames that exist already are kept, so a stopped render goes on."""
    exe, out, stamp = program(), Path(out).resolve(), _stamp(job)
    drawn, peak, seconds, restarts = 0, 0.0, 0.0, 0
    if not (_is_from(out, stamp) and all(is_whole(path, job.width, job.height) for path in _frames(job, out))):
        with jobs.turn(f"Blender, shot {job.shot}"):
            _keep_what_fits(job, out, stamp)
            for restarts in range(RESTARTS + 1):
                run = _Run(exe, out, on_frame)
                drawn, peak, seconds = drawn + run.drawn, max(peak, run.peak_mb), seconds + run.clock.look()
                if run.script_error:
                    raise AppError("blender_failed", f"Shot {job.shot}: {run.script_error}.", "Correct the shot, or use tier C for it.")
                if all(path.exists() for path in _frames(job, out)):
                    break
                print(f"Blender stopped during shot {job.shot}. Exit code {run.process.returncode}.", file=sys.stderr)
            else:
                last = run.lines[-1] if run.lines else "it said nothing"
                raise AppError("blender_failed", f"Blender stopped {RESTARTS + 1} times during shot {job.shot}. Last message: {last}.",
                               "Close other programs and try again, or use tier C for this shot.", retry=True)
    return RenderResult(frames=job.frames, drawn=drawn, seconds=round(seconds, 2), seconds_per_frame=round(seconds / job.frames, 3),
                        peak_mb=round(peak), restarts=restarts)


def clip(frames_dir: Path, out: Path, fps: int) -> Path:
    """The numbered frames as one H.264 clip. A clip that was made from these frames before is kept."""
    with jobs.turn(f"FFmpeg, {out.name}"):
        return _clip(frames_dir, out, fps)


def _clip(frames_dir: Path, out: Path, fps: int) -> Path:
    mark = frames_dir / "job.json"
    job = files.read_json(mark) if mark.exists() else {"frames": len(list(frames_dir.glob("*.png"))), "stamp": ""}
    if job["stamp"] and out.exists() and clips.about(out) == (job["frames"], job["stamp"]):
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    fresh = out.with_name(f"{out.stem}.part.mp4")
    process = jobs.start(
        [str(clips.BIN / "ffmpeg.exe"), "-y", "-v", "error", "-framerate", str(fps), "-i", str(frames_dir).replace("%", "%%") + "/%05d.png",
         "-vf", "scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int,format=yuv420p",
         "-c:v", "libx264", "-crf", "15", "-preset", "medium", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
         "-color_range", "tv", "-metadata", f"comment={job['stamp']}", "-movflags", "+faststart", str(fresh)],
        stderr=subprocess.PIPE, encoding="utf-8", errors="replace")
    said, found = process.communicate()[1].strip()[-300:], clips.about(fresh)[0]
    if process.returncode or found != job["frames"]:
        fresh.unlink(missing_ok=True)
        raise AppError("clip_failed", f"Only {found} of the {job['frames']} frames in {frames_dir} could be joined. {said}", "Render the shot again.", retry=True)
    files.replace(fresh, out)
    return out
