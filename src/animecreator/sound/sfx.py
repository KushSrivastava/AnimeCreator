"""Sound effects: which effect a drawn sound word stands for."""
import re
import tomllib
import unicodedata
from functools import lru_cache

from animecreator import ROOT


def _short(word: str) -> str:
    """BOOOM!! becomes bom, and ドドドド becomes ド, so that every length of a word is found."""
    word = unicodedata.normalize("NFKC", word).lower()
    word = "".join(chr(ord(c) + 96) if "ぁ" <= c <= "ゖ" else c for c in word)           # hiragana to katakana
    word = re.sub(r"[\W_ーっッ]", "", word)
    return re.sub(r"(.{1,3}?)\1+", r"\1", word)


@lru_cache(maxsize=1)
def _table() -> dict[str, str]:
    kinds = tomllib.loads((ROOT / "config/sfx_words.toml").read_text(encoding="utf-8"))
    table = {}
    for kind, words in kinds.items():
        for word in words:
            table.setdefault(re.sub(r"[\W_]", "", word).lower(), kind)
            table.setdefault(_short(word), kind)
    return table


def for_word(text: str, lang: str) -> str | None:
    """The effect for a sound word, or None for a word that is not known. The words of all languages lie in one table."""
    exact = re.sub(r"[\W_]", "", text).lower()
    return _table().get(exact) or _table().get(_short(text))
