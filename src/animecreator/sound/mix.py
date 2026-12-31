"""Stage 9: voices, effects, ambience and music in one track, as long as the picture to the sample."""
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
import soundfile

from animecreator import files, stages, timeline
from animecreator.animate.clips import BIN
from animecreator.errors import AppError
from animecreator.sound import sfx
from animecreator.sound.voice import RATE, read
from animecreator.stages import Stage

LOUD, CEILING = -14.0, -1.5                             # LUFS, and the highest peak in dBTP that the limiter lets through
HIGHEST = -1.1                                         # dBTP in the film itself. The rule is "below -1"
COMPRESSED = ("-c:a", "aac", "-b:a", "256k")          # the sound of the film
DUCK = 10.0                                             # dB that music and ambience go down while someone speaks
SPOKEN = {"shout": 2.0, "tired": -1.5, "whisper": -4.0}
MUSIC = {"calm": "calm", "happy": "hopeful", "funny": "hopeful", "tense": "tense", "action": "action", "sad": "wistful", "eerie": "eerie"}
MUSIC_GAIN = {"action": -2.0, "tense": -4.0}            # dB; all others -5
SHORTEST = 7.0                                          # seconds. A shorter change of mood does not change the music
CROSS = {"bed": 0.4, "music": 1.2}                      # seconds in which one sound turns into the next
PIECE = 45.0                                            # seconds of ambience or music that are made at once
BLOCK = 20 * RATE


@dataclass(frozen=True)
class MixReport:
    lufs: float
    peak: float                                         # dBTP
    duck_db: float                                      # how much lower music and ambience are while someone speaks
    clear_db: float                                     # how far speech lies above everything else
    seconds: float
    left_out: list[str] = field(default_factory=list)


def _db(value: float) -> float:
    return 10 ** (value / 20)


