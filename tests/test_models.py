"""Model files: found, fetched, continued and checked."""
import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from animecreator import models
from animecreator.errors import AppError

DATA = bytes(range(256)) * 4000


@pytest.fixture
def server():
    """A small file server that understands "continue at byte n" and remembers what it was asked."""
    asked = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            wish = self.headers.get("Range")
            asked.append(wish)
            start = int(wish.split("=")[1].rstrip("-")) if wish else 0
            self.send_response(206 if wish else 200)
            self.send_header("Content-Length", str(len(DATA) - start))
            self.end_headers()
            self.wfile.write(DATA[start:])

        def log_message(self, *args):
            pass
    web = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{web.server_port}/model.onnx", asked
    web.shutdown()


@pytest.fixture
def listed(tmp_path, monkeypatch):
    """Use a model list with one entry. Returns the folder for the files."""
    def use(**entry):
        entry = {"name": "tiny", "file": "tiny.onnx", "bytes": len(DATA), "sha256": hashlib.sha256(DATA).hexdigest(),
                 "code_licence": "MIT", "weights_licence": "Apache-2.0", "card_url": "https://example.test", **entry}
        (tmp_path / "manifest.json").write_text(json.dumps({"models": [entry]}), encoding="utf-8")
        monkeypatch.setattr(models, "MANIFEST", tmp_path / "manifest.json")
        monkeypatch.setattr(models, "FILES", tmp_path / "files")
        return tmp_path / "files"
    return use


def test_a_missing_model_is_fetched_once(server, listed):
    url, asked = server
    listed(url=url)
    assert models.path("tiny").read_bytes() == DATA
    models.path("tiny")
    assert asked == [None]


def test_a_stopped_download_continues(server, listed):
    url, asked = server
    folder = listed(url=url)
    folder.mkdir()
    (folder / "tiny.onnx.part").write_bytes(DATA[:300_000])
    assert models.path("tiny").read_bytes() == DATA
    assert asked == ["bytes=300000-"]


def test_a_wrong_checksum_removes_the_file(server, listed):
    folder = listed(url=server[0], sha256="0" * 64)
    with pytest.raises(AppError) as error:
        models.path("tiny")
    assert error.value.code == "model_damaged" and "tiny.onnx" in error.value.message
    assert not list(folder.glob("*"))


def test_no_internet_names_the_missing_file(listed):
    listed(url="http://127.0.0.1:9/model.onnx")
    with pytest.raises(AppError) as error:
        models.path("tiny")
    assert error.value.code == "offline" and "tiny.onnx" in error.value.message and error.value.retry


def test_a_model_that_others_already_have_is_copied(server, listed, tmp_path):
    (tmp_path / "there.onnx").write_bytes(DATA)
    listed(url=server[0], copy_from=str(tmp_path / "there.onnx"))
    assert models.path("tiny").read_bytes() == DATA and server[1] == []


@pytest.mark.parametrize("field", ["code_licence", "weights_licence"])
def test_a_licence_that_forbids_monetised_films_is_refused(server, listed, field):
    listed(url=server[0], **{field: "CC-BY-NC-4.0"})
    with pytest.raises(AppError) as error:
        models.path("tiny")
    assert error.value.code == "licence" and server[1] == []


def test_the_real_list_has_the_voice_and_depth_models():
    names = {entry["name"]: entry for entry in models.entries()}
    assert {"detector", "text_lines", "inpaint", "cutout", "listen", "voice", "voice_styles", "depth"} <= names.keys()
    assert all(len(entry["sha256"]) == 64 for entry in names.values() if entry["bytes"] > 1_000_000 and "tokens" not in entry["name"])
