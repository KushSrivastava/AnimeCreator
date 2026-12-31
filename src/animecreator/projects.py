"""A project: one folder for one film, and its settings."""
import os
import re
import shutil
import tomllib
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from animecreator import ROOT, files
from animecreator.errors import AppError
from animecreator.schema import RIGHTS, Settings


@dataclass
class Project:
    folder: Path
    settings: dict

    @property
    def id(self) -> str:
        return self.folder.name

    def read(self, name: str) -> dict:
        return files.read_json(self.folder / f"{name}.json")


def home() -> Path:
    return Path(os.environ.get("AC_PROJECTS", ROOT / "projects"))


def _checked(values: dict) -> dict:
    try:
        return Settings(**values).model_dump()
    except ValidationError as error:
        first = error.errors()[0]
        raise AppError("settings_wrong", f"The setting {'.'.join(map(str, first['loc'])) or 'of this project'} is wrong: {first['msg']} "
                       f"({first['input']!r}).", "Correct it in project.json or in the command.") from error


def _folder_for(source: Path, title: str | None, aspect: str = "16:9") -> Path:
    """The folder that already belongs to this source, or a free one with a readable name."""
    for saved in home().glob("*/project.json"):
        known = files.read_json(saved)
        if known.get("source") == str(source) and known.get("aspect", "16:9") == aspect:
            return saved.parent
    name = re.sub(r"[^a-z0-9]+", "-", (title or source.stem).lower()).strip("-")[:40] or "comic"
    name += "-vertical" if aspect == "9:16" else ""
    for folder in (home() / name, home() / f"{name}-{files.digest(str(source))[:6]}"):
        if not folder.exists():
            return folder
    raise AppError("project_taken", f"The folder {folder} belongs to something else.", "Rename or move that folder.")


FORM = ("art", "clips", "clips-draft", "work", "out", "ask-shots", "shots.yaml", "shots.json", "mix.json", "edit.json", "retakes.json", "retakes-draft.json", "approved.json", "art.json", "animate.json", "sound.json", "check.json", "mix.wav", "project.json")


def _tall(source: Path, folder: Path) -> None:
    """A vertical film begins with everything that the wide one of the same pages already knows: what was read, corrected and spoken."""
    wide = _folder_for(source, None)
    if (wide / "project.json").exists():
        shutil.copytree(wide, folder, ignore=lambda _, names: [name for name in names if name in FORM])
        files.write_json(folder / "project.json", files.read_json(wide / "project.json"))


def create(source: Path, rights: str | None, **options) -> Project:
    """Make the project for these pages, or open it again. Options that are given win over what was set before."""
    source = Path(source).resolve()
    if not source.exists():
        raise AppError("source_missing", f"There is nothing at {source}.", "Give a PDF, a CBZ, a picture or a folder of pictures.")
    aspect = options.get("aspect") or "16:9"
    folder = _folder_for(source, options.get("title"), aspect)
    if aspect == "9:16" and not folder.exists():
        if (wide := _folder_for(source, options.get("title"))).exists():
            folder = wide.with_name(f"{wide.name}-vertical")
            _tall(source, folder)
    before = files.read_json(folder / "project.json") if (folder / "project.json").exists() else {}
    rights = rights or before.get("rights")
    if rights not in RIGHTS:
        raise AppError("rights_missing", "It is not said by which right these pages are used." if not rights else f"'{rights}' is not a known right.",
                       f"Add --rights with one of: {', '.join(RIGHTS)}.")
    defaults = tomllib.loads((ROOT / "config/default.toml").read_text(encoding="utf-8"))
    values = {**defaults, "title": source.stem, **before, **{key: value for key, value in options.items() if value is not None},
              "rights": rights, "source": str(source), "source_digest": files.digest(source)}
    settings = _checked(values)
    files.write_json(folder / "project.json", settings)
    return Project(folder, settings)


def load(name: str | Path) -> Project:
    folder = Path(name) if (Path(name) / "project.json").exists() else home() / str(name)
    if not (folder / "project.json").exists():
        known = sorted(path.parent.name for path in home().glob("*/project.json"))
        raise AppError("project_missing", f"There is no project '{name}'.", f"Projects: {', '.join(known) or 'none yet'}.")
    settings = _checked(files.read_json(folder / "project.json"))
    source = Path(settings["source"])
    if source.exists():                                 # a page may have been replaced since
        settings["source_digest"] = files.digest(source)
    return Project(folder.resolve(), settings)
