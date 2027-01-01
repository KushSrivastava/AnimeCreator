"""The question goes into a file, and Claude Code or a person puts the answer beside it. Nothing leaves the laptop through the app.

`ask/<task>.json` is the question, `ask/<task>.answer.json` the answer. When a page or a text changes, the notes that still fit are
taken over and only the rest is asked for. Old pairs stay as `<task>.old-1.json` and `<task>.answer.old-1.json`.
"""
import re
import shutil
from pathlib import Path

from pydantic import ValidationError

from animecreator import files
from animecreator.errors import AppError
from animecreator.readers import base, prompts
from animecreator.schema import Story
from animecreator.stages import Waiting


def _asked(text: dict) -> tuple:
    return tuple(text.get(key) for key in ("kind", "source_text", "source_lang"))


def _joined(old: Story, new: Story, order: list[str]) -> Story:
    """Both answers as one. The newer note about something counts, and `order` says how the texts follow each other."""
    texts = {note.id: note for note in [*old.texts, *new.texts]}
    ids = [id for id in order if id in texts]
    return Story(cast=list({person.id: person for person in [*old.cast, *new.cast]}.values()), glossary=list({term.source: term for term in [*old.glossary, *new.glossary]}.values()),
                 texts=[texts[id] for id in [*ids, *(id for id in texts if id not in ids)]], panels=list({note.id: note for note in [*old.panels, *new.panels]}.values()),
                 so_far=new.so_far or old.so_far)


class Handoff(base.Reader):
    name, pages_at_once, wants_panels = "handoff", 8, True

    def __init__(self, folder: Path):
        self.folder = folder / "ask"

    def ask(self, task, pictures, schema, context):
        question, answer = self.folder / f"{task}.json", self.folder / f"{task}.answer.json"
        names = []
        for path in pictures:
            names.append(path.name)
            if path.parent != self.folder:
                self.folder.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, self.folder / path.name)
        mark = files.digest(context, names, *[self.folder / name for name in names])
        old = files.read_json(question) if question.exists() else {}
        if old.get("question") != mark:
            more = self._known(context) if schema is Story else {}
            if old and answer.exists():                 # the pages have changed since it was answered
                number = next(n for n in range(1, 10000) if not (self.folder / f"{task}.answer.old-{n}.json").exists())
                files.replace(answer, self.folder / f"{task}.answer.old-{number}.json")
                files.write_json(self.folder / f"{task}.old-{number}.json", old)
            old = {"question": mark, "task": task, "instructions": prompts.INSTRUCTIONS, "images": names, "context": context, **more, "answer_schema": schema.model_json_schema()}
            files.write_json(question, old)
        if not answer.exists():
            if "known" in old and not old["open"]:
                return Story(**old["known"])
            only = f" Only these are open, everything else is kept from the answer before: {', '.join(old['open'])}." if "known" in old else ""
            raise Waiting(f"Look at the pictures in {self.folder} and answer {question.name} in {answer.name}. Then run the command again.{only}")
        try:
            given = schema.model_validate(files.read_json(answer))
        except ValidationError as error:
            raise AppError("bad_answer", f"{answer.name} does not fit: {base.wrong(error)}.", f"Correct {answer} and run the command again.") from error
        return _joined(Story(**old["known"]), given, old["order"]) if "known" in old else given

    def _known(self, context: dict) -> dict:
        """What earlier answers, also to other questions, already say about these panels and texts."""
        now, panels, found, order = {text["id"]: _asked(text) for text in context["texts"]}, {panel["id"] for panel in context["panels"]}, Story(), []

        def age(path: Path) -> int:
            number = re.search(r"\.old-(\d+)\.json$", path.name)
            return int(number[1]) if number else 10000
        for path in sorted((p for p in self.folder.glob("*.json") if ".answer." not in p.name), key=age):
            before, reply = files.read_json(path), self.folder / re.sub(r"^(.*?)(\.old-\d+)?\.json$", r"\1.answer\2.json", path.name)
            if "context" not in before or not ("known" in before or reply.exists()):
                continue
            try:
                told = _joined(Story(**before.get("known", {})), Story(**files.read_json(reply)) if reply.exists() else Story(), before.get("order", []))
            except (ValidationError, AppError):
                continue                                # an answer that never fitted
            same = {text["id"] for text in before["context"].get("texts", []) if now.get(text["id"]) == _asked(text)}
            order = [note.id for note in told.texts if note.id in now] + [id for id in order if id not in {note.id for note in told.texts}]
            both = [text["id"] for text in before["context"].get("texts", []) if text["id"] in now]
            if both != [id for id in now if id in both]:    # the pages are read the other way round since then
                order = [id for id in now if id in both]
            fits = told.model_copy(update={"texts": [note for note in told.texts if note.id in same], "panels": [note for note in told.panels if note.id in panels]})
            stale = {text["id"] for text in before["context"].get("texts", [])} - same       # asked for with other words since
            found = _joined(found.model_copy(update={"texts": [note for note in found.texts if note.id not in stale]}), fits, order)
        if not found.texts and not found.panels:
            return {}
        ids = list(now)
        for number, id in enumerate(ids):               # new texts come after the one before them on the page
            if id not in order:
                order.insert(order.index(ids[number - 1]) + 1 if number and ids[number - 1] in order else 0, id)
        have = {note.id for note in [*found.texts, *found.panels]}
        return {"known": found.model_dump(mode="json"), "order": order, "open": [id for id in [*(panel["id"] for panel in context["panels"]), *ids] if id not in have]}
