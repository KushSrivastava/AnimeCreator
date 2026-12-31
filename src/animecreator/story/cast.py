"""Stage 3: who is who, who says what and what each panel shows. A reader is asked; without one, rules give a simple answer."""
from collections import Counter

import cv2

from animecreator import files, images, stages
from animecreator.errors import AppError
from animecreator.readers import base
from animecreator.schema import Card, PanelNote, Person, Story, Term, TextNote
from animecreator.stages import Stage, Waiting
from animecreator.story import glossary

VOICED = ("speech", "thought", "narration")
NARRATOR, SOMEONE = "narrator", "someone"
OWN = "t_own_"                                          # so begin the ids of lettering that a person added. No reader is asked about it
# Which voices fit whom, the best first: name, speed, pitch.
VOICES = {
    ("female", "child"): [("af_bella", 1.03, 1.10), ("af_sky", 1.0, 1.12), ("af_jessica", 1.0, 1.1)],
    ("female", "young"): [("af_heart", 1.03, 1.03), ("af_bella", 1.0, 1.0), ("af_sarah", 1.0, 1.04), ("af_nova", 1.0, 1.0)],
    ("female", "adult"): [("af_kore", 1.0, 1.0), ("bf_emma", 1.0, 1.0), ("af_aoede", 1.0, 1.0), ("af_sarah", 1.0, 0.98), ("af_alloy", 1.0, 0.97)],
    ("female", "old"): [("bf_emma", 0.97, 0.94), ("bf_isabella", 0.93, 0.9), ("bf_alice", 0.95, 0.92), ("bf_lily", 0.93, 0.9)],
    ("male", "child"): [("am_puck", 1.04, 1.16), ("am_liam", 1.03, 1.16), ("am_eric", 1.03, 1.18)],
    ("male", "young"): [("am_fenrir", 1.03, 1.03), ("am_puck", 1.0, 1.02), ("am_liam", 1.0, 1.0), ("am_eric", 1.0, 1.0)],
    ("male", "adult"): [("am_michael", 1.0, 1.0), ("bm_george", 1.0, 1.0), ("am_onyx", 1.0, 0.98), ("am_echo", 1.0, 1.0), ("bm_fable", 1.0, 1.0)],
    ("male", "old"): [("bm_lewis", 0.95, 0.94), ("bm_daniel", 0.94, 0.92), ("bm_fable", 0.94, 0.92), ("am_onyx", 0.93, 0.9)],
}


def _marked(project, page: dict, panels: list[dict], texts: list[dict]):
    """The page with red panel numbers and small ids beside the lettering."""
    picture = images.read(project.folder / page["file"])
    scale = min(1.0, 1600 / max(picture.shape[:2]))
    picture = images.fit(picture, 1600)

    def tag(text, x, y, size, colour):
        (w, h), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, size, 2)
        x, y = max(0, min(x, picture.shape[1] - w)), max(h + 2, y)
        cv2.rectangle(picture, (x, y - h - 4), (x + w + 4, y + 4), (255, 255, 255), -1)
        cv2.putText(picture, text, (x + 2, y), cv2.FONT_HERSHEY_SIMPLEX, size, colour, 2, cv2.LINE_AA)
    for panel in panels:
        x0, y0, x1, y1 = (round(v * scale) for v in panel["bbox"])
        cv2.rectangle(picture, (x0, y0), (x1, y1), (0, 0, 230), 2)
        tag(str(panel["order"] + 1), x0 + 4, y0 + 26, 0.9, (0, 0, 230))
    for text in texts:
        x0, y0, _, _ = (round(v * scale) for v in text["bbox"])
        tag(text["id"], x0, y0 - 4, 0.45, (200, 60, 0))
    return images.write(project.folder / "ask" / f"page-{page['number']:03}.jpg", picture)


