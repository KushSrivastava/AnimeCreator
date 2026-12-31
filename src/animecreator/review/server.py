"""The review page: http://127.0.0.1:8765, for this laptop only. It shows what was read and planned, and writes corrections into `edits/`.

A page of another website can send requests to this address, so each one must carry a key that only our own page knows, and the right host name.
"""
import json
import mimetypes
import re
import secrets
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from animecreator import english, files, stages
from animecreator.errors import AppError
from animecreator.schema import Card, Line, Panel, PanelNote, Planned, TextItem, TextNote
from animecreator.story import cast

PAGE = Path(__file__).with_name("index.html")
SHOWN = ("pages", "audio/voice")                        # folders whose files the page may show
LARGEST = 2_000_000                                     # bytes of a request
TABLES = {("read", "texts"): TextItem, ("read", "panels"): Panel, ("reading", "texts"): TextNote, ("reading", "panels"): PanelNote,
          ("cast", "people"): Card, ("script", "lines"): Line, ("shots", "shots"): Planned}


class Refused(Exception):
    def __init__(self, status: int, message: str, next_step: str = ""):
        super().__init__(message)
        self.status, self.said = status, {"message": message, "next_step": next_step}


def _exists(project, name: str) -> bool:
    return any((project.folder / f"{name}.{kind}").exists() for kind in ("json", "yaml"))


def _table(project, name: str, table: str) -> list[dict]:
    return stages.effective(project, name).get(table, []) if _exists(project, name) else []


def _notes(project) -> dict[str, dict]:
    """What is known about each lettering: the reader's note, or the correction of a note that the next run will write."""
    notes, edits = {note["id"]: note for note in _table(project, "reading", "texts")}, stages._edits(project, "reading").get("texts", {})
    for text in _table(project, "read", "texts"):
        if text["id"] not in notes:
            who = text.get("speaker") or (cast.NARRATOR if text["kind"] == "narration" else cast.SOMEONE)
            notes[text["id"]] = {"id": text["id"], "kind": text["kind"], "speaker": who, "english": "", "emotion": "neutral", "box": None, "keep": False, **(edits.get(text["id"]) or {})}
    return notes


def version(project) -> str:
    """Changes whenever something that the page shows changes."""
    return files.digest(*[project.folder / place / name for name in ("read.json", "reading.json", "cast.json", "script.json", "shots.yaml", "shots.json") for place in ("", "edits")])


def state(project) -> dict:
    notes, voiced = _notes(project), {id for line in _table(project, "script", "lines") for id in line["text_ids"]}
    texts = [{**text, **{key: value for key, value in notes[text["id"]].items() if key != "box"}, "spoken": text["id"] in voiced} for text in _table(project, "read", "texts")]
    made = {voice["id"]: voice["wav"] for voice in files.read_json(project.folder / "voice.json")["lines"]} if _exists(project, "voice") else {}
    people = _table(project, "cast", "people")
    for id, name in ((cast.NARRATOR, "Narrator"), (cast.SOMEONE, "Someone")):
        if not any(person["id"] == id for person in people):
            people.append({"id": id, "name": name, "voice": ""})
    return {"id": project.id, "title": project.settings.get("title", project.id), "version": version(project), "approved": is_approved(project),
            "pages": files.read_json(project.folder / "read.json")["pages"], "panels": _table(project, "read", "panels"), "texts": texts, "people": people,
            "figures": {note["id"]: note.get("figures", []) for note in _table(project, "reading", "panels")},
            "lines": [{**line, "wav": made.get(line["id"], "")} for line in _table(project, "script", "lines")],
            "shots": [{key: shot[key] for key in ("id", "number", "panels", "action", "seconds", "tier", "template", "camera", "art_size", "lines")} for shot in _table(project, "shots", "shots")],
            "voices": sorted({voice for voices in cast.VOICES.values() for voice, _, _ in voices} | {person["voice"] for person in people if person["voice"]}),
            "lost": [f"{name}/{lost}" for name in ("read", "reading", "cast", "script", "shots") if _exists(project, name) for lost in stages.orphans(project, name)
                     if name != "reading" or lost.rpartition("/")[2] not in notes]}


# ---- approving

def _content(project) -> str:
    """What a person approves. It does not change when the machine makes the same thing again."""
    notes = _notes(project)
    words = [[text["id"], text["source_text"], *(notes[text["id"]].get(key) for key in ("kind", "speaker", "english", "emotion", "cut"))] for text in _table(project, "read", "texts")]
    return files.digest(words, [[person["id"], person.get("voice")] for person in _table(project, "cast", "people")], *[stages._edits(project, name) for name in ("script", "shots")])


