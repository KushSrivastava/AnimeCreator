"""Measures the targets of SPEC.md, section 8, on the test pages and on the finished films, and writes docs/ACCURACY.md. Misses are written down too.

    .venv/Scripts/python.exe scripts/evaluate.py en        one language of the test comic: en, ja or ko. One at a time, because of the memory
    .venv/Scripts/python.exe scripts/evaluate.py layouts   drawn pages with known answers
    .venv/Scripts/python.exe scripts/evaluate.py report    the finished films, and the page itself
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from animecreator import files, projects, stages  # noqa: E402
from test_read import letters_right, matched, plain  # noqa: E402

NUMBERS = ROOT / "tools/accuracy.json"
LANGUAGES = {"en": "English", "ja": "Japanese", "ko": "Korean"}


def keep(name: str, numbers: dict) -> None:
    files.write_json(NUMBERS, {**(files.read_json(NUMBERS) if NUMBERS.exists() else {}), name: numbers})
    print(json.dumps(numbers, ensure_ascii=False, indent=1))


def overlap(a, b) -> float:
    x, y = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    both = max(0, x) * max(0, y)
    return both / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - both)


def in_order(found: list, wanted: list) -> tuple[int, int]:
    """How many wanted panels were found and come right after the ones that should come before them."""
    places = [max(range(len(found)), key=lambda i: overlap(found[i], box)) if found and max(overlap(f, box) for f in found) > 0.5 else None for box in wanted]
    return sum(place is not None and all(before is None or before < place for before in places[:i]) for i, place in enumerate(places)), len(wanted)


def comic(lang: str) -> None:
    from animecreator import film  # noqa: F401 - makes the stages known
    truth = json.loads((ROOT / f"tests/truth/ep14-{lang}.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="ac-evaluate-") as home:
        os.environ["AC_PROJECTS"] = home
        project = projects.create(ROOT / "tests/pages/ep14" / lang, "licensed", source_lang=lang, direction="ltr")
        start = time.monotonic()
        for name in ("ingest", "read"):
            result = stages.run(project, name, force=True)
            if result.status != "done":
                raise SystemExit(result.error)
        seconds, found = time.monotonic() - start, project.read("read")
    good = panels = right = letters = missed = kinds = count = extra = 0
    wrong = []
    for page, answer in zip(found["pages"], truth["pages"]):
        a, b = in_order([p["bbox"] for p in sorted(found["panels"], key=lambda p: p["order"]) if p["page"] == page["id"]], [p["bbox"] for p in answer["panels"]])
        good, panels = good + a, panels + b
        mine, speech = [t for t in found["texts"] if t["page"] == page["id"]], [t for t in answer["texts"] if t["kind"] == "speech"]
        pairs = matched(mine, speech)
        taken = {text["id"] for _, text in matched(mine, answer["texts"]) if text}
        extra += sum(text["id"] not in taken for text in mine)
        for wanted, text in pairs:
            goal = plain(wanted["text"])
            read = plain(text["source_text"]) if text else ""
            hits = letters_right(read, goal)
            letters, right, missed, count, kinds = letters + len(goal), right + hits, missed + (text is None), count + 1, kinds + bool(text and text["kind"] == "speech")
            if text is None or goal and hits / len(goal) < 0.9:     # a balloon with "!!" has no letters
                wrong.append([wanted["text"], text["source_text"] if text else "(not found)"])
    keep(f"comic-{lang}", {"panels_in_order": good, "panels": panels, "letters_right": right, "letters": letters, "lines_missed": missed, "lines": count, "speech_as_speech": kinds, "extra_texts": extra, "seconds": round(seconds), "wrong": wrong})


def layouts() -> None:
    import synth
    from animecreator.read import panels
    from test_layouts import SEEDS
    from test_panels import bgr
    numbers = {}
    for layout in synth.LAYOUTS:
        good = count = 0
        for seed in SEEDS:
            page, truth = synth.page(layout, "ja" if seed % 2 else "en", seed)
            a, b = in_order([panel.bbox for panel in panels.find(bgr(page), truth["direction"])], [p["bbox"] for p in truth["panels"]])
            good, count = good + a, count + b
        numbers[layout] = [good, count]
    keep("layouts", numbers)


def _speakers(folder: Path) -> str:
    """The speakers that the page reader gave, before any correction, against what was read by eye. Only for the test comic."""
    settings = files.read_json(folder / "project.json")
    source = Path(settings["source"])
    if source.parent.name != "ep14":
        return ""
    if source.name != "en":
        return "not measured: the answer was written with the truth at hand"
    truth = json.loads((ROOT / f"tests/truth/ep14-{source.name}.json").read_text(encoding="utf-8"))
    read, reading, cast = (files.read_json(folder / f"{name}.json") for name in ("read", "reading", "cast"))
    names, said = {p["id"]: p["name"].lower() for p in cast["people"]}, {t["id"]: t["speaker"] for t in reading["texts"]}
    good = count = 0
    for page, answer in zip(read["pages"], truth["pages"]):
        for wanted, text in matched([t for t in read["texts"] if t["page"] == page["id"]], [t for t in answer["texts"] if t["kind"] == "speech" and t["speaker"]]):
            count += 1
            good += bool(text) and names.get(said.get(text["id"]), said.get(text["id"], "")).lower() == wanted["speaker"].lower()
    return f"{good} of {count} ({good / count:.0%}, {settings['reader']})"


def films() -> list[dict]:
    result = []
    for path in sorted((ROOT / "projects").glob("*/out/report.json")):
        folder, report = path.parents[1], files.read_json(path)
        checks = {check["name"]: check for check in report["checks"]}
        number = lambda check, key: checks[check]["numbers"].get(key, "not measured")  # noqa: E731
        result.append({"film": folder.name, "file": report["film"], "good": report["good"], "seconds": number("format", "seconds"), "shots": number("plan", "shots"), "lines": number("plan", "lines"),
                       "language": number("voices", "language"), "wer": number("voices", "wer"), "offset": number("subtitles", "largest_offset_ms"), "length_off": number("format", "length_off"),
                       "black": number("black", "parts"), "frozen": number("frozen", "parts"), "lufs": number("loudness", "lufs"), "speakers": _speakers(folder),
                       "not_in_the_film": sum("is not in the film" in problem for problem in checks["voices"]["problems"]), "failed": [f"{c['name']}: {p}" for c in report["checks"] if c["status"] != "ok" for p in c["problems"]]})
    return result


def report() -> None:
    known, made = files.read_json(NUMBERS), films()
    part = lambda a, b: f"{a} of {b} ({a / b:.1%})"  # noqa: E731
    met = lambda good: "met" if good else "**missed**"  # noqa: E731
    out = ["# Accuracy", "", "Measured by `scripts/evaluate.py` on this laptop. The targets are those of SPEC.md, section 8. The test comic is Pepper&Carrot episode 14 by David Revoy (CC BY 4.0), compared with answers that were read by eye.", "",
           "## Reading the test comic, before any correction", "", "| | Panels in order (≥ 95 %) | Letters in balloons (English ≥ 95 %) | Lines not found (0) | Balloons taken for speech | Things that are no lettering | Seconds for 6 pages |", "|---|---|---|---|---|---|---|"]
    for lang, name in LANGUAGES.items():
        if n := known.get(f"comic-{lang}"):
            letters = part(n["letters_right"], n["letters"]) + (f", {met(n['letters_right'] / n['letters'] >= 0.95)}" if lang == "en" else "")
            out.append(f"| {name} | {part(n['panels_in_order'], n['panels'])}, {met(n['panels_in_order'] / n['panels'] >= 0.95)} | {letters} | {n['lines_missed']}, {met(not n['lines_missed'])} | {n['speech_as_speech']} of {n['lines']} | {n['extra_texts']} | {n['seconds']} |")
    out += ["", "Lines with fewer than nine letters in ten right:", ""]
    out += [f"- {LANGUAGES[lang]}: written “{a}”, read “{b}”".replace("\n", " ") for lang in LANGUAGES for a, b in known.get(f"comic-{lang}", {}).get("wrong", [])] or ["- none"]
    if n := known.get("layouts"):
        out += ["", "## Reading order on drawn pages", "", "| Layout | Panels in order |", "|---|---|", *(f"| {name.replace('_', ' ')} | {part(*pair)}, {met(pair[0] / pair[1] >= 0.95)} |" for name, pair in n.items())]
    out += ["", "## Finished films", "", "| Film | Length | Shots, lines | Language heard | Words heard differently | Voice and subtitle apart (≤ 100 ms) | Length against plan (≤ 2 %) | Black or frozen parts (0) | Lines missing (0) | Right speaker before corrections (≥ 90 %) |", "|---|---|---|---|---|---|---|---|---|---|"]
    for f in made:
        wer = f"{f['wer']:.1%}" if isinstance(f["wer"], float) else f["wer"]
        out.append(f"| {f['film']} | {int(f['seconds'] // 60)}:{int(f['seconds'] % 60):02} | {f['shots']}, {f['lines']} | {f['language']} | {wer} | {f['offset']} ms | {f['length_off']:.2%} | {f['black']} + {f['frozen']} | {f['not_in_the_film']} | {f['speakers'] or 'no answers to compare with'} |")
    failed = [f"- {f['film']}: {problem}" for f in made for problem in f["failed"]]
    out += ["", "Checks that did not pass:", "", *(failed or ["- none"]), "", "## What these numbers do not say", "",
            "- Letters that were read although they are not there are not counted, only those that are missing or wrong.", "- The setting for Korean lettering was chosen on the same six pages. On another comic expect less. Without it 275 of 306 letters were right.",
            "- Six pages of one comic and drawn pages are few. A comic with another drawing style can be read worse.", "- The speakers were given by Claude Code through files, and the answers to compare with were read by Claude Code too. So that number says little about a stranger's comic. No hosted reader was tried, because that would send pages to another company.",
            "- The voices were checked by a program that listens (Whisper). Whether they sound right only a person can judge.", "- A film whose shots are scenes of their own has no comic drawing to compare with, so the art check says nothing about it.", ""]
    files.write_text(ROOT / "docs/ACCURACY.md", "\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "report"
    {"layouts": layouts, "report": report}.get(what, lambda: comic(what))()
