"""One batch on Kaggle, with a stand-in for its program. Nothing here goes to the internet, and nobody has run the real one yet."""
import ast
import json
import subprocess
import sys
import tomllib
from pathlib import Path

import numpy as np
import pytest

from animecreator import ROOT, images
from animecreator.animate import clips, kaggle
from animecreator.errors import AppError
from animecreator.schema import Planned

FAKE = '''
"""Behaves like the kaggle program, as far as its documentation tells. It notes every call and keeps what is "uploaded"."""
import json, shutil, subprocess, sys, time
from pathlib import Path
here, args = Path(__file__).parent, sys.argv[1:]
plan = json.loads((here / "plan.json").read_text())
with open(here / "calls.txt", "a") as log:
    log.write(" ".join(args) + "\\n")
folder = Path(args[args.index("-p") + 1]) if "-p" in args else None
number = len(list(here.glob("run-*")))
if args[:2] == ["datasets", "create"]:
    shutil.copytree(folder, here / f"data-{number}")
elif args[:2] == ["datasets", "status"]:
    print("ready")
elif args[:2] == ["kernels", "push"]:
    shutil.copytree(folder, here / f"run-{number}")
    print("Kernel version 1 successfully pushed.")
elif args[:2] == ["kernels", "status"]:
    print(f'{args[2]} has status "KernelWorkerStatus.{plan["ends"][number - 1]}"')
elif args[:2] == ["kernels", "output"]:
    batch = json.loads((here / f"data-{number - 1}" / "batch.json").read_text())["clips"]
    for clip in batch[:plan["makes"][number - 1]]:
        shutil.copyfile(here / "loud.mp4", folder / f"{clip['name']}.mp4")
else:
    sys.exit("unknown command")
'''


@pytest.fixture
def account(tmp_path, monkeypatch):
    """`account.plan(ends, makes)`: how each run ends, and how many clips it leaves."""
    home = tmp_path / "kaggle"
    home.mkdir()
    (home / "kaggle.py").write_text(FAKE)
    subprocess.run([str(clips.BIN / "ffmpeg.exe"), "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=640x352:r=24", "-f", "lavfi", "-i", "sine=f=300", "-t", "2", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "ultrafast", "-c:a", "aac", str(home / "loud.mp4")], check=True)
    settings = {"enabled": True, "user": "somebody", "program": [sys.executable, str(home / "kaggle.py")], "model": "Wan-AI/Wan2.2-TI2V-5B-Diffusers", "accelerator": "NvidiaTeslaT4", "steps": 20,
                "hours_a_week": 30.0, "minutes_a_clip": 20.0, "minutes_to_start": 15.0, "longest_wait_hours": 9.0, "look_every": 0.01}
    monkeypatch.setattr(kaggle, "config", lambda: settings)
    monkeypatch.setattr(kaggle, "USED", home / "used.json")

    class Account:
        folder, config = home, settings

        @staticmethod
        def plan(ends=("COMPLETE",) * 5, makes=(9,) * 5):
            (home / "plan.json").write_text(json.dumps({"ends": ends, "makes": makes}))

        @staticmethod
        def calls():
            return (home / "calls.txt").read_text().splitlines() if (home / "calls.txt").exists() else []
    Account.plan()
    return Account


def picture(folder, name="key.png"):
    return images.write(folder / name, np.full((90, 160, 3), 120, np.uint8))


def clip(folder, id="sh_1", **more):
    return kaggle.Clip(**{"id": id, "picture": picture(folder, f"{id}.png"), "prompt": "a girl turns her head to the window", "seconds": 1.5, "seed": 3, **more})


