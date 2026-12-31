"""Listens to the finished voices without being told the language, and compares what it hears with what is written."""
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

from animecreator import files, jobs, models
from animecreator.errors import AppError
from animecreator.sound import voice

MODEL = ("listen", "listen_config", "listen_tokens", "listen_words")
LONGEST = 28.0                                          # seconds. Whisper hears 30 at once
SOUNDS = {"uh", "um", "ah", "oh", "hm", "hmm", "mm", "mmm", "huh", "er", "pff", "pfff", "pfft", "aah", "ooh", "hum"}      # no words, and written in many ways
CRY = re.compile(r"[bdghkrwy]?a{2,}h*|[ghrwy]ah+")          # a gasp or a shout: nobody can spell it, and Whisper makes some word of it
SAME_WORDS = {"okay": "ok"}
NUMBERS = SAME_WORDS | dict(zip("0 1 2 3 4 5 6 7 8 9 10 11 12".split(), "zero one two three four five six seven eight nine ten eleven twelve".split()))


@dataclass(frozen=True)
class ListenReport:
    language: str                                       # en, or the first other language that was heard
    wer: float                                          # wrong words as a part of all words
    failed_lines: list[dict]                            # {id, why, written, heard, wer}
    parts: list[dict] = field(default_factory=list)     # {start, end, language, sure}

    @property
    def bad(self) -> list[dict]:
        """Lines that are silent, foreign or something else. The others only have a word that was heard differently."""
        return [line for line in self.failed_lines if line["why"] != "heard differently"]


def words(text: str) -> list[str]:
    plain = re.sub(r"[^a-z0-9\s]", " ", re.sub(r"['’]", "", text.lower()))
    return [NUMBERS.get(word, word) for word in plain.split() if word not in SOUNDS and not CRY.fullmatch(word)]


def wrong(written: list[str], heard: list[str]) -> int:
    """The number of words that are missing, added or different."""
    row = list(range(len(heard) + 1))
    for i, word in enumerate(written, 1):
        before, row[0] = row[0], i
        for j, other in enumerate(heard, 1):
            before, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, before + (word != other))
    return row[-1]


def alike(written: list[str], heard: list[str]) -> float:
    """How much two short lines sound the same: 0 to 1."""
    return SequenceMatcher(None, "".join(written), "".join(heard)).ratio()


def parts(lines: list[dict]) -> list[list[float]]:
    """Pieces of the track that begin and end between lines."""
    result = []
    for line in sorted(lines, key=lambda line: line["start"]):
        if result and line["end"] - result[-1][0] <= LONGEST and line["start"] - result[-1][1] < 6:
            result[-1][1] = max(result[-1][1], line["end"])
        else:
            result.append([line["start"], line["end"]])
    return [[round(max(0, a - 0.15), 2), round(b + 0.25, 2)] for a, b in result]


def _assigned(lines: list[dict], heard: list[dict]) -> dict[str, list[str]]:
    """Each heard word belongs to the line that is spoken at its time."""
    found = {line["id"]: [] for line in lines}
    for part in heard:
        for word, start, end in part["words"]:
            middle = (start + end) / 2
            nearest = min(lines, key=lambda line: max(line["start"] - middle, middle - line["end"], 0))
            found[nearest["id"]] += words(word)
    return found


