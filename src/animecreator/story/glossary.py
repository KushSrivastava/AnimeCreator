"""How long a line may take, and shorter words for one that takes too long. Names are kept by the glossary that `script` checks."""
import re

WORDS = 2.5                                             # English words in a second
KANA, KANJI, HANGUL, HAN = 7.5, 1.8, 5.5, 4.5           # beats in a second, beats of one kanji, syllables and characters in a second
WHO = r"(?:I|you|he|she|it|we|they|there)"
NOT = {"is": "isn't", "are": "aren't", "was": "wasn't", "were": "weren't", "do": "don't", "does": "doesn't", "did": "didn't", "can": "can't", "could": "couldn't", "would": "wouldn't",
       "should": "shouldn't", "will": "won't", "has": "hasn't", "have": "haven't", "had": "hadn't"}
MORE = r"(?=\s+\w)"                                     # "that is what it is": the last one stays whole


def seconds(source: str, lang: str) -> float:
    """About how long the original line takes to say."""
    count = lambda letters: len(re.findall(f"[{letters}]", source))  # noqa: E731
    latin = len(re.findall(r"[A-Za-z']+|\d+", source)) / WORDS
    if lang == "ko":
        return count("가-힣") / HANGUL + latin
    if lang == "zh":
        return count("一-鿿") / HAN + latin
    if lang == "ja":
        return (count("ぁ-ゖァ-ヺー") + KANJI * count("一-鿿々")) / KANA + latin
    return latin


def room(source: str, lang: str) -> float:
    """The time that its English line may take. A picture can wait a little, but not twice as long."""
    return round(max(1.2, 1.35 * seconds(source, lang) + 0.4), 1)


def needs(english: str) -> float:
    return len(re.findall(r"[\w'’]+", english)) / WORDS


def _capital(old: str, new: str) -> str:
    return new[0].upper() + new[1:] if old[0].isupper() else new


def shorten(text: str) -> str:
    """The same sentence with fewer words: no fillers, and words drawn together as people speak. A "not" always stays."""
    def swap(pattern, new):
        nonlocal text
        text = re.sub(pattern, new, text, flags=re.IGNORECASE)
    swap(r"(^|(?<=[.!?]\s))(?:(?:well|actually|you know|i mean|honestly|basically|in fact),\s+)+", "")
    swap(r",\s+(?:you know|you see|i mean|actually)(?=[,.!?])", "")
    swap(r"\b(?:really|very|actually|quite)\s+(?=\w)", "")
    swap(r"\b(am|is|are|was|were)\s+just\s+(?=(?:an?|the)\s)", r"\1 ")
    swap(rf"\b(think|hope|believe|guess|know)\s+that\s+(?={WHO}\b)", r"\1 ")
    swap(rf"\b({'|'.join(NOT)})\s+({WHO})\s+not\b", lambda m: f"{_capital(m[1], NOT[m[1].lower()])} {m[2]}")
    swap(r"\bcan\s?not\b", lambda m: _capital(m[0], "can't"))
    swap(rf"\b({'|'.join(NOT)})\s+not\b", lambda m: _capital(m[1], NOT[m[1].lower()]))
    swap(rf"\b(I)\s+am\b{MORE}", r"\1'm")
    swap(rf"\b(you|we|they)\s+are\b{MORE}", r"\1're")
    swap(rf"\b(he|she|it|that|there|here|what|who|where)\s+is\b{MORE}", r"\1's")
    swap(rf"\b(I|you|he|she|it|we|they)\s+will\b{MORE}", r"\1'll")
    return re.sub(r"(^|(?<=[.!?]\s))([a-z])", lambda m: m[2].upper(), text.strip())


def fit(id: str, source: str, lang: str, words: str) -> tuple[str, str]:
    """The line as it will be spoken, and what a person should know about it."""
    most = room(source, lang)
    if lang == "en" or needs(words) <= most:
        return words, ""
    short = shorten(words)
    left = f" It still takes about {needs(short):.1f} seconds and has {most:.1f}." if needs(short) > most else ""
    if short != words:
        return short, f"{id} was shortened to '{short}' from '{words}'.{left}"
    return words, f"{id} '{words}' takes about {needs(words):.1f} seconds, and the original has {most:.1f}. A shorter line would fit better."