def is_approved(project) -> bool:
    path = project.folder / "edits/approved.json"
    return path.exists() and _exists(project, "read") and files.read_json(path).get("content") == _content(project)


def _open_lines(project) -> list[str]:
    notes, found = _notes(project), []
    for text in _table(project, "read", "texts"):
        note = notes[text["id"]]
        words = note.get("english") or (text["source_text"] if text["source_lang"] == "en" else "")
        if note["kind"] not in cast.VOICED or note.get("cut") or not any(c.isalpha() for c in words or text["source_text"]):
            continue
        try:
            english.check(words)
        except AppError:
            found.append(f"{text['id']} '{text['source_text']}'")
    return found


def approve(project) -> dict:
    if missing := _open_lines(project):
        raise Refused(422, f"These lines have no English yet: {', '.join(missing)}.", "Write what is said, or set their kind to sign or sfx.")
    files.write_json(project.folder / "edits/approved.json", {"content": _content(project)})
    return {"next_step": f"Go on with: ac run {project.id}"}


# ---- saving

def _checked(project, name: str, table: str, id: str, before: dict | None, change: dict, people: set[str]) -> None:
    shape = TABLES[name, table]
    if not isinstance(change, dict):
        raise Refused(422, f"The change of {id} is not a set of fields.")
    fields = {key: value for key, value in change.items() if not (table == "texts" and name == "reading" and key == "cut" and isinstance(value, bool))}
    try:
        if before is None:                              # a note that the next run writes: each field for itself
            for key, value in fields.items():
                if key not in shape.model_fields:
                    raise Refused(422, f"{id}: there is no field '{key}'.")
                TypeAdapter(shape.model_fields[key].annotation).validate_python(value)
        else:
            shape.model_validate({**{key: value for key, value in before.items() if key != "cut" or shape is Line}, **fields, "id": id})
    except ValidationError as error:
        first = error.errors()[0]
        raise Refused(422, f"{id}: {'.'.join(map(str, first['loc'])) or 'the value'}: {first['msg']}") from None
    if "bbox" in change and not (0 <= change["bbox"][0] < change["bbox"][2] and 0 <= change["bbox"][1] < change["bbox"][3]):
        raise Refused(422, f"{id}: the box has no size.")
    if name == "reading" and table == "texts" and change.get("speaker") and change["speaker"] not in people:
        raise Refused(422, f"{id}: '{change['speaker']}' is not in the cast.", "Choose someone from the list.")


def _new_text(project, change: dict) -> tuple[str, dict]:
    whole = {"kind": "speech", "source_text": "", "source_lang": "en", "confidence": 1.0, "order": 0, **change}
    id = f"{cast.OWN}{files.digest(whole, secrets.token_hex(4))[:8]}"
    _checked(project, "read", "texts", id, {}, whole, set())
    return id, {"new": True, **whole}


def _shot_problems(project, edited: dict) -> list[str]:
    from animecreator.story import shots
    plan = [{**shot, **(edited.get(shot["id"]) or {})} for shot in stages._result(project, "shots")["shots"]]
    return shots.validate([Planned(**shot) for shot in plan], project)


def save(project, given: dict) -> dict:
    """Checks everything first, then writes it. `changes` is {file: {table: {id: {field: value}}}}; an id that begins with `new` is something new."""
    if not isinstance(given, dict) or not isinstance(given.get("changes"), dict):
        raise Refused(422, "There are no changes in this request.")
    if given.get("version") != version(project):
        raise Refused(412, "Something was changed since this page was loaded.", "Load the page again. Then make your last change once more.")
    people = {person["id"] for person in _table(project, "cast", "people")} | {cast.NARRATOR, cast.SOMEONE}
    made, result = {}, {}
    for name, tables in sorted(given["changes"].items(), key=lambda pair: pair[0] != "read"):       # new lettering first, others may speak about it
        if name not in {known for known, _ in TABLES} or not isinstance(tables, dict):
            raise Refused(422, f"'{name}' cannot be changed here.")
        for table, changes in tables.items():
            if (name, table) not in TABLES or not isinstance(changes, dict):
                raise Refused(422, f"'{name}/{table}' cannot be changed here.")
            edits = result.setdefault(name, stages._edits(project, name)).setdefault(table, {})
            now = {item["id"]: item for item in _table(project, name, table)}
            for id, change in changes.items():
                if (name, table) == ("read", "texts") and id.startswith("new") and id not in now:
                    made[id], edits[made[id]] = (new := _new_text(project, change or {}))
                    now[new[0]] = {}
                    continue
                id = made.get(id, id)
                if change is None:
                    if (edits.get(id) or {}).get("new"):
                        del edits[id]
                        result.setdefault("reading", stages._edits(project, "reading")).get("texts", {}).pop(id, None)
                    else:
                        edits[id] = None
                    continue
                known = id in now or id in made.values() or name == "reading" and table == "texts" and id in _notes(project)
                if not known:
                    raise Refused(422, f"There is no {id} in {table}.")
                _checked(project, name, table, id, now.get(id), change, people)
                edits[id] = {**(edits.get(id) or {}), **change}
    if "shots" in result and (wrong := _shot_problems(project, result["shots"].get("shots", {}))):
        raise Refused(422, f"The shot plan would not work: {'; '.join(wrong[:3])}.")
    for name, tables in result.items():
        files.write_json(project.folder / "edits" / f"{name}.json", {table: changes for table, changes in tables.items() if changes})
    return {"version": version(project), "made": made}


