"""Runs the stages, skips what is unchanged and lays a person's corrections over the machine's results.

A project is any object with `folder: Path` and `settings: dict`. Machine results are `<stage>.json`.
Corrections are `edits/<stage>.json`: {"texts": {"t_12ab": {"text_en": "Run!"}}}. A stage never writes there.
"""
import time
import traceback
from dataclasses import asdict, dataclass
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


@dataclass(frozen=True)
class StageResult:
    status: str                                 # done, skipped, stale, waiting, failed, unchecked, new, or stopped: it began and did not end
    seconds: float = 0.0
    error: dict | None = None


class Waiting(Exception):
    """The stage needs a person, or an answer from outside. This is not a failure."""


STAGES: dict[str, Stage] = {}
FINISHED = ("done", "unchecked")


def _fingerprint(project, stage: Stage) -> str:
    inputs = [part for name in stage.inputs for part in (name, project.folder / name, project.folder / "edits" / name.replace(".yaml", ".json"))]
    return files.digest(stage.name, stage.version, {key: project.settings.get(key) for key in stage.settings}, *inputs)


def _outputs(project, stage: Stage) -> list:
    film = f"{project.folder.name}{'-draft' if project.settings.get('draft') else ''}"       # a draft never takes the place of the finished film
    return [project.folder / name.replace("<film>", film) for name in stage.outputs]


def _results(project, stage: Stage) -> str:
    return files.digest(*_outputs(project, stage))


def _saved(project, name: str) -> dict:
    path = project.folder / "state" / f"{name}.json"
    return files.read_json(path) if path.exists() else {}


def _save(project, name: str, result: StageResult, **more) -> None:
    files.write_json(project.folder / "state" / f"{name}.json", {**asdict(result), **more})


def _is_current(project, stage: Stage, saved: dict) -> bool:
    return (saved.get("status") in FINISHED and saved.get("inputs") == _fingerprint(project, stage)
            and saved.get("outputs") == _results(project, stage) and all(path.exists() for path in _outputs(project, stage)))


def run(project, name: str, force: bool = False) -> StageResult:
    stage = STAGES[name]
    if not force and _is_current(project, stage, _saved(project, name)):
        return StageResult("skipped")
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
    result = StageResult(status, round(time.monotonic() - start, 2), error)
    _save(project, name, result, inputs=inputs, outputs=_results(project, stage))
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
        data[table] = [{**item, **changes.get(item["id"], {})} for item in data.get(table, [])]
    return data


def orphans(project, name: str) -> list[str]:
    """Corrections whose target no longer exists. They are kept and shown, never dropped."""
    data = _result(project, name)
    return [f"{table}/{key}" for table, changes in _edits(project, name).items()
            for key in changes if key not in {item["id"] for item in data.get(table, [])}]
