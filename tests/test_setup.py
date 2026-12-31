"""The project skeleton: the command starts, and the safety rules are in place."""
import json
import subprocess
import time
from pathlib import Path

from animecreator import cli

ROOT = Path(__file__).resolve().parent.parent


def test_version_command(capsys):
    assert cli.main(["--version"]) == 0
    assert capsys.readouterr().out.strip().startswith("AnimeCreator 0.")


def test_unknown_command_says_what_exists(capsys):
    assert cli.main(["fly"]) == 2
    assert "test" in capsys.readouterr().err


def test_settings_deny_rules():
    deny = json.loads((ROOT / ".claude/settings.json").read_text(encoding="utf-8"))["permissions"]["deny"]
    assert {"Read(//**/.env)", "Edit(//**/.env)", "Edit(//c/Users/ASUS/VVVV/**)"} <= set(deny)


def test_gitignore_keeps_secrets_and_big_files_out():
    lines = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert {".env", "projects/", "models/*.onnx", "models/files/", "tools/", ".venv/"} <= set(lines)


def test_model_list_has_only_free_licences():
    allowed = {"Apache-2.0", "MIT", "BSD-3-Clause", "CC0-1.0", "CC-BY-4.0"}
    models = json.loads((ROOT / "models/manifest.json").read_text(encoding="utf-8"))["models"]
    assert models and all(m["code_licence"] in allowed and m["weights_licence"] in allowed for m in models)


def test_hook_skips_when_active():
    """A Stop hook that runs again after it has blocked once would never let Claude finish."""
    hook = ROOT / ".claude/hooks/fast-tests.ps1"
    start = time.monotonic()
    done = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(hook)],
                          input='{"stop_hook_active": true}', text=True, capture_output=True, timeout=30)
    assert done.returncode == 0, done.stderr
    assert time.monotonic() - start < 10
