"""What every page reader has in common: permission, price, daily limit, waiting and checking the answer."""
import base64
import json
import os
import re
import time
import tomllib
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

from pydantic import BaseModel, ValidationError

from animecreator import ROOT, files
from animecreator.errors import AppError
from animecreator.readers import prompts
from animecreator.stages import Waiting

QUOTA = ROOT / "tools/quota.json"
LONGEST_WAIT = 65.0                                     # seconds. A longer wish means: the free amount for now is used up


def config() -> dict:
    return tomllib.loads((ROOT / "config/readers.toml").read_text(encoding="utf-8"))


def secret(name: str) -> str:
    """A key from the environment or from .env. It is used in a header and never printed, saved or put into an address."""
    if os.environ.get(name, "").strip():
        return os.environ[name].strip()
    path = ROOT / ".env"
    if not path.exists():
        return ""
    found = re.search(rf"^\s*{name}\s*=\s*(\S+)\s*$", path.read_text(encoding="utf-8-sig"), re.MULTILINE)
    return found[1].strip("'\"") if found else ""


def parse(text: str, schema: type[BaseModel]) -> BaseModel:
    """Read the answer. Small slips such as a code fence or a comma too many are repaired."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("there is no JSON object in the answer")
    body = text[start:end + 1]
    try:
        data = json.loads(body)
    except ValueError:
        data = json.loads(re.sub(r",\s*([}\]])", r"\1", body))
    return schema.model_validate(data)


def wrong(error: Exception) -> str:
    if isinstance(error, ValidationError):
        return "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()[:6])
    return str(error)


class Reader:
    name = ""
    pages_at_once = 4
    wants_panels = False                                # also one picture for each panel

    def ask(self, task: str, pictures: list[Path], schema: type[BaseModel], context: dict) -> BaseModel:
        raise NotImplementedError


class Hosted(Reader):
    """A reader behind an address. Subclasses build the request and take the text out of the reply."""
    key_name = ""

    def __init__(self):
        self.settings = config()[self.name]
        self.model = self.settings["model"]

    def check_price(self) -> None:
        raise AppError("blocked_price", f"The price of {self.model} is not known.", "Use a reader with a known price of zero.")

    def request(self, instructions: str, content: str, pictures: list[str], schema: type[BaseModel]) -> tuple[str, dict, dict]:
        """Address, headers and body."""
        raise NotImplementedError

    def answer(self, reply: dict) -> str:
        raise NotImplementedError

    def key(self) -> str:
        key = secret(self.key_name) if self.key_name else ""
        if self.key_name and not key:
            raise AppError("key_missing", f"The {self.name} reader needs a key.", f"Put {self.key_name}=... into the file .env, or choose another reader.")
        return key

    def ask(self, task, pictures, schema, context):
        key = self.key()
        self.check_price()
        content = prompts.content(task, context)
        encoded = [base64.b64encode(path.read_bytes()).decode() for path in pictures]
        for attempt in range(2):
            url, headers, body = self.request(prompts.INSTRUCTIONS, content, encoded, schema)
            self._count()
            reply = self._send(url, headers, body, key)
            try:
                return parse(self.answer(reply), schema)
            except (ValueError, KeyError, IndexError, TypeError) as error:
                problem = wrong(error)
                content += f"\n\nYour last answer could not be used ({problem}). Answer again with one JSON object that fits the schema."
        raise Waiting(f"bad_answer: {self.name} answered twice in a way that cannot be used ({problem}). Choose the handoff reader or answer by hand.")

    def _count(self) -> None:
        """One more question today. Nothing is sent once the limit in config/readers.toml is reached."""
        limit = self.settings.get("per_day", 0)
        if not limit:
            return
        used = files.read_json(QUOTA) if QUOTA.exists() else {}
        today = used.get(self.name, {})
        count = today.get("used", 0) if today.get("day") == str(date.today()) else 0
        if count >= limit:
            raise Waiting(f"quota_used: today's {limit} free questions to {self.name} are used. Go on tomorrow, or choose another reader.")
        files.write_json(QUOTA, {**used, self.name: {"day": str(date.today()), "used": count + 1}})

    def _send(self, url: str, headers: dict, body: dict | None, key: str = "") -> dict:
        data = json.dumps(body).encode() if body is not None else None
        hide = lambda text: text.replace(key, "***") if key else text  # noqa: E731
        for attempt in range(4):
            ask = urllib.request.Request(url, data, {"Content-Type": "application/json", **headers})
            try:
                with urllib.request.urlopen(ask, timeout=180) as reply:
                    return json.loads(reply.read())
            except urllib.error.HTTPError as error:
                said = hide(error.read(600).decode(errors="replace"))
                if error.code in (429, 503) and attempt < 3:
                    wish = error.headers.get("Retry-After") or ""
                    pause = float(wish) if re.fullmatch(r"[\d.]+", wish) else 5.0 * 2 ** attempt
                    if pause <= LONGEST_WAIT:
                        time.sleep(min(pause, LONGEST_WAIT))
                        continue
                if error.code == 429 or error.code == 402:
                    raise Waiting(f"quota_used: {self.name} takes no more free questions now. Go on later, or choose another reader.") from None
                raise AppError("reader_failed", f"{self.name} refused the question ({error.code}): {said[:300]}", "Check the key and the model in config/readers.toml.",
                               retry=error.code >= 500) from None
            except (urllib.error.URLError, TimeoutError, OSError) as error:
                raise AppError("offline", f"{self.name} cannot be reached: {hide(str(error))}.", "Check the internet connection, or go on without a reader.", retry=True) from None
            except Exception as error:  # noqa: BLE001 - such an error can hold the headers, and with them the key
                raise AppError("reader_failed", f"{self.name} could not be asked ({type(error).__name__}).", f"Check {self.key_name or 'the address'} and config/readers.toml.") from None
        raise Waiting(f"quota_used: {self.name} is too busy. Go on later.")


def choose(project) -> Reader | None:
    """The reader of this project. A hosted one only if the project allows that pages are shared."""
    from animecreator.readers import gemini, handoff, ollama, openrouter
    name = project.settings["reader"]
    if name == "none":
        return None
    if name == "handoff":
        return handoff.Handoff(project.folder)
    if name in ("gemini", "openrouter") and not project.settings["share_pages"]:
        raise AppError("sharing_is_off", f"The {name} reader sends your pages to another company, and this project does not allow that.",
                       "Set share_pages to true in project.json if you want it, or use --reader handoff.")
    return {"gemini": gemini.Gemini, "openrouter": openrouter.OpenRouter, "ollama": ollama.Ollama}[name]()
