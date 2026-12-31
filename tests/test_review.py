"""The review page: a person looks at what was read, corrects it, and approves the plan. Only this laptop can open it."""
import http.client
import json
import threading
from types import SimpleNamespace

import numpy as np
import pytest

from animecreator import files, images, stages
from animecreator.errors import AppError
from animecreator.review import server


def text(id, order, words, lang="en", **more):
    return {"id": id, "page": "p_1", "panel": "n_0", "bbox": [10, 10 + 40 * order, 90, 40 + 40 * order], "kind": "speech", "order": order, "source_text": words, "source_lang": lang,
            "confidence": 0.99, "lines": [], "bubble": None, "speaker": "", "sure": True, **more}


@pytest.fixture
def project(tmp_path):
    folder = tmp_path / "my [манга] film"
    images.write(folder / "pages/001.png", np.full((400, 600, 3), 200, np.uint8))
    files.write_json(folder / "read.json", {"direction": "ltr", "pages": [{"id": "p_1", "file": "pages/001.png", "number": 1, "name": "1", "width": 600, "height": 400}],
                                            "panels": [{"id": "n_0", "page": "p_1", "bbox": [0, 0, 600, 400], "order": 0, "borderless": False}],
                                            "texts": [text("t_1", 0, "Hi Bo!"), text("t_2", 1, "どこ?", "ja")]})
    files.write_json(folder / "reading.json", {"reader": "handoff", "so_far": "", "problems": [], "panels": [{"id": "n_0", "figures": []}], "texts": [
        {"id": "t_1", "kind": "speech", "speaker": "ann", "english": "", "emotion": "neutral", "box": None, "keep": False},
        {"id": "t_2", "kind": "speech", "speaker": "ann", "english": "", "emotion": "neutral", "box": None, "keep": False}]})
    files.write_json(folder / "cast.json", {"people": [{"id": "ann", "name": "Ann", "voice": "af_bella"}, {"id": "bo", "name": "Bo", "voice": "am_puck"}]})
    files.write_text(tmp_path / "secret.txt", "secret")
    return SimpleNamespace(folder=folder, id=folder.name, settings={"title": "Film", "rights": "own"}, read=lambda name: files.read_json(folder / f"{name}.json"))


@pytest.fixture
def ask(project):
    """Sends a request to a running page: ask(method, path, data, **headers) -> (status, answer)."""
    running = server.Server(project, 0)
    threading.Thread(target=running.serve_forever, daemon=True).start()

    def send(method, path, data=None, **headers):
        line = http.client.HTTPConnection("127.0.0.1", running.server_address[1], timeout=10)
        body = json.dumps(data).encode() if data is not None else None
        fields = {"Content-Type": "application/json", "X-Review-Key": running.key, **{k.replace("_", "-"): v for k, v in headers.items()}}
        line.request(method, path, body, {k: v for k, v in fields.items() if v is not None})
        reply = line.getresponse()
        said = reply.read()
        return reply.status, json.loads(said) if reply.headers.get_content_type() == "application/json" else said
    send.server = running
    yield send
    running.shutdown()
    running.server_close()


def save(ask, table, changes, **more):
    return ask("POST", "/api/save", {"version": ask("GET", "/api/state")[1]["version"], "changes": {table: changes}, **more})


def test_it_listens_on_this_laptop_only(ask):
    assert ask.server.server_address[0] == "127.0.0.1"


def test_the_page_shows_what_was_read(ask):
    status, state = ask("GET", "/api/state")
    assert status == 200 and [t["id"] for t in state["texts"]] == ["t_1", "t_2"] and state["texts"][0]["speaker"] == "ann"
    assert {p["id"] for p in state["people"]} == {"ann", "bo", "narrator", "someone"}, "the two who are always there can be chosen too"
    status, page = ask("GET", "/")
    assert status == 200 and ask.server.key.encode() in page
    assert ask("GET", "/file/pages/001.png")[0] == 200


def test_a_change_goes_only_into_edits_and_stays(ask, project):
    before = {path: path.read_bytes() for path in project.folder.glob("*.json")}
    assert save(ask, "reading", {"texts": {"t_1": {"speaker": "bo"}}})[0] == 200
    assert ask("GET", "/api/state")[1]["texts"][0]["speaker"] == "bo"
    assert files.read_json(project.folder / "edits/reading.json") == {"texts": {"t_1": {"speaker": "bo"}}}
    assert {path: path.read_bytes() for path in project.folder.glob("*.json")} == before


def test_a_second_change_does_not_forget_the_first(ask, project):
    save(ask, "reading", {"texts": {"t_1": {"speaker": "bo"}}})
    save(ask, "reading", {"texts": {"t_1": {"emotion": "angry"}, "t_2": {"english": "Where?"}}})
    assert files.read_json(project.folder / "edits/reading.json")["texts"] == {"t_1": {"speaker": "bo", "emotion": "angry"}, "t_2": {"english": "Where?"}}


def test_an_old_copy_of_the_page_cannot_overwrite_newer_work(ask):
    old = ask("GET", "/api/state")[1]["version"]
    assert save(ask, "reading", {"texts": {"t_1": {"speaker": "bo"}}})[0] == 200
    status, said = ask("POST", "/api/save", {"version": old, "changes": {"reading": {"texts": {"t_1": {"speaker": "ann"}}}}})
    assert status == 412 and "again" in said["next_step"]
    assert ask("GET", "/api/state")[1]["texts"][0]["speaker"] == "bo"