def test_a_batch_goes_up_private_and_its_clips_come_back_without_sound(account, tmp_path):
    run = kaggle.submit([clip(tmp_path, "sh_1"), clip(tmp_path, "sh_2")])
    assert kaggle.wait(run, 5).status == "done"
    made = kaggle.fetch(run, tmp_path / "out")
    assert [path.name for path in made] == ["clip-01.mp4", "clip-02.mp4"]
    for path in made:
        said = subprocess.run([str(clips.BIN / "ffprobe.exe"), "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout.split()
        assert said == ["video"], "the sound of a video model never reaches the film"
    about = json.loads((account.folder / "run-0/kernel-metadata.json").read_text())
    assert about["is_private"] is True and about["enable_gpu"] is True and about["dataset_sources"] == [run.replace("-run", "-data")]
    assert not any("--public" in call or " -u" in call for call in account.calls())


def test_what_goes_up_says_nothing_about_the_film(account, tmp_path):
    kaggle.submit([clip(tmp_path, "sh_the-dragon_1")])
    sent = {path.relative_to(account.folder).as_posix(): path for folder in ("data-0", "run-0") for path in (account.folder / folder).rglob("*") if path.is_file()}
    assert set(sent) == {"data-0/batch.json", "data-0/clip-01.png", "data-0/dataset-metadata.json", "run-0/kernel.py", "run-0/kernel-metadata.json"}
    assert not any("dragon" in path.read_text(encoding="utf-8") or str(tmp_path) in path.read_text(encoding="utf-8") for path in sent.values() if path.suffix != ".png")


@pytest.mark.parametrize("wrong", [{"is_private": False}, {"is_private": "false"}, {}])
def test_a_notebook_that_is_not_private_is_refused_before_anything_is_sent(account, tmp_path, monkeypatch, wrong):
    whole = kaggle._about_run
    monkeypatch.setattr(kaggle, "_about_run", lambda *a: {key: value for key, value in whole(*a).items() if key != "is_private"} | wrong)
    with pytest.raises(AppError) as error:
        kaggle.submit([clip(tmp_path)])
    assert error.value.code == "not_private" and account.calls() == []


def test_a_public_dataset_is_refused(account):
    with pytest.raises(AppError) as error:
        kaggle._kaggle("datasets", "create", "-p", "x", "--public")
    assert error.value.code == "not_private" and account.calls() == []


def test_it_is_off_until_a_person_turns_it_on(account, tmp_path):
    shipped = tomllib.loads((ROOT / "config/kaggle.toml").read_text(encoding="utf-8"))
    assert shipped["enabled"] is False and shipped["user"] == ""
    account.config["enabled"] = False
    with pytest.raises(AppError) as error:
        kaggle.submit([clip(tmp_path)])
    assert error.value.code == "kaggle_is_off" and account.calls() == []


CAST = [{"id": "ida", "name": "Ida Vell", "look": "a courier with short copper hair and a grey coat"}, {"id": "narrator", "name": "Narrator", "look": ""}]


def shot(action):
    return Planned(id="sh_1", number=1, panels=["n_1"], beats=["b"], function="f", start="s", action=action, end="e", size="wide", seconds=2.0, camera=[{"x": 80, "y": 45, "w": 160}], art_size=(160, 90))


def test_a_prompt_describes_people_and_names_nobody():
    said = kaggle.prompt(shot("Ida turns to the window; Ida Vell waits"), CAST, "Ember Post", ["Hearthback"])
    assert "Ida" not in said and "Vell" not in said and said.count("copper hair") == 1 and "the same person" in said


@pytest.mark.parametrize("action", ["the wings of the Hearthback open", "she flies as in Ember Post", "she runs, in the style of Studio Ghibli", "a sky like Makoto Shinkai draws it"])
def test_a_prompt_with_a_name_is_refused(action):
    with pytest.raises(AppError) as error:
        kaggle.prompt(shot(action), CAST, "Ember Post", ["Hearthback"])
    assert error.value.code == "name_in_prompt"


def test_a_failed_run_and_a_missing_key_are_told(account, tmp_path):
    account.plan(ends=["ERROR"])
    assert kaggle.wait(kaggle.submit([clip(tmp_path)]), 5).status == "failed"
    account.config["program"] = [sys.executable, "-c", "import sys; sys.exit('Could not find kaggle.json.')"]
    with pytest.raises(AppError) as error:
        kaggle.submit([clip(tmp_path)])
    assert "Could not find kaggle.json" in error.value.message and "docs/M3-REPORT.md" in error.value.next_step


def test_the_notebook_is_a_program_and_counts_frames_as_the_model_wants():
    code = Path(ROOT / "kaggle/kernel.py").read_text(encoding="utf-8")
    ast.parse(code)
    space = {"__name__": "test"}
    exec(compile(code, "kernel.py", "exec"), space)  # noqa: S102 - our own file; it only does something when it runs as the main program
    assert [space["frames"](s) for s in (1.0, 2.0, 5.0, 9.0)] == [25, 49, 121, 121]
