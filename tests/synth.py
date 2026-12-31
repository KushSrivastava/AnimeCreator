"""Draws comic pages with known answers: where the panels are, in which order, and what is written.

    image, truth = synth.page("rtl_grid", "ja", seed=1)

Nobody's comic is used. The figures are simple on purpose; the panel shapes and lettering are what is tested.
Run this file to write one page of each layout to tests/pages/synth/ and look at them.
"""
import math
import random
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

LAYOUTS = ("ltr_grid", "rtl_grid", "strip", "borderless", "spread", "black_gutter", "tall_beside_two", "full_page")
LANGS = ("en", "ja", "ko")
FONTS = {"en": "comic.ttf", "ja": "YuGothB.ttc", "ko": "malgunbd.ttf"}
WORDS = {
    "en": {"speech": ["Where did you go?", "I waited all night.", "Run! It is behind you!", "That was my last coin.",
                      "You never told me the truth.", "Hold the door!", "We leave at dawn.", "Is anyone there?"],
           "narration": ["Three years later", "Far to the north", "That evening"], "sfx": ["BOOM", "CRASH", "WHOOSH"]},
    "ja": {"speech": ["どこへ行ったの?", "一晩中待っていた。", "逃げろ!後ろだ!", "最後の一枚だった。",
                      "本当のことを言って。", "扉を押さえろ!", "夜明けに出発する。", "誰かいるのか?"],
           "narration": ["三年後", "北の果て", "その夜"], "sfx": ["ドドド", "ガシャン", "ゴゴゴ"]},
    "ko": {"speech": ["어디 갔었어?", "밤새 기다렸어.", "도망쳐! 뒤에 있어!", "마지막 동전이었어.",
                      "진실을 말해 줘.", "문을 잡아!", "새벽에 떠난다.", "거기 누구 있어?"],
           "narration": ["삼 년 후", "먼 북쪽", "그날 저녁"], "sfx": ["쾅", "와장창", "두두두"]},
}
PEOPLE = {"A": (196, 92, 70), "B": (70, 110, 180)}


