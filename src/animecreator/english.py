"""The one door to the voices. Only a line that is English gets through, as a `SpokenLine`, and nothing else is ever spoken."""
import re
import unicodedata
from dataclasses import dataclass, field

from animecreator.errors import AppError
from animecreator.schema import ENGLISH_VOICE, Line, Term

_PASS = object()
# *sigh* describes a sound that the voices cannot make. Other words between stars are only stressed.
SOUND = re.compile(r"\*\s*(?:(?:deep|heavy|big)\s+)?(?:sigh|gasp|cough|sniff|sniffle|gulp|sob|pant|yawn|groan|moan|chuckle|giggle|snicker|laugh|hic|hiccup|burp|snore|ahem|shiver|shudder|wheeze|whimper)(?:s|ing)?\s*\*", re.IGNORECASE)


def _is_latin(letter: str) -> bool:
    name = unicodedata.name(letter, "")
    return name.startswith("LATIN ") or letter in "ªº"


def check(text: str) -> None:
    """Raise `not_english` unless the text has Latin letters and no letter of any other script."""
    letters = [c for c in text if unicodedata.category(c)[0] in "LM"]
    other = [c for c in letters if not _is_latin(c) and unicodedata.category(c)[0] == "L"]
    if other or not letters:
        raise AppError("not_english", f"This is not English: '{text}'." if other else f"There is nothing to say in '{text}'.",
                       "Write the English words for this line on the review page or in edits/reading.json.")


@dataclass(frozen=True)
class SpokenLine:
    """A line that may be spoken. Only `approve` makes one."""
    id: str
    speaker: str
    text: str                                           # for the subtitle
    say: str                                            # for the voice
    voice: str
    emotion: str
    speed: float
    pitch: float
    _pass: object = field(default=None, repr=False, compare=False)

    def __post_init__(self):
        if self._pass is not _PASS:
            raise TypeError("A SpokenLine is made by english.approve, which checks that it is English.")


def approve(line: Line, glossary: list[Term], voice: str, speed: float = 1.0, pitch: float = 1.0) -> SpokenLine:
    if not re.fullmatch(ENGLISH_VOICE, voice):
        raise AppError("voice_not_english", f"'{voice}' is not an English voice.", "Choose one that starts with af_, am_, bf_ or bm_.")
    say = speakable(line.say or line.text_en, glossary)
    for text in (line.text_en, say):
        try:
            check(text)
        except AppError as error:
            raise AppError(error.code, f"Line {line.id} ('{line.text_en}'): {error.message}", error.next_step) from None
    return SpokenLine(line.id, line.speaker, line.text_en, say, voice, line.emotion, speed, pitch, _PASS)


def speakable(text: str, glossary: list[Term]) -> str:
    """Lettering as a person would say it: no capitals for loudness, no stars, no quotes, hesitation as a sound."""
    say = re.sub(r"[*“”\"«»„~_#]", " ", SOUND.sub(" ", text)).replace("…", "...").replace("’", "'")
    say = re.sub(r"^[\s.,]+", "", say)                      # dots before a line are a pause, and the voice makes a sound of them
    letters = [c for c in say if c.isalpha()]
    if sum(c.isupper() for c in letters) > 0.75 * len(letters) and len(letters) > 4:
        say = re.sub(r"(^\W*|[.!?]\s+)([a-z])", lambda m: m[1] + m[2].upper(), say.lower())
        say = re.sub(r"\bi\b", "I", say)
    say = re.sub(r"\b([B-HJ-Zb-hj-z])-(\1)", r"\2", say, flags=re.IGNORECASE)                     # W-what
    say = re.sub(r"(^|(?<=[^.][.!?]\s))([a-z])", lambda m: m[1] + m[2].upper(), say)
    say = re.sub(r"\b([AaUu])\.\.\.", lambda m: f"{m[1]}h...", say)                              # "A... wait" is a sound, not a letter
    say = re.sub(r"\b([Hh])ya+h+\b", lambda m: "Yaah" if m[1] == "H" else "yaah", say)             # "Hyaaah" was read as "high-aa-uh"
    say = re.sub(r"(?<=[A-Za-z])a{3,}(?=h*\b)|\bAa{2,}(?=h*\b)", lambda m: "Aa" if m[0][0] == "A" else "aa", say)
    say = re.sub(r"([A-Za-z])\1{3,}", r"\1\1\1", say)
    say = re.sub(r"[!?]*\?[!?]*", "?", re.sub(r"!+", "!", say))
    for term in glossary:
        if term.say:
            say = re.sub(rf"\b{re.escape(term.english)}\b", term.say, say)
    return re.sub(r"\s+([.,!?])", r"\1", re.sub(r"\s+", " ", say)).strip()
