"""Runs the stages, skips what is unchanged and lays a person's corrections over the machine's results.

A project is any object with `folder: Path` and `settings: dict`. Machine results are `<stage>.json`.
Corrections are `edits/<stage>.json`: {"texts": {"t_12ab": {"text_en": "Run!"}, "t_34cd": null}}. null takes something out,
and {"new": true, ...} adds something that the machine did not find. A stage never writes there.
"""
import shutil
import time
import traceback
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

import yaml

from animecreator import files
from animecreator.errors import AppError


@dataclass(frozen=True)
class Stage:
    name: str
    version: int                                # raise it when the code gives other results
    inputs: tuple[str, ...]                     # files or folders inside the project
    outputs: tuple[str, ...]
    run: Callable
    check: Callable                             # list of problems, or None when it could not look
    settings: tuple[str, ...] = ()              # the project settings this stage depends on
    code: tuple[Path, ...] = ()                 # programs of its own whose change gives other results


@dataclass(frozen=True)
class StageResult:
    status: str                                 # done, skipped, stale, waiting, failed, unchecked, new, or stopped: it began and did not end
    seconds: float = 0.0
    error: dict | None = None
    note: str = ""                              # something a person should know


class Waiting(Exception):
    """The stage needs a person, or an answer from outside. This is not a failure."""


STAGES: dict[str, Stage] = {}
FINISHED = ("done", "unchecked")


def _fingerprint(project, stage: Stage) -> str:
    inputs = [part for name in stage.inputs for part in (name, project.folder / name, project.folder / "edits" / name.replace(".yaml", ".json"))]
    settings = {key: project.settings.get(key) for key in stage.settings if key != "aspect" or project.settings.get(key) == "9:16"}       # films from before this setting are wide
    return files.digest(stage.name, stage.version, settings, *inputs, *stage.code)


def _outputs(project, stage: Stage) -> list:
    film = f"{project.folder.name}{'-draft' if project.settings.get('draft') else ''}"       # a draft never takes the place of the finished film
    return [project.folder / name.replace("<film>", film) for name in stage.outputs]


def _results(project, stage: Stage) -> str:
    return files.digest(*_outputs(project, stage))


def _readable(project, stage: Stage) -> list:
    """The results that a person may open and change by mistake."""
    return [path for path in _outputs(project, stage) if path.suffix in (".json", ".yaml") and path.parent == project.folder]


def _saved(project, name: str) -> dict:
    path = project.folder / "state" / f"{name}.json"
    return files.read_json(path) if path.exists() else {}


def _save(project, name: str, result: StageResult, **more) -> None:
    files.write_json(project.folder / "state" / f"{name}.json", {**asdict(result), **more})


def _is_current(project, stage: Stage, saved: dict) -> bool:
    return (saved.get("status") in FINISHED and saved.get("inputs") == _fingerprint(project, stage)
            and saved.get("outputs") == _results(project, stage) and all(path.exists() for path in _outputs(project, stage)))


def _keep(project, stage: Stage, saved: dict) -> str:
    """A result that a person changed by hand is about to be made again. It is kept, and the person hears where such changes belong."""
    # Only these files count: after a draft the film itself gets another name, and nobody changed anything.
    if not saved.get("outputs") or (saved["readable"] == files.digest(*_readable(project, stage)) if "readable" in saved else saved["outputs"] == _results(project, stage)):
        return ""
    kept = []
    for path in _readable(project, stage):
        if path.is_file():
            copy = next(p for p in (path.with_name(f"{path.stem}.changed{'' if n == 1 else f'-{n}'}{path.suffix}") for n in range(1, 10000)) if not p.exists())
            shutil.copyfile(path, copy)
            kept.append(copy.name)
    return f"The result of '{stage.name}' was changed by hand and is made again. Your version is kept as {', '.join(kept)}. Changes in {project.folder / 'edits'} are never overwritten." if kept else ""


def run(project, name: str, force: bool = False) -> StageResult:
    stage, before = STAGES[name], _saved(project, name)
    if not force and _is_current(project, stage, before):
        return StageResult("skipped")
    note = _keep(project, stage, before)
    inputs, start = _fingerprint(project, stage), time.monotonic()
    status, error = "done", None
    _save(project, name, StageResult("stopped"))                # true until the stage ends, whatever happens to this program
    try:
        stage.run(project)
        problems = stage.check(project)
        if problems:
            raise AppError("check_failed", f"{name}: {'; '.join(problems)}", "Look at the named parts and run the step again.")
        status = "done" if problems is not None else "unchecked"
    except Waiting as reason:
        status, error = "waiting", {"code": "waiting", "message": str(reason), "next_step": "", "retry": False}
    except AppError as problem:
        status, error = "failed", problem.as_dict()
    except Exception as problem:  # noqa: BLE001 - a stage must never take the app down
        log = project.folder / "state" / f"{name}.log"
        files.write_text(log, traceback.format_exc())
        status, error = "failed", AppError("unexpected", f"{name} stopped: {type(problem).__name__}: {problem}.",
                                           f"The details are in {log}.").as_dict()
    result = StageResult(status, round(time.monotonic() - start, 2), error, note)
    _save(project, name, result, inputs=inputs, outputs=_results(project, stage), readable=files.digest(*_readable(project, stage)))
    return result


def status(project) -> dict[str, StageResult]:
    """What is finished, and what no longer fits its inputs. A stage after a stale one is stale too."""
    found, old_files = {}, set()
    for name, stage in STAGES.items():
        saved = _saved(project, name)
        result = StageResult(saved.get("status", "new"), saved.get("seconds", 0.0), saved.get("error"))
        if result.status in FINISHED and (old_files & set(stage.inputs) or not _is_current(project, stage, saved)):
            result = StageResult("stale", result.seconds)
        if result.status not in FINISHED:
            old_files |= set(stage.outputs)
        found[name] = result
    return found


def _edits(project, name: str) -> dict:
    path = project.folder / "edits" / f"{name}.json"
    return files.read_json(path) if path.exists() else {}


def _result(project, name: str) -> dict:
    """What a stage wrote: `<name>.json`, or `<name>.yaml` for the shot plan, which people read."""
    plan = project.folder / f"{name}.yaml"
    return yaml.load(plan.read_text(encoding="utf-8"), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)) if plan.exists() else files.read_json(project.folder / f"{name}.json")


def effective(project, name: str) -> dict:
    """The machine's result with the person's corrections on top."""
    data = _result(project, name)
    for table, changes in _edits(project, name).items():
        items = data.get(table, [])
        known = {item["id"] for item in items}
        added = [{"id": key, **{field: value for field, value in change.items() if field != "new"}} for key, change in changes.items() if change and change.get("new") and key not in known]
        items = [{**item, **changes.get(item["id"], {})} for item in items if changes.get(item["id"], {}) is not None] + added
        if any(change and "order" in change for change in changes.values()):                    # a corrected order moves things
            items.sort(key=lambda item: item.get("order", float("inf")))
        data[table] = items
    return data


def orphans(project, name: str) -> list[str]:
    """Corrections whose target no longer exists. They are kept and shown, never dropped."""
    data = _result(project, name)
    return [f"{table}/{key}" for table, changes in _edits(project, name).items()
            for key, change in changes.items() if key not in {item["id"] for item in data.get(table, [])} and not (change and change.get("new"))]