def ambience(kind: str, n: int, rng) -> np.ndarray:
    """What is heard all the time in a place. As loud as the beds of the skill."""
    t = sfx.tools()
    if kind in t.BEDS:
        return t.bed(kind, n, rng)
    sides = []
    for _ in range(2):
        if kind == "fire":
            sound = t.band(t.noise(n, rng), 50, 420) * t.lfo(n, rng, 6, 0.5, 1) * 1.3
            sparks = np.zeros(n, np.float32)
            many = int(n / RATE * 9)
            sparks[rng.integers(0, n, many)] = rng.uniform(1, 5, many) * rng.choice([1, 1, 3], many)
            sound += t.band(sparks, 900, 8000) * 5
        elif kind == "swamp":
            sound = t.band(t.noise(n, rng), 120, 700) * 0.5 * t.lfo(n, rng, 0.5, 0.4, 1)
            for _ in range(max(1, int(n / RATE * 1.6))):               # bubbles, and now and then a frog
                m, at, f = int(RATE * rng.uniform(0.06, 0.16)), rng.integers(0, max(1, n - RATE // 4)), rng.uniform(170, 420)
                part = t.sine(np.linspace(f, 2.1 * f, m), m) * np.hanning(m) * rng.uniform(0.2, 0.7)
                sound[at:at + m] += part[:len(sound[at:at + m])].astype(np.float32)
        elif kind == "cave":
            sound = t.band(t.noise(n, rng), 40, 260) * t.lfo(n, rng, 0.3, 0.5, 1)
            for _ in range(max(1, int(n / RATE * 0.5))):
                m, at, f = RATE // 3, rng.integers(0, max(1, n - RATE)), rng.uniform(900, 1700)
                for echo in range(4):
                    a = at + int(echo * 0.17 * RATE)
                    part = t.sine(f, m) * t.env(m, 0.002, 0.07) * 0.8 * 0.5 ** echo
                    sound[a:a + m] += part[:max(0, len(sound[a:a + m]))]
        elif kind == "snow":                            # snow makes a place quiet: only soft air
            sound = t.band(t.noise(n, rng), 90, 420) * t.lfo(n, rng, 0.35, 0.3, 1) + 0.18 * t.band(t.noise(n, rng), 1200, 3200) * t.lfo(n, rng, 0.6, 0, 1)
        else:
            raise ValueError(f"there is no ambience '{kind}'")
        sides.append(sound)
    sound = np.stack(sides, 1).astype(np.float32)
    return sound / (np.sqrt((sound ** 2).mean()) + 1e-9) * 0.03


def _runs(spans: list[tuple[int, int, str]], shortest: int = 0) -> list[list]:
    """Neighbours of the same kind are one. What is too short goes on with what was there before."""
    result = []
    for start, end, kind in spans:
        if result and (result[-1][2] == kind or end - start < shortest):
            result[-1][1] = end
        elif result and result[-1][1] - result[-1][0] < shortest:
            result[-1][1:] = [end, kind]
        else:
            result.append([start, end, kind])
    return _joined(result)


def _joined(runs: list[list]) -> list[list]:
    result = []
    for run in runs:
        if result and result[-1][2] == run[2]:
            result[-1][1] = run[1]
        else:
            result.append(run)
    return result


def _lay(track: np.ndarray, start: int, end: int, make, cross: float) -> None:
    """Fill a part of a track piece by piece. Each piece fades into the next, so nothing clicks."""
    fade = int(cross * RATE)
    size, at = int(PIECE * RATE), start
    while at < end:
        until = end if end - at < 1.5 * size else at + size
        first, last = max(0, at - fade // 2), min(len(track), until + fade // 2)
        sound = make(last - first)
        ramp = np.sin(np.linspace(0, np.pi / 2, min(fade, len(sound) // 2), dtype=np.float32))[:, None]
        if len(ramp):
            sound[:len(ramp)] *= ramp
            sound[-len(ramp):] *= ramp[::-1]
        track[first:last] += sound
        at = until


def _put(track: np.ndarray, sound: np.ndarray, at: float, gain: float) -> None:
    start = max(0, round(at * RATE))
    part = sound[:max(0, len(track) - start)]
    if len(part):
        track[start:start + len(part)] += (part * _db(gain))[:, None] if track.ndim == 2 else part * _db(gain)


def _speaking(voices: np.ndarray) -> np.ndarray:
    """Where someone speaks, for each hundredth of a second, 0 to 1. Short pauses inside a sentence count as speech."""
    hop = RATE // 100
    level = np.sqrt(np.add.reduceat(np.asarray(voices, np.float32) ** 2, np.arange(0, len(voices), hop)) / hop) > 0.012
    held = np.convolve(level.astype(np.float32), np.ones(61), "same") > 0                  # 0.3 s around speech
    return np.clip(np.convolve(np.pad(held.astype(np.float32), 8, "edge"), np.hanning(19)[1:-1] / np.hanning(19).sum(), "valid")[:len(held)], 0, 1)


def _ffmpeg(*command) -> str:
    done = subprocess.run([str(BIN / "ffmpeg.exe"), "-hide_banner", "-nostats", *map(str, command)], capture_output=True, encoding="utf-8", errors="replace")
    if done.returncode:
        raise AppError("mix_failed", f"FFmpeg could not finish the sound: {done.stderr.strip()[-300:]}", "Run the sound step again.", retry=True)
    return done.stderr


def loudness(path: Path) -> tuple[float, float]:
    """(LUFS, true peak in dBTP) of a finished file."""
    said = _ffmpeg("-i", path, "-vn", "-af", "ebur128=peak=true:framelog=quiet", "-f", "null", "-").rsplit("Summary:", 1)[-1]
    return float(re.search(r"I:\s+(-?[\d.]+|-inf)", said)[1]), float(re.search(r"Peak:\s+(-?[\d.]+|-inf)", said)[1])


def _master(raw: Path, out: Path) -> tuple[float, float]:
    """Bring the whole film to its loudness. The limiter takes a little away, so this needs two or three rounds.

    The film holds compressed sound, whose peaks are a little higher than those of the file it is made from. So the compressed one is measured.
    """
    gain, ceiling = LOUD - loudness(raw)[0], CEILING
    fresh, small = out.with_name(f"{out.stem}.new.wav"), out.with_name(f"{out.stem}.new.m4a")
    for _ in range(6):
        _ffmpeg("-y", "-i", raw, "-af", f"volume={gain:.2f}dB,aresample=192000,alimiter=limit={_db(ceiling):.4f}:attack=4:release=80:level=disabled,aresample={RATE}",
                "-ar", RATE, "-c:a", "pcm_s16le", fresh)
        _ffmpeg("-y", "-i", fresh, *COMPRESSED, small)
        lufs, peak = loudness(small)
        if abs(lufs - LOUD) < 0.3 and peak < HIGHEST:
            break
        gain, ceiling = gain + LOUD - lufs, ceiling - max(0.0, peak - HIGHEST + 0.1)
    small.unlink()
    files.replace(fresh, out)
    return lufs, peak


def run(project) -> MixReport:
    times, voices = timeline.of(project), {line["id"]: line for line in project.read("voice")["lines"]}
    emotions = {line["id"]: line["emotion"] for line in stages.effective(project, "script")["lines"]}
    n = round(times.seconds * RATE)
    folder, work, left_out = project.folder / "audio", project.folder / "audio/work", []
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    # An hour of sound does not fit into memory, so the tracks lie on the disk.
    tracks = {name: np.memmap(work / f"{name}.f32", np.float32, "w+", shape=(n, 2) if name != "voice" else (n,)) for name in ("voice", "sfx", "bed", "music")}
    for id, at in times.lines():
        _put(tracks["voice"], read(project.folder / voices[id]["wav"])[0], at, SPOKEN.get(emotions.get(id), 0.0))
    for shot in times.shots:
        for number, wish in enumerate(shot.sounds):
            kind = wish.kind if wish.kind in {*sfx.OWN, *sfx.tools().SFX} else sfx.for_word(wish.kind, "en")
            if kind is None:
                left_out.append(f"shot {shot.id}: there is no effect '{wish.kind}'")
                continue
            _put(tracks["sfx"], sfx.make(kind, seed=shot.seed * 100 + number), times.starts[shot.id] / timeline.FPS + wish.at, wish.gain - 6)
    left_out += [f"the drawn word '{text['source_text']}' ({text['id']}) is in no list of sound words" for text in _unknown_words(project)]

    def spans(value) -> list[tuple[int, int, str]]:
        found = [(round(times.starts[shot.id] / timeline.FPS * RATE), round((times.starts[shot.id] / timeline.FPS + shot.seconds) * RATE), value(shot)) for shot in times.shots]
        return [*found[:-1], (found[-1][0], n, found[-1][2])]                  # the last one goes on under the end card
    for number, (start, end, kind) in enumerate(_joined([list(span) for span in spans(lambda shot: shot.bed)])):
        if kind != "none":
            rng = np.random.default_rng(100 + number)
            _lay(tracks["bed"], start, end, lambda m, kind=kind, rng=rng: ambience(kind, m, rng), CROSS["bed"])
    if project.settings.get("music", True):
        for number, (start, end, mood) in enumerate(_runs(spans(lambda shot: MUSIC[shot.mood]), int(SHORTEST * RATE))):
            rng, gain = np.random.default_rng(200 + number), _db(MUSIC_GAIN.get(mood, -5.0))
            _lay(tracks["music"], start, end, lambda m, mood=mood, rng=rng, gain=gain: sfx.tools().music(mood, m, rng).astype(np.float32) * gain, CROSS["music"])

    speech = _speaking(tracks["voice"])
    raw, sums = work / "raw.wav", np.zeros(4)            # squares of: voice, background as it is heard, background as it was, samples
    fade_out = int(min(2.5, max(0.3, times.seconds / 4)) * RATE)
    with soundfile.SoundFile(raw, "w", RATE, 2, "FLOAT") as whole, soundfile.SoundFile(work / "voices.wav", "w", RATE, 1, "PCM_16") as alone:
        for start in range(0, n, BLOCK):
            end = min(n, start + BLOCK)
            place = np.arange(start, end)
            talk = np.interp(place / (RATE // 100), np.arange(len(speech)) + 0.5, speech).astype(np.float32)[:, None]
            background, voice = tracks["bed"][start:end] + tracks["music"][start:end], np.asarray(tracks["voice"][start:end])
            lower = background * 10 ** (-DUCK / 20 * talk)
            total = lower + tracks["sfx"][start:end] + voice[:, None]
            total *= np.clip((n - place) / fade_out, 0, 1).astype(np.float32)[:, None] ** 0.7
            whole.write(total)
            alone.write(voice)
            spoken = talk[:, 0] > 0.98
            sums += [(voice[spoken] ** 2).sum(), (lower[spoken] ** 2).mean(axis=1).sum(), (background[spoken] ** 2).mean(axis=1).sum(), spoken.sum()]
    tracks.clear()                                      # Windows deletes no file that is still open
    del background, voice, lower, total
    lufs, peak = _master(raw, folder / "mix.wav")
    files.replace(work / "voices.wav", folder / "voices.wav")
    shutil.rmtree(work, ignore_errors=True)

    def louder(a: float, b: float) -> float:
        return round(10 * np.log10(a / b), 1) if a > 0 and b > 0 else 99.0
    report = MixReport(lufs, peak, louder(sums[2], sums[1]), louder(sums[0], sums[1]), round(times.seconds, 3), left_out)
    files.write_json(project.folder / "mix.json", asdict(report))
    return report


def _unknown_words(project) -> list[dict]:
    texts = {text["id"]: text for text in stages.effective(project, "read")["texts"]}
    drawn = [(texts[note["id"]], note) for note in stages.effective(project, "reading")["texts"] if note["kind"] == "sfx" and note["id"] in texts]
    return [text for text, note in drawn if not (sfx.for_word(text["source_text"], text["source_lang"]) or sfx.for_word(note.get("english") or "", "en"))]


def check(project) -> list[str]:
    report, problems = project.read("mix"), []
    if abs(report["lufs"] - LOUD) > 1:
        problems.append(f"the film has {report['lufs']:.1f} LUFS and should have {LOUD:.0f}")
    if report["peak"] >= -1:
        problems.append(f"the highest peak is {report['peak']:.1f} dBTP and should be below -1")
    if report["duck_db"] < 8:
        problems.append(f"music and ambience go down only {report['duck_db']:.1f} dB under speech")
    if abs(report["seconds"] - timeline.of(project).seconds) > 0.02:
        problems.append("the sound is not as long as the picture")
    return problems


STAGE = Stage("sound", 2, inputs=("shots.yaml", "voice.json", "audio/voice", "script.json", "read.json", "reading.json"), outputs=("audio/mix.wav", "audio/voices.wav", "mix.json"),
              run=run, check=check, settings=("end_card", "music"))