@pytest.mark.parametrize("headers", [{"Origin": "http://evil.example"}, {"Host": "evil.example"}, {"X_Review_Key": None}, {"X_Review_Key": "wrong"}, {"Content_Type": "text/plain"}])
def test_another_website_cannot_change_anything(ask, project, headers):
    version = ask("GET", "/api/state")[1]["version"]
    assert ask("POST", "/api/save", {"version": version, "changes": {"reading": {"texts": {"t_1": {"speaker": "bo"}}}}}, **headers)[0] == 403
    assert not (project.folder / "edits/reading.json").exists()


def test_another_website_cannot_read_the_pages(ask):
    assert ask("GET", "/api/state", Host="evil.example")[0] == 403
    assert ask("GET", "/api/state", X_Review_Key=None)[0] == 403


@pytest.mark.parametrize("path", ["/file/../secret.txt", "/file/..%2Fsecret.txt", "/file/project.json", "/file/edits/reading.json", "/file/C:/Windows/win.ini", "/file/pages/../../secret.txt"])
def test_only_pictures_and_voices_of_the_project_are_given(ask, path):
    assert ask("GET", path)[0] == 404


@pytest.mark.parametrize("table, changes", [("secrets", {}), ("reading", {"texts": {"t_1": {"kind": "song"}}}), ("reading", {"texts": {"t_1": {"colour": "red"}}}), ("reading", {"texts": {"t_1": {"speaker": "nobody"}}}),
                                            ("cast", {"people": {"ann": {"voice": "jf_alpha"}}}), ("read", {"texts": {"t_1": {"bbox": [90, 10, 10, 40]}}}), ("reading", {"beats": {}})])
def test_a_change_that_cannot_work_is_refused_and_nothing_is_written(ask, project, table, changes):
    status, said = save(ask, table, changes)
    assert status == 422 and said["message"]
    assert not list(project.folder.glob("edits/*"))


def test_a_bubble_can_be_added_and_taken_out(ask, project):
    status, said = save(ask, "read", {"texts": {"new": {"page": "p_1", "panel": "n_0", "bbox": [200, 200, 300, 250], "kind": "speech", "source_text": "Wait!", "order": 0.5}}})
    assert status == 200
    new = said["made"]["new"]
    assert [t["id"] for t in stages.effective(project, "read")["texts"]] == ["t_1", new, "t_2"], "its order says where it belongs"
    assert stages.orphans(project, "read") == []
    assert [t["source_text"] for t in ask("GET", "/api/state")[1]["texts"]] == ["Hi Bo!", "Wait!", "どこ?"]
    assert save(ask, "read", {"texts": {new: None, "t_2": None}})[0] == 200
    assert [t["id"] for t in stages.effective(project, "read")["texts"]] == ["t_1"]


def test_a_new_bubble_can_have_a_speaker_at_once(ask, project):
    new = save(ask, "read", {"texts": {"new": {"page": "p_1", "panel": "n_0", "bbox": [200, 200, 300, 250], "kind": "speech", "source_text": "Wait!", "order": 0.5}}})[1]["made"]["new"]
    assert save(ask, "reading", {"texts": {new: {"speaker": "bo"}}})[0] == 200
    shown = next(t for t in ask("GET", "/api/state")[1]["texts"] if t["id"] == new)
    assert (shown["speaker"], shown["kind"]) == ("bo", "speech")
    assert ask("GET", "/api/state")[1]["lost"] == [], "its note is written by the next run, so nothing is lost"
    assert save(ask, "read", {"texts": {new: None}})[0] == 200
    assert ask("GET", "/api/state")[1]["lost"] == [], "what was said about it goes with it"


def test_the_order_can_be_changed(ask, project):
    assert save(ask, "read", {"texts": {"t_1": {"order": 5}}})[0] == 200
    assert [t["id"] for t in stages.effective(project, "read")["texts"]] == ["t_2", "t_1"]


def test_face_points_go_to_the_panel(ask, project):
    figure = {"who": "ann", "box": [0, 0, 500, 1000], "head": [250, 200], "neck": [250, 400]}
    assert save(ask, "reading", {"panels": {"n_0": {"figures": [figure]}}})[0] == 200
    assert stages.effective(project, "reading")["panels"][0]["figures"][0]["head"] == [250, 200]
    assert save(ask, "reading", {"panels": {"n_0": {"figures": [{**figure, "who": "nobody"}]}}})[0] == 200, "a figure may be someone who never speaks"
    assert save(ask, "reading", {"panels": {"n_0": {"figures": [{**figure, "head": [5000, 1]}]}}})[0] == 422


def test_approving_names_the_line_that_has_no_english(ask, project):
    version = ask("GET", "/api/state")[1]["version"]
    status, said = ask("POST", "/api/approve", {"version": version})
    assert status == 422 and "t_2" in said["message"] and "t_1" not in said["message"]
    assert not server.is_approved(project)
    save(ask, "reading", {"texts": {"t_2": {"english": "Where?"}}})
    assert ask("POST", "/api/approve", {"version": ask("GET", "/api/state")[1]["version"]})[0] == 200
    assert server.is_approved(project)
    save(ask, "reading", {"texts": {"t_2": {"english": "Where to?"}}})
    assert not server.is_approved(project), "a change after the approval has to be approved too"


def test_a_project_that_was_not_read_yet_is_explained(tmp_path):
    empty = SimpleNamespace(folder=tmp_path, id="empty", settings={})
    with pytest.raises(AppError) as error:
        server.Server(empty, 0)
    assert error.value.code == "nothing_to_review" and "ac run" in error.value.next_step