# ---- the server

class Handler(BaseHTTPRequestHandler):
    server_version, protocol_version = "AnimeCreator", "HTTP/1.1"

    def log_message(self, *_):
        pass

    def _send(self, status: int, body: bytes, kind: str) -> None:
        self.send_response(status)
        for name, value in (("Content-Type", kind), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"),
                            ("X-Frame-Options", "DENY"), ("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'")):
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, data: dict) -> None:
        self._send(status, json.dumps(data, ensure_ascii=False).encode(), "application/json")

    def _allowed(self, key: bool) -> None:
        port = self.server.server_address[1]
        ours = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if self.headers.get("Host") not in ours or self.headers.get("Origin", "http://127.0.0.1").removeprefix("http://") not in {*ours, "127.0.0.1"}:
            raise Refused(403, "Only the review page itself may ask this.")
        if key and not secrets.compare_digest(self.headers.get("X-Review-Key") or "", self.server.key):
            raise Refused(403, "This page is from an earlier start of the review.", "Load the page again.")

    def _answer(self, work) -> None:
        try:
            work()
        except Refused as no:
            self._json(no.status, no.said)
        except AppError as error:
            self._json(422, error.as_dict())
        except Exception as error:  # noqa: BLE001 - the page must hear about it
            self._json(500, {"message": f"{type(error).__name__}: {error}", "next_step": "Load the page again."})

    def do_GET(self):  # noqa: N802
        self._answer(self._get)

    def do_POST(self):  # noqa: N802
        self._answer(self._post)

    def _get(self) -> None:
        path = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path)
        self._allowed(key=path.startswith("/api/"))
        project = self.server.project
        if path == "/":
            self._send(200, PAGE.read_text(encoding="utf-8").replace("%KEY%", self.server.key).encode(), "text/html; charset=utf-8")
        elif path == "/api/state":
            with self.server.lock:
                self._json(200, state(project))
        elif path.startswith("/file/") and (found := self._file(path.removeprefix("/file/"))):
            self._send(200, found.read_bytes(), mimetypes.guess_type(found.name)[0] or "application/octet-stream")
        else:
            raise Refused(404, "There is nothing at this address.")

    def _file(self, name: str) -> Path | None:
        if not re.fullmatch(r"[^:\\]+", name) or ".." in name.split("/"):
            return None
        path = (self.server.project.folder / name).resolve()
        inside = any(path.is_relative_to((self.server.project.folder / folder).resolve()) for folder in SHOWN)
        return path if inside and path.is_file() else None

    def _post(self) -> None:
        size = int(self.headers.get("Content-Length") or 0)
        if size > LARGEST:
            self.close_connection = True
            raise Refused(413, "This is too much at once.")
        body = self.rfile.read(size)
        self._allowed(key=True)
        if self.headers.get_content_type() != "application/json":
            raise Refused(403, "Only the review page itself may ask this.")
        try:
            given = json.loads(body)
        except ValueError:
            raise Refused(422, "The request is not JSON.") from None
        with self.server.lock:
            if self.path == "/api/save":
                self._json(200, save(self.server.project, given))
            elif self.path == "/api/approve":
                if given.get("version") != version(self.server.project):
                    raise Refused(412, "Something was changed since this page was loaded.", "Load the page again and look at it.")
                self._json(200, approve(self.server.project))
            else:
                raise Refused(404, "There is nothing at this address.")


class Server(ThreadingHTTPServer):
    daemon_threads, allow_reuse_address = True, False

    def __init__(self, project, port: int = 8765):
        if not (project.folder / "read.json").exists():
            raise AppError("nothing_to_review", f"The pages of {project.id} have not been read yet.", f"Read them with: ac run {project.id}")
        self.project, self.key, self.lock = project, secrets.token_urlsafe(24), threading.Lock()
        try:
            super().__init__(("127.0.0.1", port), Handler)
        except OSError as error:
            raise AppError("port_taken", f"Something else uses port {port} already.", f"Close the other review page, or use another number: ac review {project.id} --port {port + 1}") from error