@lru_cache(maxsize=None)
def _font(lang: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(f"C:/Windows/Fonts/{FONTS[lang]}", size)


def missing_letters(text: str, lang: str) -> list[str]:
    """Letters that the font would draw as an empty box."""
    font = _font(lang, 40)
    box = bytes(font.getmask("\uffff"))
    return [letter for letter in text if not letter.isspace() and bytes(font.getmask(letter)) == box]


def _rows(x0, y0, x1, y1, rows: list[int], gap: int, rtl: bool) -> list[tuple]:
    """Panels in reading order for rows with the given numbers of panels."""
    height = (y1 - y0 - gap * (len(rows) - 1)) / len(rows)
    boxes = []
    for r, count in enumerate(rows):
        width = (x1 - x0 - gap * (count - 1)) / count
        top = y0 + r * (height + gap)
        row = [(round(x0 + c * (width + gap)), round(top), round(x0 + c * (width + gap) + width), round(top + height))
               for c in range(count)]
        boxes += reversed(row) if rtl else row
    return boxes


def _panels(layout: str, rtl: bool, rng: random.Random) -> tuple[int, int, list[tuple]]:
    w, h, m, gap = 1000, 1420, 50, 24
    if layout in ("ltr_grid", "rtl_grid", "black_gutter"):
        rows = rng.sample([1, 2, 3], 3)
        return w, h, _rows(m, m, w - m, h - m, rows, gap, rtl or layout == "rtl_grid")
    if layout == "borderless":
        return w, h, _rows(m, m, w - m, h - m, [1, 2, 1], 40, rtl)
    if layout == "full_page":
        return w, h, [(0, 0, w, h)]
    if layout == "spread":
        return 2 * w, h, _rows(m, m, 2 * w - m, h - m, [1, 4], gap, rtl)
    if layout == "tall_beside_two":
        split, middle = round(w * rng.uniform(0.42, 0.55)), round(h * rng.uniform(0.42, 0.58))
        boxes = [(m, m, split, h - m), (split + gap, m, w - m, middle), (split + gap, middle + gap, w - m, h - m)]
        return w, h, [(w - x1, y0, w - x0, y1) for x0, y0, x1, y1 in boxes] if rtl else boxes
    y, boxes = 60, []                                       # strip
    for _ in range(6):
        tall = rng.randint(380, 760)
        boxes.append((0 if rng.random() < 0.3 else 40, y, 760, y + tall))
        y += tall + rng.randint(90, 420)
    return 800, y, boxes


def _picture(size: tuple[int, int], rng: random.Random) -> tuple[Image.Image, dict]:
    """A room or a field with one or two people in it. Returns the picture and where each head is."""
    w, h = size
    top, low = ([rng.randint(110, 225) for _ in range(3)] for _ in range(2))
    ramp = Image.linear_gradient("L").resize(size)
    art = Image.composite(Image.new("RGB", size, tuple(low)), Image.new("RGB", size, tuple(top)), ramp)
    draw = ImageDraw.Draw(art)
    ground = round(h * rng.uniform(0.68, 0.8))
    draw.rectangle((0, ground, w, h), fill=tuple(round(c * 0.72) for c in low))
    for _ in range(14):
        x, y = rng.randint(0, w), rng.randint(0, h)
        draw.line((x, y, x + rng.randint(-60, 60), y + rng.randint(10, 60)), fill=(70, 70, 80), width=2)
    heads, names = {}, rng.sample(sorted(PEOPLE), 2 if w > 380 else 1)
    for i, name in enumerate(names):
        r = round(min(w, h) * 0.11)
        x, y = round(w * (i + 0.5) / len(names) + rng.randint(-r, r) // 2), ground - round(2.1 * r)
        draw.polygon([(x - r, h), (x - 0.8 * r, y + r), (x + 0.8 * r, y + r), (x + r, h)], fill=PEOPLE[name], outline=(20, 20, 20))
        draw.ellipse((x - r, y - r, x + r, y + r), fill=(238, 205, 178), outline=(20, 20, 20), width=3)
        draw.pieslice((x - r, y - r, x + r, y + r), 180, 360, fill=tuple(c // 2 for c in PEOPLE[name]))
        for side in (-0.35, 0.35):
            draw.ellipse((x + side * r - 4, y + 0.2 * r - 6, x + side * r + 4, y + 0.2 * r + 6), fill=(20, 20, 20))
        heads[name] = (x, y, r)
    return art, heads


def _wrap(text: str, lang: str, font, width: float) -> str:
    parts = text.split(" ") if lang != "ja" else list(text)
    glue, lines = " " if lang != "ja" else "", [""]
    for part in parts:
        longer = f"{lines[-1]}{glue}{part}" if lines[-1] else part
        if lines[-1] and part not in "。、!?" and font.getlength(longer) > width:
            lines.append(part)
        else:
            lines[-1] = longer
    return "\n".join(lines)


def _lettering(art: Image.Image, heads: dict, lang: str, rng: random.Random, words: dict, inset: int) -> list[dict]:
    draw, found = ImageDraw.Draw(art), []
    w, h = art.size
    font = _font(lang, 24 if min(w, h) < 420 else 30)

    def block(text, wide):
        text = _wrap(text, lang, font, wide)
        return text, draw.multiline_textbbox((0, 0), text, font=font, align="center", spacing=6)

    if rng.random() < 0.35:
        words_now = words["narration"].pop()
        text, (_, _, tw, th) = block(words_now, w * 0.8)
        box = (inset, h - inset - th - 22, inset + tw + 24, h - inset)
        draw.rectangle(box, fill=(250, 244, 214), outline=(20, 20, 20), width=3)
        draw.multiline_text((box[0] + 12, box[1] + 8), text, font=font, fill=(10, 10, 10), spacing=6)
        found.append({"kind": "narration", "text": words_now, "speaker": "", "bbox": box})
    for i, (name, (hx, hy, r)) in enumerate(sorted(heads.items(), key=lambda item: item[1][0])):
        room = w / len(heads)
        words_now = words["speech"].pop()
        text, (_, _, tw, th) = block(words_now, room * 0.55)
        bw, bh = tw * 1.42 + 24, th * 1.42 + 24
        cx, cy = min(max(hx, room * i + bw / 2 + inset), room * (i + 1) - bw / 2 - inset), bh / 2 + inset
        if cy + bh / 2 > hy - r - 10 or bw > room - 2 * inset:      # no room for the bubble: leave this one silent
            words["speech"].insert(0, words_now)
            continue
        draw.polygon([(cx - 14, cy + bh / 2 - 12), (cx + 14, cy + bh / 2 - 12), (cx + (hx - cx) / 2, min(hy - r - 6, cy + bh / 2 + 60))], fill="white", outline=(20, 20, 20))
        draw.ellipse((cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2), fill="white", outline=(20, 20, 20), width=3)
        draw.polygon([(cx - 11, cy + bh / 2 - 14), (cx + 11, cy + bh / 2 - 14), (cx, cy + bh / 2 - 2)], fill="white")
        draw.multiline_text((cx, cy), text, font=font, fill=(10, 10, 10), anchor="mm", align="center", spacing=6)
        found.append({"kind": "speech", "text": words_now, "speaker": name,
                      "bbox": tuple(round(v) for v in (cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2))})
    if rng.random() < 0.3 and min(w, h) > 380:
        words_now = words["sfx"].pop()
        big = _font(lang, 72)
        x0, y0, x1, y1 = draw.textbbox((0, 0), words_now, font=big, stroke_width=6)
        patch = Image.new("RGBA", (x1 - x0 + 8, y1 - y0 + 8))
        ImageDraw.Draw(patch).text((4 - x0, 4 - y0), words_now, font=big, fill=(230, 60, 40), stroke_width=6, stroke_fill="white")
        patch = patch.rotate(rng.choice((-14, 12)), expand=True)
        px, py = w - patch.width - 12, h - patch.height - 70
        if px > 0 and not any(t["bbox"][2] > px and t["bbox"][3] > py for t in found):
            art.paste(patch, (px, py), patch)
            found.append({"kind": "sfx", "text": words_now, "speaker": "", "bbox": (px, py, px + patch.width, py + patch.height)})
    return found


def _faded(size: tuple[int, int]) -> Image.Image:
    """A mask for pictures without a frame: solid inside, fading out at the edge."""
    w, h = size
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((14, 14, w - 14, h - 14), 60, fill=255)
    return mask.resize((max(1, w // 8), max(1, h // 8))).resize(size, Image.BICUBIC)


def page(layout: str, lang: str, seed: int) -> tuple[Image.Image, dict]:
    rng = random.Random(f"{layout}/{lang}/{seed}")
    rtl = layout == "rtl_grid" or (lang == "ja" and layout != "strip" and layout != "ltr_grid")
    width, height, boxes = _panels(layout, rtl, rng)
    paper = (12, 12, 14) if layout == "black_gutter" else (255, 255, 255)
    image, panels, texts = Image.new("RGB", (width, height), paper), [], []
    deck = {kind: rng.sample(choices * 4, len(choices) * 4) for kind, choices in WORDS[lang].items()}
    for number, (x0, y0, x1, y1) in enumerate(boxes):
        art, heads = _picture((x1 - x0, y1 - y0), rng)
        open_edge = layout == "borderless" and number in (1, 3)
        lettering = _lettering(art, heads, lang, rng, deck, inset=40 if open_edge else 8)
        if open_edge:
            image.paste(art, (x0, y0), _faded(art.size))
        else:
            image.paste(art, (x0, y0))
            if layout != "full_page":
                ImageDraw.Draw(image).rectangle((x0, y0, x1 - 1, y1 - 1), outline=(10, 10, 10), width=4)
        panels.append({"bbox": [x0, y0, x1, y1], "borderless": open_edge or layout == "full_page"})
        texts += [{**t, "panel": number, "bbox": [math.floor(t["bbox"][0]) + x0, math.floor(t["bbox"][1]) + y0,
                                                  math.floor(t["bbox"][2]) + x0, math.floor(t["bbox"][3]) + y0]} for t in lettering]
    direction = "strip" if layout == "strip" else "rtl" if rtl else "ltr"
    return image, {"layout": layout, "lang": lang, "direction": direction, "width": width, "height": height,
                   "panels": panels, "texts": texts}


if __name__ == "__main__":
    out = Path(__file__).parent / "pages" / "synth"
    out.mkdir(parents=True, exist_ok=True)
    for i, name in enumerate(LAYOUTS):
        page(name, LANGS[i % 3], 1)[0].save(out / f"{name}_{LANGS[i % 3]}.png")
