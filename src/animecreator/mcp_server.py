"""The app as an MCP server, for assistants. `ac mcp` starts it; it reads and writes one JSON message a line.

Every tool is one `ac` command. Long commands run in a program of their own, which goes on when the assistant is closed, and `wait_for_film` looks after them.
"""
import io
import json
import re
import subprocess
import sys
import time
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import psutil

from animecreator import ROOT, __version__, files
from animecreator.schema import RIGHTS

JOBS, LONGEST = ROOT / "tools/jobs", 50.0               # seconds that one question may wait; many assistants give up after a minute
MOST, LINES = 1200, 12                                  # letters and lines of an answer
VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
STAGES = ("ingest", "read", "cast", "script", "voice", "art", "shots", "animate", "sound", "edit", "check")


@dataclass(frozen=True)
class Tool:
    about: str
    fields: dict = field(default_factory=dict)
    needed: tuple = ()
    command: Callable | None = None                     # what is given -> the words after `ac`
    long: bool = False
    after: str = ""                                     # the next step


def _flags(given: dict, *names: str) -> list[str]:
    return [f"--{name}" for name in names if given.get(name)]


def _made(given: dict) -> list[str]:
    named = [word for key in ("title", "credit", "direction", "lang") if given.get(key) for word in (f"--{key}", given[key])]
    return ["make", given["pages"], "--rights", given["rights"], *named, *_flags(given, "draft", "vertical")]


def _went_on(given: dict) -> list[str]:
    return ["run", given["project"], *([given["stage"]] if given.get("stage") else []), *_flags(given, "draft"), *(["--yes"] if given.get("plan_approved_by_user") else [])]


TEXT, YES = {"type": "string"}, {"type": "boolean"}
TOOLS = {
    "make_film": Tool("Begin a film from comic pages that the user has: a PDF, a CBZ, a picture or a folder. It stops at the plan, so that the user can correct and approve it. Ask the user for `rights`; never guess it.",
                      {"pages": {**TEXT, "description": "path on this computer"}, "rights": {**TEXT, "enum": list(RIGHTS)}, "title": TEXT, "credit": TEXT, "direction": {**TEXT, "enum": ["auto", "rtl", "ltr", "strip"]},
                       "lang": {**TEXT, "enum": ["auto", "ja", "ko", "zh", "en"]}, "draft": YES, "vertical": YES}, ("pages", "rights"), _made, True),
    "continue_film": Tool("Go on with a film, or make one stage again. Set plan_approved_by_user only when the user has said that the plan is good.",
                          {"project": TEXT, "stage": {**TEXT, "enum": list(STAGES)}, "draft": YES, "plan_approved_by_user": YES}, ("project",), _went_on, True),
    "wait_for_film": Tool("Look after a job that make_film or continue_film began. Waits up to 50 seconds for its end.", {"job": TEXT, "seconds": {"type": "number", "minimum": 0, "maximum": LONGEST}}, ("job",)),
    "look_at_film": Tool("What is finished in one project, and where its film is.", {"project": TEXT}, ("project",), lambda given: ["status", given["project"]],
                         after="continue_film for a stage that is stale or new, or tell the user where the film is."),
    "list_films": Tool("All projects.", command=lambda given: ["status"], after="look_at_film with one of these names, or make_film."),
    "check_setup": Tool("What is ready on this computer and what is missing.", command=lambda given: ["doctor"], after="tell the user what is missing. setup.ps1 installs it."),
}


# ---- one call

def _wrong(tool: Tool, given: dict) -> str:
    if unknown := set(given) - set(tool.fields):
        return f"there is no field {sorted(unknown)[0]}"
    if missing := [name for name in tool.needed if not given.get(name)]:
        return f"{missing[0]} is missing"
    kinds = {"string": str, "boolean": bool, "number": (int, float)}
    for name, value in given.items():
        about = tool.fields[name]
        if not isinstance(value, kinds[about["type"]]) or value not in about.get("enum", [value]) or isinstance(value, str) and value.startswith("-"):
            return f"{name} is {value!r}" + (f", and it can be {', '.join(about['enum'])}" if "enum" in about else "")
    return ""


def _short(text: str, next_step: str) -> str:
    text = "\n".join(line.rstrip()[:220] for line in text.strip().splitlines()[-LINES:])
    return f"{text[-MOST:]}\nNext: {next_step}".strip()


def call(name: str, given: dict) -> str:
    if name not in TOOLS:
        return f"There is no tool '{name}'.\nNext: use one of {', '.join(TOOLS)}."
    tool = TOOLS[name]
    if why := _wrong(tool, given):
        return f"This cannot be used: {why}.\nNext: correct it and call {name} again."
    if name == "wait_for_film":
        return _wait(given["job"], min(LONGEST, float(given.get("seconds", LONGEST))))
    if tool.long:
        return _begin(tool.command(given))
    from animecreator import cli
    said = io.StringIO()
    with redirect_stdout(said), redirect_stderr(said):
        cli.main(tool.command(given))
    return _short(said.getvalue().strip() or "There is no film yet.", tool.after)