def judge(lines: list[dict], heard: list[dict], again: list[dict] = (), silent: set = frozenset()) -> ListenReport:
    """`again`: single lines that were heard a second time, alone. The better hearing counts."""
    said, second = _assigned(lines, heard), {}
    for part in again:
        line = min(lines, key=lambda line: abs(line["start"] - part["start"]) + abs(line["end"] - part["end"]))
        second[line["id"]] = (part["language"], [w for word, *_ in part["words"] for w in words(word)], part["sure"])
    foreign = [part for part in heard if part["language"] != "en"]
    failed, mistakes, total = [], 0, 0
    for line in lines:
        written, best = words(line["say"]), said[line["id"]]
        language, other, sure = second.get(line["id"], ("en", None, 0))
        if other is not None and language == "en" and (wrong(written, other) < wrong(written, best) or len(written) < 4 and alike(written, other) > alike(written, best)):
            best = other
        if "".join(written) == "".join(best):           # "any one" and "anyone" sound the same
            best = written
        count = wrong(written, best)
        rate = count / max(1, len(written))
        mistakes, total = mistakes + min(count, len(written)), total + len(written)
        why = ""
        if line["id"] in silent:
            why = "silent"
        elif rate > 0.2 and language != "en" and sure > 0.6:
            why = f"not English ({language})"
        elif len(written) > 3 and rate > 0.2:
            why = "more than a fifth of the words are heard differently"
        elif len(written) in (2, 3) and rate > 0.6 and alike(written, best) < 0.7 or len(written) == 1 and count and alike(written, best) < 0.5:
            why = "something else is heard"
        elif count:
            why = "heard differently"
        if why:
            failed.append({"id": line["id"], "why": why, "written": line["say"], "heard": " ".join(best), "wer": round(rate, 2)})
    for part in foreign:                                # a whole piece in another language
        for line in lines:
            if part["start"] <= line["start"] < part["end"] and line["id"] not in {f["id"] for f in failed if f["why"] != "heard differently"} and part["sure"] > 0.6:
                failed = [f for f in failed if f["id"] != line["id"]]
                failed.append({"id": line["id"], "why": f"not English ({part['language']})", "written": line["say"], "heard": " ".join(said[line["id"]]), "wer": 1.0})
    return ListenReport(foreign[0]["language"] if foreign else "en", round(mistakes / max(1, total), 4), failed, [{key: part[key] for key in ("start", "end", "language", "sure")} for part in heard])


def hear(wav: Path, pieces: list[list[float]]) -> list[dict]:
    if not voice.PYTHON.exists():
        raise AppError("voice_missing", "The program that listens is not installed.", "Run setup.ps1 once.")
    with tempfile.TemporaryDirectory(prefix="ac-") as folder, jobs.turn("listening to the voices"):
        job, out = Path(folder, "job.json"), Path(folder, "heard.json")
        files.write_json(job, {"model": str([models.path(name) for name in MODEL][0].parent), "wav": str(wav), "parts": pieces, "out": str(out)})
        process = jobs.start([str(voice.PYTHON), str(Path(voice.__file__).with_name("listen_worker.py")), str(job)], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, encoding="utf-8", errors="replace")
        try:
            said = process.communicate(timeout=120 + 30 * len(pieces))[1]
        except subprocess.TimeoutExpired:
            raise AppError("listen_failed", "Listening to the voices did not finish in time.", "Run the check again.", retry=True) from None
        finally:
            if process.poll() is None:
                jobs.stop_tree(process.pid)
        if not out.exists():
            raise AppError("listen_failed", f"The voices could not be heard: {said.strip().splitlines()[-1] if said.strip() else process.returncode}.", "Run the check again.", retry=True)
        return files.read_json(out)


def run(wav: Path, lines: list[dict]) -> ListenReport:
    """`lines`: {id, start, end, say}, in seconds of the track."""
    if not lines:
        return ListenReport("en", 0.0, [])
    sound, rate = voice.read(wav)
    quiet = {line["id"] for line in lines if not (part := sound[int(line["start"] * rate):int(line["end"] * rate)]).size or np.sqrt((part ** 2).mean()) < 0.004}
    heard = hear(wav, parts(lines))
    unsure = {failed["id"] for failed in judge(lines, heard, silent=quiet).failed_lines} - quiet
    again = hear(wav, [[max(0, line["start"] - 0.05), line["end"] + 0.1] for line in lines if line["id"] in unsure]) if unsure else []
    return judge(lines, heard, again, quiet)
