"""Stage 4: the English script. Every voiced text is in exactly one line, and every line passes the English gate."""
from collections import Counter

from animecreator import english, files, stages
from animecreator.errors import AppError
from animecreator.schema import Beat, Line, Scene, Script, Term
from animecreator.stages import Stage, Waiting
from animecreator.story import glossary
from animecreator.story.cast import VOICED


def _scenes(panels: list[dict]) -> tuple[list[Scene], list[Beat]]:
    """Panels one after another in the same place and time are a scene. Each panel is a beat."""
    groups = []
    for panel in panels:
        place, time = panel["place"] or (groups[-1][0] if groups else ""), panel["time"] or (groups[-1][1] if groups else "")
        if not groups or (place, time) != groups[-1][:2]:
            groups.append((place, time, []))
        groups[-1][2].append(panel)
    scenes, beats = [], []
    for number, (place, time, members) in enumerate(groups, 1):
        scenes.append(Scene(id=f"s_{number:02}", place=place, time=time, mood=Counter(p["mood"] for p in members).most_common(1)[0][0]))
        beats += [Beat(id=f"b_{panel['id']}", scene=scenes[-1].id, panels=[panel["id"]], function=panel["function"], action=panel["action"]) for panel in members]
    return scenes, beats


def _spelling(source: str, text: str, terms: list[Term]) -> list[str]:
    """Names in the source that are not spelled in the line as the glossary has them."""
    return [term.english for term in terms if term.source and term.source.lower() in source.lower() and term.english.lower() not in text.lower()]


def run(project) -> None:
    read, reading = stages.effective(project, "read"), stages.effective(project, "reading")
    terms = [Term(**{key: value for key, value in term.items() if key != "id"}) for term in stages.effective(project, "glossary")["terms"]]
    texts, lines, silent, open_, problems = {t["id"]: t for t in read["texts"]}, [], [], [], []
    scenes, beats = _scenes(reading["panels"])
    written = {id for id, change in stages._edits(project, "reading").get("texts", {}).items() if change and change.get("english")}
    for note in reading["texts"]:
        text = texts[note["id"]]
        guessed = reading["reader"] == "none" and not text.get("sure", True) and any(c.isalpha() for c in text["source_text"])
        if note["kind"] not in VOICED:
            if guessed and note["kind"] == "sign":
                problems.append(f"{note['id']} '{text['source_text']}' was taken for a sign and is not spoken.")
            continue
        words = note["english"] or (text["source_text"] if text["source_lang"] == "en" else "")
        if not any(c.isalpha() for c in words or text["source_text"]):
            silent.append(note["id"])
            if not text["source_text"].strip():
                problems.append(f"Nothing could be read in the balloon {note['id']}, so it is not spoken.")
            elif any(c.isdigit() for c in words or text["source_text"]):
                problems.append(f"{note['id']} '{words or text['source_text']}' has only numbers, so it is not spoken. Write it in words to hear it.")
            continue
        if words and not any(c.isalpha() for c in english.speakable(words, [])):
            silent.append(note["id"])
            problems.append(f"{note['id']} '{words}' is a sound that the voices cannot make, so it is not heard.")
            continue
        if guessed and not note["english"]:
            problems.append(f"{note['id']} was hard to read: '{text['source_text']}'.")
        try:
            english.check(words)
        except AppError:
            open_.append(f"{note['id']} '{text['source_text']}' has no English text yet")
            continue
        wrong = _spelling(text["source_text"], words, terms) if note["english"] else []
        if wrong:
            open_.append(f"{note['id']} '{words}' does not use the name '{wrong[0]}' from the glossary")
            continue
        if note["id"] not in written:                   # what a person wrote stays as it is
            words, about = glossary.fit(note["id"], text["source_text"], text["source_lang"], words)
            problems += [about] if about else []
        lines.append(Line(id=f"l_{note['id'][2:]}", text_ids=[note["id"]], beat=f"b_{text['panel']}", speaker=note["speaker"], source_text=text["source_text"],
                          source_lang=text["source_lang"], text_en=words, emotion=note["emotion"], cut=note.get("cut", False)))
    if open_:
        raise Waiting(f"Lines that need a person: {'; '.join(open_)}. Write them into {project.folder / 'edits/reading.json'} as "
                      '{"texts": {"<id>": {"english": "..."}}}.')
    files.write_json(project.folder / "script.json", Script(scenes=scenes, beats=beats, lines=lines, silent=silent, problems=problems).model_dump(mode="json"))


def told(project) -> list[str]:
    """What a person should look at before the voices speak. Corrections go into edits/reading.json."""
    return project.read("script").get("problems", []) if (project.folder / "script.json").exists() else []


def check(project) -> list[str]:
    """Nothing is lost and nothing is said twice."""
    made, reading = project.read("script"), stages.effective(project, "reading")
    spoken = Counter(id for line in made["lines"] for id in line["text_ids"])
    voiced = {note["id"] for note in reading["texts"] if note["kind"] in VOICED} - set(made["silent"])
    return [f"{id} is in no line" for id in voiced - set(spoken)] + [f"{id} is in {count} lines" for id, count in spoken.items() if count > 1 or id not in voiced]


STAGE = Stage("script", 2, inputs=("read.json", "reading.json", "cast.json", "glossary.json"), outputs=("script.json",), run=run, check=check)
