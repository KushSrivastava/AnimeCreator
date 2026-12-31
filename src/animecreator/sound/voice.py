"""Stage 5: English voices. The only way in is an approved `SpokenLine`. Each line is spoken once and kept."""
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import soundfile

from animecreator import ROOT, english, files, jobs, models, stages
from animecreator.animate.clips import BIN
from animecreator.errors import AppError
from animecreator.schema import Line, Term
from animecreator.stages import Stage

PYTHON = ROOT / "tools/voice/Scripts/python.exe"
RATE, STEP = 48000, 1 / 12                              # a mouth has a new drawing on every second frame
MANNER = {"shout": 1.04, "angry": 1.04, "surprised": 1.03, "afraid": 1.05, "happy": 1.02, "teasing": 0.98, "sad": 0.93, "tired": 0.9, "whisper": 0.92}
TONE = {"shout": (1.03, 2.0), "angry": (0.98, 1.5), "surprised": (1.04, 0.5), "afraid": (1.03, -0.5), "happy": (1.02, 0.0), "teasing": (1.02, 0.0),
        "sad": (0.97, -1.5), "tired": (0.97, -2.0), "whisper": (1.0, -3.5)}                 # pitch and decibels. A little is a feeling, much is another person


@dataclass(frozen=True)
class VoiceFile:
    id: str
    wav: Path
    seconds: float
    onset: float                                        # when the first sound is heard
    mouth: list                                         # [[time, closed | half | open]]


def read(path: Path) -> tuple[np.ndarray, int]:
    with open(path, "rb") as file:
        return soundfile.read(file, dtype="float32")