def _pictures(project, read: dict, pages: list[dict], with_panels: bool) -> list:
    made = []
    for page in pages:
        panels = [p for p in read["panels"] if p["page"] == page["id"]]
        made.append(_marked(project, page, panels, [t for t in read["texts"] if t["page"] == page["id"]]))
        if with_panels:                                 # a panel on its own shows eyes and mouths large enough to give their places
            whole = images.read(project.folder / page["file"])
            for panel in panels:
                x0, y0, x1, y1 = panel["bbox"]
                made.append(images.write(project.folder / "ask" / f"panel-{panel['order'] + 1:03}.jpg", images.fit(whole[y0:y1, x0:x1], 1500)))
    return made


def _ask(project, read: dict, reader) -> tuple[Story, list[str]]:
    """The answers for all pages as one story. Answers that arrived are kept, so that nothing is asked twice."""
    total, waiting, problems = Story(), [], []
    for start in range(0, len(read["pages"]), reader.pages_at_once):
        pages = read["pages"][start:start + reader.pages_at_once]
        ids = {page["id"] for page in pages}
        task = f"story-{start // reader.pages_at_once + 1}"
        context = {"panels": [{"number": p["order"] + 1, "id": p["id"], "page": p["page"], "size": [p["bbox"][2] - p["bbox"][0], p["bbox"][3] - p["bbox"][1]]}
                              for p in read["panels"] if p["page"] in ids],
                   "texts": [{**{key: t[key] for key in ("id", "panel", "kind", "source_text", "source_lang")},
                              **({"seconds": glossary.room(t["source_text"], t["source_lang"])} if t["source_lang"] != "en" else {})} for t in read["texts"] if t["page"] in ids and not t["id"].startswith(OWN)]}
        if reader.name != "handoff":
            context |= {"known_cast": [p.model_dump() for p in total.cast], "known_glossary": [g.model_dump() for g in total.glossary], "so_far": total.so_far}
        kept = project.folder / "ask" / f"{task}.{reader.name}.json"
        mark = files.digest(context["panels"], context["texts"])
        try:
            if kept.exists() and files.read_json(kept)["question"] == mark:
                part = Story(**files.read_json(kept)["answer"])
            else:
                part = reader.ask(task, _pictures(project, read, pages, reader.wants_panels), Story, context)
                if reader.name != "handoff":
                    files.write_json(kept, {"question": mark, "answer": part.model_dump(mode="json")})
        except Waiting as reason:
            waiting.append(str(reason))
            if reader.name != "handoff":
                break
            continue
        known = {p.id for p in total.cast}
        total = Story(cast=total.cast + [p for p in part.cast if p.id not in known], glossary=total.glossary + [g for g in part.glossary if g.source not in {k.source for k in total.glossary}],
                      texts=total.texts + part.texts, panels=total.panels + part.panels, so_far=part.so_far)
    if waiting:
        raise Waiting(" ".join(waiting))
    return total, problems


def _in_order(texts: list[dict], told: list[str]) -> list[str]:
    """The reader's order inside each panel. What the reader forgot stays behind the text that it follows on the page."""
    result = []
    for panel in dict.fromkeys(text["panel"] for text in texts):
        here = [text["id"] for text in texts if text["panel"] == panel]
        line = [id for id in told if id in here]
        for number, id in enumerate(here):
            if id not in line:
                before = here[number - 1] if number else None
                line.insert(line.index(before) + 1 if before in line else 0, id)
        result += line
    return result


def _voices(people: list[Person], count: Counter, settings: dict) -> dict[str, tuple[str, float, float]]:
    """One voice for each person, the ones with the most lines first. Nobody shares a voice while others are free."""
    chosen = {NARRATOR: (settings["narrator"], 0.97, 1.0)}
    for id, voice in settings["voices"].items():
        chosen[id] = (voice, 1.0, 1.0)
    for person in sorted(people, key=lambda p: -count[p.id]):
        if person.id in chosen:
            continue
        gender = person.gender if person.gender != "other" else "male"
        fits = VOICES[gender, person.age] + [v for (g, _), voices in VOICES.items() if g == gender for v in voices] + [v for voices in VOICES.values() for v in voices]
        taken = {voice for voice, _, _ in chosen.values()}
        free = [voice for voice in fits if voice[0] not in taken]
        name, speed, pitch = free[0] if free else fits[len(chosen) % len(fits)]
        chosen[person.id] = (name, speed, pitch if free else pitch * 1.07)
    return chosen


