"""The question goes into a file, and Claude Code or a person puts the answer beside it. Nothing leaves the laptop through the app."""
import shutil
from pathlib import Path

from pydantic import ValidationError

from animecreator import files
from animecreator.errors import AppError
from animecreator.readers import base, prompts
from animecreator.stages import Waiting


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
        old = files.read_json(question).get("question") if question.exists() else None
        if answer.exists() and old and old != mark:     # the pages have changed since it was answered
            files.replace(answer, answer.with_name(f"{task}.answer.old.json"))
        if old != mark:
            files.write_json(question, {"question": mark, "task": task, "instructions": prompts.INSTRUCTIONS, "images": names, "context": context,
                                        "answer_schema": schema.model_json_schema()})
        if not answer.exists():
            raise Waiting(f"Look at the pictures in {self.folder} and answer {question.name} in {answer.name}. Then run the command again.")
        try:
            return schema.model_validate(files.read_json(answer))
        except ValidationError as error:
            raise AppError("bad_answer", f"{answer.name} does not fit: {base.wrong(error)}.", f"Correct {answer} and run the command again.") from error