# ---- long work

def _born(process: int) -> float:
    """When a program began. Windows gives old numbers to new programs, so the number alone says little."""
    try:
        return psutil.Process(process).create_time()
    except psutil.Error:
        return 0.0


def _begin(command: list[str]) -> str:
    JOBS.mkdir(parents=True, exist_ok=True)
    job = f"job-{files.digest(command, str(time.time_ns()))[:8]}"
    note, log = JOBS / f"{job}.json", JOBS / f"{job}.log"
    with open(log, "wb") as out:                        # not in the family of this server: closing the assistant must not end a night's work
        process = subprocess.Popen([sys.executable, "-u", "-m", "animecreator.mcp_server", str(note), *command], stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, cwd=ROOT,
                                   creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP)
    files.write_json(note, {"command": command, "process": process.pid, "born": _born(process.pid), "code": None})
    return f"Started 'ac {' '.join(command[:2])}' as {job}. It works in the background and goes on when this chat is closed.\nNext: wait_for_film with job {job}."


def _wait(job: str, seconds: float) -> str:
    note = JOBS / f"{job}.json"
    if not re.fullmatch(r"job-\w+", job) or not note.exists():
        return "There is no job with this name.\nNext: list_films, then look_at_film."
    end, about, done = time.monotonic() + seconds, files.read_json(note), note.with_suffix(".done")
    while True:
        alive = not done.exists() and about["code"] is None and bool(about["process"]) and _born(about["process"]) == about["born"]
        if not alive or time.monotonic() >= end:
            break
        time.sleep(0.5)
    code = files.read_json(done)["code"] if done.exists() else about["code"]
    log = note.with_suffix(".log")
    said = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
    if alive:
        return _short(f"{said}\nIt is still working.", f"wait_for_film with job {job} again. A film takes from many minutes to hours, so tell the user and look now and then.")
    project = "<project>" if about["command"][0] == "make" else about["command"][1]
    how, step = {0: ("It is done.", "look_at_film, then tell the user where the film is."),
                 3: ("It waits for a person.", f"the user can look, correct and approve with: ac review {project}. Then continue_film."),
                 None: ("It was stopped before its end.", "continue_film goes on from there.")}.get(code, ("It failed.", "read the message above, correct the cause, then continue_film."))
    return _short(f"{said}\n{how}", step)


# ---- the protocol

def _answer(message: dict) -> dict | None:
    method, params, id = message.get("method", ""), message.get("params") or {}, message.get("id")
    if id is None:
        return None                                     # a notification
    if method == "initialize":
        wanted = params.get("protocolVersion")
        result = {"protocolVersion": wanted if wanted in VERSIONS else VERSIONS[0], "capabilities": {"tools": {}}, "serverInfo": {"name": "animecreator", "version": __version__}}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": [{"name": name, "description": tool.about, "inputSchema": {"type": "object", "properties": tool.fields, "required": list(tool.needed), "additionalProperties": False}} for name, tool in TOOLS.items()]}
    elif method == "tools/call":
        try:
            said, bad = call(params.get("name", ""), params.get("arguments") or {}), False
        except Exception as error:  # noqa: BLE001 - one bad call must not end the server
            said, bad = f"{type(error).__name__}: {error}\nNext: check_setup.", True
        result = {"content": [{"type": "text", "text": said}], "isError": bad}
    else:
        return {"jsonrpc": "2.0", "id": id, "error": {"code": -32601, "message": f"There is no method {method}."}}
    return {"jsonrpc": "2.0", "id": id, "result": result}


def serve() -> int:
    """Until the assistant closes the line."""
    out = sys.stdout
    sys.stdin.reconfigure(encoding="utf-8")
    out.reconfigure(encoding="utf-8", newline="\n")
    with redirect_stdout(sys.stderr):                   # only messages may go out
        for line in sys.stdin:
            if not line.strip():
                continue
            try:
                message = json.loads(line)
                reply = _answer(message) if isinstance(message, dict) else {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "One message a line."}}
            except ValueError:
                reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "This is not JSON."}}
            if reply:
                out.write(json.dumps(reply, ensure_ascii=False) + "\n")
                out.flush()
    return 0


def _run(note: str, command: list[str]) -> int:
    """The program behind a long job: one `ac` command, and a note of how it ended."""
    from animecreator import cli
    code = 1
    try:
        code = cli.main(command)
    except SystemExit as error:                         # argparse
        code = error.code if isinstance(error.code, int) else 1
    finally:
        files.write_json(Path(note).with_suffix(".done"), {"code": code})
    return code


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(_run(sys.argv[1], sys.argv[2:]))