def run(project) -> None:
    read, problems, reader_name = stages.effective(project, "read"), [], project.settings["reader"]
    if lost := [text["id"] for text in read["texts"] if text["panel"] not in {panel["id"] for panel in read["panels"]}]:
        raise AppError("panel_missing", f"{', '.join(lost)} belong to a panel that was taken out.", f"Give them another panel in {project.folder / 'edits' / 'read.json'}: {{\"texts\": {{\"{lost[0]}\": {{\"panel\": \"n_...\"}}}}}}.")
    reader, story = base.choose(project), Story()
    if reader:
        try:
            story, problems = _ask(project, read, reader)
        except AppError as error:
            if error.code != "offline":
                raise
            problems, reader_name = [f"The reader could not be reached, so the pages were read by rules only. {error.message}"], "none"
    texts, panels = {t["id"]: t for t in read["texts"]}, {p["id"]: p for p in read["panels"]}
    problems += [f"The reader named {note.id} , which is not on the pages." for note in [*story.texts, *story.panels] if note.id not in {**texts, **panels}]
    people = {person.id: person for person in story.cast}
    names = {name.lower(): person.id for person in story.cast for name in (person.id, person.name)}

    told = {note.id: note for note in story.texts if note.id in texts}
    notes = []
    for id in _in_order(read["texts"], [note.id for note in story.texts]):
        text = texts[id]
        note = told.get(id) or TextNote(id=id, kind=text["kind"], speaker=text["speaker"])
        who = names.get(note.speaker.lower(), "")
        if note.kind == "narration":
            who = who or NARRATOR
        elif note.kind in VOICED and not who:
            if note.speaker and note.speaker != SOMEONE:
                problems.append(f"{id} is spoken by '{note.speaker}', who is not in the cast.")
            who = SOMEONE
        notes.append(note.model_copy(update={"speaker": who if note.kind in VOICED else ""}))
        if reader and id not in told and not id.startswith(OWN):
            problems.append(f"The reader said nothing about {id} '{text['source_text']}'.")
    count = Counter(note.speaker for note in notes)
    for id, person in ((NARRATOR, Person(id=NARRATOR, name="Narrator", age="adult", gender="male")), (SOMEONE, Person(id=SOMEONE, name="Someone", age="young", gender="female"))):
        if count[id] and id not in people:
            people[id] = person
    voices = _voices(list(people.values()), count, project.settings)

    about = {note.id: note for note in story.panels if note.id in panels}
    crops = {id: [] for id in people}
    for note in about.values():
        x0, y0, x1, y1 = panels[note.id]["bbox"]
        for figure in note.figures:
            if figure.who in crops:
                a, b, c, d = figure.box
                crops[figure.who].append({"panel": note.id, "box": [round(x0 + a * (x1 - x0) / 1000), round(y0 + b * (y1 - y0) / 1000), round(x0 + c * (x1 - x0) / 1000), round(y0 + d * (y1 - y0) / 1000)]})
    cards = [Card(**person.model_dump(), voice=voices[id][0], speed=voices[id][1], pitch=voices[id][2], crops=crops[id]) for id, person in people.items()]
    files.write_json(project.folder / "cast.json", {"people": [card.model_dump(mode="json") for card in cards]})
    files.write_json(project.folder / "glossary.json", {"terms": [{"id": term.source, **Term(**term.model_dump()).model_dump()} for term in story.glossary]})
    files.write_json(project.folder / "reading.json", {
        "reader": reader_name, "so_far": story.so_far, "problems": problems, "texts": [note.model_dump(mode="json") for note in notes],
        "panels": [(about.get(id) or PanelNote(id=id)).model_dump(mode="json") for id in panels]})


STAGE = Stage("cast", 1, inputs=("read.json", "pages", "ask"), outputs=("cast.json", "glossary.json", "reading.json"), run=run, check=lambda project: [],
              settings=("reader", "share_pages", "narrator", "voices"))
