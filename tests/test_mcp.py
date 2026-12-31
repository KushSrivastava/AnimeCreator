"""The app as a tool for an assistant: short answers with a next step, long work in the background, and nothing that the command line cannot do."""
import json
import os
import re
import subprocess
import sys
import time

import pytest

from animecreator import ROOT, cli, files, mcp_server


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("AC_PROJECTS", str(tmp_path / "projects"))
    monkeypatch.setattr(mcp_server, "JOBS", tmp_path / "jobs")
    return tmp_path


def serve(text: str) -> list[dict]:
    """A real server process, as an assistant starts it."""
    done = subprocess.run([sys.executable, "-c", "import sys; from animecreator import cli; sys.exit(cli.main(['mcp']))"], input=text, capture_output=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    return [json.loads(line) for line in done.stdout.splitlines()]


def test_it_speaks_the_protocol(home):
    messages = [{"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}}, {"method": "notifications/initialized"},
                {"id": 2, "method": "tools/list"}, {"id": 3, "method": "tools/call", "params": {"name": "list_films", "arguments": {}}}, {"id": 4, "method": "resources/list"}]
    first, tools, listed, unknown = serve("".join(json.dumps({"jsonrpc": "2.0", **message}) + "\n" for message in messages))
    assert first["result"]["serverInfo"]["name"] == "animecreator" and first["result"]["protocolVersion"] == "2025-06-18"
    assert {tool["name"] for tool in tools["result"]["tools"]} == set(mcp_server.TOOLS) and all(tool["inputSchema"]["type"] == "object" for tool in tools["result"]["tools"])
    assert "no film" in listed["result"]["content"][0]["text"].lower() and unknown["error"]["code"] == -32601


def test_a_broken_message_does_not_stop_the_server():
    said = serve('this is no JSON\n{"jsonrpc":"2.0","id":7,"method":"ping"}\n')
    assert said[0]["error"]["code"] == -32700 and said[1] == {"jsonrpc": "2.0", "id": 7, "result": {}}


@pytest.mark.parametrize("tool, given, command", [
    ("make_film", {"pages": "C:/comic", "rights": "own", "title": "A", "draft": True, "vertical": True}, ["make", "C:/comic", "--rights", "own", "--title", "A", "--draft", "--vertical"]),
    ("make_film", {"pages": "C:/comic", "rights": "own"}, ["make", "C:/comic", "--rights", "own"]),
    ("continue_film", {"project": "a", "plan_approved_by_user": True}, ["run", "a", "--yes"]),
    ("continue_film", {"project": "a", "stage": "voice", "draft": True}, ["run", "a", "voice", "--draft"]),
    ("look_at_film", {"project": "a"}, ["status", "a"]), ("list_films", {}, ["status"]), ("check_setup", {}, ["doctor"])])
def test_every_tool_is_a_command_of_the_command_line(tool, given, command):
    assert mcp_server.TOOLS[tool].command(given) == command and command[0] in cli.COMMANDS


def test_no_tool_can_do_more():
    assert all(tool.command is not None or name == "wait_for_film" for name, tool in mcp_server.TOOLS.items())
    for given in ({"project": "--yes"}, {"project": "a", "stage": "--yes"}):
        assert "cannot be used" in mcp_server.call("continue_film", given)
    assert "cannot be used" in mcp_server.call("make_film", {"pages": "x"}), "rights are asked for"
    assert "cannot be used" in mcp_server.call("make_film", {"pages": "x", "rights": "own", "yes": True}), "nothing hidden gets through"


def test_the_stages_are_those_of_the_film():
    from animecreator import film
    assert mcp_server.STAGES == tuple(stage.name for stage in film.ORDER)


def test_long_work_returns_at_once_and_can_be_waited_for(home):
    (home / "bad.pdf").write_bytes(b"%PDF-1.4 this is no book")
    start = time.monotonic()
    said = mcp_server.call("make_film", {"pages": str(home / "bad.pdf"), "rights": "own"})
    assert time.monotonic() - start < 5 and "wait_for_film" in said
    job = next(word.strip(".,") for word in said.split() if word.startswith("job-"))
    said = mcp_server.call("wait_for_film", {"job": job, "seconds": 50})
    assert "failed" in said and "bad.pdf" in said and "Next:" in said


def test_waiting_ends_after_its_time_and_says_what_happens(home):
    files.write_json(home / "jobs/job-1.json", {"command": ["run", "a"], "process": os.getpid(), "born": mcp_server._born(os.getpid()), "code": None})
    files.write_text(home / "jobs/job-1.log", "\n".join(f"  shot {n} is ready" for n in range(300)))
    start = time.monotonic()
    said = mcp_server.call("wait_for_film", {"job": "job-1", "seconds": 1})
    assert 0.9 < time.monotonic() - start < 4 and "still working" in said and "shot 299" in said and len(said) < 1500


@pytest.mark.parametrize("code, words", [(0, "look_at_film"), (3, "ac review"), (1, "failed"), (None, "stopped")])
def test_every_end_has_a_next_step(home, code, words):
    files.write_json(home / "jobs/job-1.json", {"command": ["run", "a"], "process": 0, "born": 0, "code": code})
    files.write_text(home / "jobs/job-1.log", "The end.")
    said = mcp_server.call("wait_for_film", {"job": "job-1", "seconds": 5})
    assert words in said and "Next:" in said


@pytest.mark.parametrize("job", ["job-x", "", "job-1/x", "C:/Windows/win"])
def test_an_unknown_job(job):
    said = mcp_server.call("wait_for_film", {"job": job})
    assert "no job" in said or "missing" in said


def test_an_unknown_tool():
    assert "no tool" in mcp_server.call("dance", {})


def test_the_skill_names_only_what_exists():
    text = (ROOT / ".claude/skills/animecreator/SKILL.md").read_text(encoding="utf-8")
    assert text.startswith("---\nname: animecreator\ndescription: ")
    assert set(re.findall(r"`ac (\w+)", text)) <= set(cli.COMMANDS)
    assert set(re.findall(r"`(\w+_film|\w+_films|check_setup)`", text)) <= set(mcp_server.TOOLS)
