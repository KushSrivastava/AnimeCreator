"""Files are written whole or not at all, and equal content gives an equal digest."""
import subprocess
import sys
import time

import pytest

from animecreator import files
from animecreator.errors import AppError

ODD = "my [манга] 日本 test"


def test_json_round_trip_in_an_odd_folder(tmp_path):
    path = tmp_path / ODD / "deep" / "a.json"
    files.write_json(path, {"name": "ナルト", "n": 1})
    assert files.read_json(path) == {"name": "ナルト", "n": 1}
    assert "ナルト" in path.read_text(encoding="utf-8")
    assert [p.name for p in path.parent.iterdir()] == ["a.json"]


def test_broken_json_names_the_file(tmp_path):
    path = tmp_path / "a.json"
    path.write_text('{"a": ', encoding="utf-8")
    with pytest.raises(AppError) as error:
        files.read_json(path)
    assert error.value.code == "file_broken" and "a.json" in error.value.message


def test_kill_during_a_write_leaves_a_whole_file(tmp_path):
    path = tmp_path / ODD / "big.json"
    files.write_json(path, {"round": -1})
    code = ("import sys\nfrom pathlib import Path\nfrom animecreator import files\n"
            "i = 0\nwhile True:\n    files.write_json(Path(sys.argv[1]), {'round': i, 'pad': 'x' * 2_000_000})\n    i += 1\n")
    for wait in (0.05, 0.11, 0.17):
        start = files.read_json(path)["round"]
        process = subprocess.Popen([sys.executable, "-c", code, str(path)])
        deadline = time.monotonic() + 20
        while files.read_json(path)["round"] == start and time.monotonic() < deadline:
            time.sleep(0.01)
        time.sleep(wait)
        process.kill()
        process.wait()
        assert files.read_json(path)["round"] >= 0


def test_digest_follows_content_not_names_or_times(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.write_bytes(b"same")
    b.write_bytes(b"same")
    assert files.digest(a) == files.digest(b) != files.digest("same")
    assert files.digest({"x": 1, "y": 2}) == files.digest({"y": 2, "x": 1}) != files.digest({"x": 1})
    assert files.digest("ab", "c") != files.digest("a", "bc")


def test_digest_of_a_folder_sees_every_file(tmp_path):
    folder = tmp_path / ODD
    (folder / "sub").mkdir(parents=True)
    (folder / "sub" / "1.png").write_bytes(b"1")
    before = files.digest(folder)
    (folder / "sub" / "2.png").write_bytes(b"2")
    assert files.digest(folder) != before
    assert files.digest(tmp_path / "missing") == files.digest(tmp_path / "also missing")


def test_a_file_saved_by_powershell_can_be_read(tmp_path):
    (tmp_path / "a.json").write_text('{"a": 1}', encoding="utf-8-sig")
    assert files.read_json(tmp_path / "a.json") == {"a": 1}