def write(path: Path, sound: np.ndarray, rate: int = RATE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as file:
        soundfile.write(file, sound, rate, format="WAV", subtype="PCM_16")


def speak(lines: list[english.SpokenLine], folder: Path) -> list[VoiceFile]:
    """Speak the lines that are not in the folder yet."""
    for line in lines:
        if not isinstance(line, english.SpokenLine):
            raise TypeError(f"Only a SpokenLine can be spoken, not {type(line).__name__}. english.approve makes one.")
    todo, names = {}, {}
    for line in lines:
        speed = round(line.speed * MANNER.get(line.emotion, 1.0), 3)
        higher, louder = TONE.get(line.emotion, (1.0, 0.0))
        pitch = round(line.pitch * higher, 3)
        names[line.id] = key = files.digest("voice 1", line.say, line.voice, speed, pitch, *([louder] if louder else []))
        if not (folder / f"{key}.wav").exists():
            todo[key] = {"say": line.say, "voice": line.voice, "speed": speed, "out": str(folder / f"{key}.raw.wav"), "pitch": pitch, "louder": louder}
    if todo:
        folder.mkdir(parents=True, exist_ok=True)
        _run_engine([job for job in todo.values() if not Path(job["out"]).exists()])
        for key, job in todo.items():
            _finish(Path(job["out"]), folder / f"{key}.wav", job["pitch"], job["louder"])
    return [_about(line.id, folder / f"{names[line.id]}.wav") for line in lines]


def _run_engine(lines: list[dict]) -> None:
    if not lines:
        return
    if not PYTHON.exists():
        raise AppError("voice_missing", "The voice program is not installed.", "Run setup.ps1 once.")
    job = Path(lines[0]["out"]).with_name("job.json")
    files.write_json(job, {"model": str(models.path("voice")), "styles": str(models.path("voice_styles")), "lines": lines})
    with jobs.turn("voices"):
        process = jobs.start([str(PYTHON), str(Path(__file__).with_name("voice_worker.py")), str(job)], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                             encoding="utf-8", errors="replace")
        try:
            said = process.communicate(timeout=120 + 20 * len(lines))[1]
        except subprocess.TimeoutExpired:
            raise AppError("voice_failed", "The voice program did not finish in time.", "Run the command again. Lines that are ready are kept.", retry=True) from None
        finally:
            if process.poll() is None:
                jobs.stop_tree(process.pid)
    missing = [line["say"] for line in lines if not Path(line["out"]).exists()]
    if process.returncode or missing:
        last = said.strip().splitlines()[-1] if said.strip() else f"exit code {process.returncode}"
        raise AppError("voice_failed", f"{len(missing)} lines could not be spoken, the first is '{missing[0] if missing else ''}': {last}.", "Run the command again.", retry=True)


def _finish(raw: Path, wav: Path, pitch: float, louder: float = 0.0) -> None:
    """Cut off silence, change the pitch without changing the length, and bring every line to the same loudness, or as much louder as its feeling wants."""
    sound, rate = read(raw)
    loud = np.flatnonzero(np.abs(sound) > 0.012)
    if not len(loud):
        raise AppError("voice_failed", f"{raw.name} is silent.", "Run the command again.", retry=True)
    cut = raw.with_suffix(".cut.wav")
    write(cut, sound[max(0, loud[0] - rate // 100):loud[-1] + rate // 20], rate)
    change = f",asetrate={round(RATE * pitch)},aresample={RATE},atempo={1 / pitch:.5f}" if abs(pitch - 1) > 0.005 else ""
    fresh = raw.with_suffix(".new.wav")
    subprocess.run([str(BIN / "ffmpeg.exe"), "-y", "-v", "error", "-i", str(cut), "-af", f"highpass=f=70,aresample={RATE}{change}", "-ar", str(RATE), "-ac", "1", str(fresh)], check=True)
    sound = read(fresh)[0]
    level = _levels(sound, 0.02)
    sound = sound * 0.1 * 10 ** (louder / 20) / np.sqrt(np.mean(level[level > 0.15 * level.max()] ** 2))
    fade = min(len(sound), RATE // 200)
    sound[-fade:] *= np.linspace(1, 0, fade)
    write(fresh, np.tanh(sound / 0.8) * 0.8)            # only the highest peaks are touched
    files.replace(fresh, wav)
    cut.unlink()
    raw.unlink()


def _levels(sound: np.ndarray, step: float) -> np.ndarray:
    size = max(1, round(RATE * step))
    whole = np.pad(sound, (0, -len(sound) % size)).reshape(-1, size)
    return np.sqrt((whole ** 2).mean(axis=1))


def _mouth(sound: np.ndarray) -> list:
    """How far the mouth is open. A mouth that stays open for long looks dead, so it closes a little now and then."""
    level = _levels(sound, STEP)
    level = level / max(1e-6, np.percentile(level, 90))
    states, open_for = [], 0
    for i, value in enumerate(level[:-1]):
        state = "open" if value > 0.6 else "half" if value > 0.18 else "closed"
        open_for = open_for + 1 if state == "open" else 0
        if open_for > 2:
            state, open_for = "half", 0
        if not states or states[-1][1] != state:
            states.append([round(i * STEP, 3), state])
    end = round(max(0, len(level) - 1) * STEP, 3)
    return [s for s in states if s[0] < end] + [[end, "closed"]]


def lips(sound: np.ndarray, fps: int = 24) -> list[list[float]]:
    """For each frame, how far the mouth is open and how wide it is, both 0 to 1. Dark sounds (o, u) make it round, bright ones (i, s) wide."""
    size = RATE // fps
    whole = np.pad(sound, (0, -len(sound) % size)).reshape(-1, size)
    level = np.sqrt((whole ** 2).mean(axis=1))
    power = np.abs(np.fft.rfft(whole * np.hanning(size), axis=1)) ** 2
    middle = (power @ np.fft.rfftfreq(size, 1 / RATE)) / np.maximum(power.sum(axis=1), 1e-9)
    open_ = np.clip((level / max(0.02, np.percentile(level, 90)) - 0.12) / 0.88, 0, 1)
    wide = np.clip((middle - 500) / 1500, 0, 1)
    open_[-1] = 0
    return [[round(float(a), 2), round(float(b), 2)] for a, b in zip(open_, wide)]


def _about(id: str, wav: Path) -> VoiceFile:
    sound = read(wav)[0]
    return VoiceFile(id, wav, round(len(sound) / RATE, 3), round(float(np.flatnonzero(np.abs(sound) > 0.02)[0]) / RATE, 3), _mouth(sound))


def run(project) -> None:
    people = {person["id"]: person for person in stages.effective(project, "cast")["people"]}
    terms = [Term(**{key: value for key, value in term.items() if key != "id"}) for term in stages.effective(project, "glossary")["terms"]]
    lines = [Line(**line) for line in stages.effective(project, "script")["lines"]]
    approved = [english.approve(line, terms, people[line.speaker]["voice"], people[line.speaker]["speed"], people[line.speaker]["pitch"]) for line in lines if not line.cut]
    folder = project.folder / "audio/voice"
    made = speak(approved, folder)
    files.write_json(project.folder / "voice.json", {"lines": [{**asdict(v), "wav": v.wav.relative_to(project.folder).as_posix(), "say": line.say, "voice": line.voice}
                                                              for v, line in zip(made, approved)]})
    kept = {v.wav.name for v in made}
    for old in folder.glob("*"):                        # versions of lines that have changed
        if old.name not in kept:
            old.unlink()


STAGE = Stage("voice", 4, inputs=("script.json", "cast.json", "glossary.json"), outputs=("voice.json", "audio/voice"), run=run, check=lambda project: [])
