"""Reads lettering: finds the lines in a text area, reads each one and joins them.

Sizes and colours are prepared as the model card asks: https://huggingface.co/Kellenok/PP-OCRv6_manga
"""
import math
import re
from dataclasses import dataclass
from functools import cached_property

import cv2
import numpy as np

from animecreator import models

MODEL = {"ja": "ocr_ja", "zh": "ocr_ja", "ko": "ocr_ko", "en": "ocr_en"}
AROUND = 24                                             # pixels that the line finder sees around an area


@dataclass(frozen=True)
class OcrText:
    text: str
    confidence: float
    lines: list[tuple[int, int, int, int]]              # on the page
    height: float                                       # of the letters


def join(lines: list[str], lang: str) -> str:
    if lang in ("ja", "zh"):
        return "".join(line.replace(" ", "") for line in lines)
    text = ""
    for line in (line.strip() for line in lines):
        if re.search(r"[^\W\d_]-$", text) and line[:1].islower():        # a word that was split at the end of the line
            text = text[:-1] + line
        else:
            text += line if not text or text.endswith("-") else f" {line}"
    return re.sub(r"\s+([,.!?…])", r"\1", text)


def language(text: str) -> str:
    count = lambda ranges: len(re.findall(f"[{ranges}]", text))  # noqa: E731
    hangul, kana, han, latin = count("가-힣ㄱ-ㅣ"), count("ぁ-ゖァ-ヺ"), count("一-鿿"), count("A-Za-z")
    if hangul > (kana + han + latin) / 2:
        return "ko"
    if kana + han > latin / 2:
        return "ja" if kana > 0.1 * (kana + han) else "zh"
    return "en"


def _tensor(picture: np.ndarray, size: tuple[int, int], mean, spread, kind) -> np.ndarray:
    small = cv2.resize(picture, size, interpolation=cv2.INTER_AREA if size[0] < picture.shape[1] else cv2.INTER_LINEAR)
    return ((small.astype(np.float32) / 255 - mean) / spread).transpose(2, 0, 1).astype(kind)


def _kind(model):
    return np.float16 if "float16" in model.get_inputs()[0].type else np.float32


def thinner(strip: np.ndarray) -> np.ndarray:
    """Takes a little from every stroke. The Korean model reads heavy lettering wrongly where strokes touch: 92 instead of 90 letters in 100 were right on the test comic."""
    size = max(2, round(strip.shape[0] / 24))
    rim = np.concatenate([strip[0], strip[-1]])
    return (cv2.dilate if rim.mean() > 127 else cv2.erode)(strip, np.ones((size, size), np.uint8))


class Reader:
    @cached_property
    def finder(self):
        return models.session("text_lines")

    def __init__(self):
        self._lang, self._model, self._letters = None, None, []

    def _use(self, lang: str) -> None:
        name = MODEL[lang]
        if self._lang != name:
            self._model, self._lang = models.session(name), name
            self._letters = ["", *models.path(f"{name}_letters").read_text(encoding="utf-8").rstrip("\n").split("\n"), " "]

    def find_lines(self, part: np.ndarray) -> list[tuple]:
        """Rectangles ((x, y), (long, thick), angle) around the lines, on this picture."""
        high, wide = part.shape[:2]
        long = max(high, wide) / min(high, wide) > 2
        scale = min(1.0, math.sqrt(0.75 * 960 ** 2 / (high * wide)) if long else 960 / max(high, wide))
        size = max(32, round(wide * scale / 32) * 32), max(32, round(high * scale / 32) * 32)
        data = _tensor(part, size, (0.485, 0.456, 0.406), (0.229, 0.224, 0.225), _kind(self.finder))
        chance = self.finder.run(None, {"x": data[None]})[0][0, 0].astype(np.float32)
        contours, _ = cv2.findContours((chance > 0.15).astype(np.uint8), cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        found, back = [], (wide / chance.shape[1], high / chance.shape[0])
        for contour in contours:
            area, around = cv2.contourArea(contour), cv2.arcLength(contour, True)
            if len(contour) < 4 or area <= 0:
                continue
            mask = np.zeros(chance.shape, np.uint8)
            cv2.drawContours(mask, [contour], -1, 1, -1)
            if chance[mask > 0].mean() < 0.25:
                continue
            (x, y), (w, h), angle = cv2.minAreaRect(contour)
            grow = 2 * area * 1.4 / around              # the model marks only the core of a line
            corners = cv2.boxPoints(((x, y), (w + grow, h + grow), angle)) * back
            (x, y), (w, h), angle = cv2.minAreaRect(corners.astype(np.float32))
            if min(w, h) >= 4:
                found.append(((x, y), (w, h), angle))
        return found

    def _straight(self, page: np.ndarray, line: tuple) -> np.ndarray:
        """The line as a flat strip that is read from left to right."""
        (x, y), (w, h), angle = line
        while angle > 45:                               # turn as little as possible
            angle, w, h = angle - 90, h, w
        while angle < -45:
            angle, w, h = angle + 90, h, w
        edge = 0.15 * min(w, h) + 1
        size = max(2, round(w + 2 * edge)), max(2, round(h + 2 * edge))
        turn = cv2.getRotationMatrix2D((x, y), angle if abs(angle) > 2 else 0, 1.0)
        turn[:, 2] += size[0] / 2 - x, size[1] / 2 - y
        strip = cv2.warpAffine(page, turn, size, flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        return np.ascontiguousarray(np.rot90(strip)) if h > w * 1.2 else strip

    def _letters_of(self, strips: list[np.ndarray]) -> list[tuple[str, float]]:
        found = []
        for strip in strips:                            # one at a time: together they need more memory and save little on the processor
            wide = max(16, min(2400, round(48 * strip.shape[1] / strip.shape[0])))
            data = _tensor(strip, (wide, 48), 0.5, 0.5, _kind(self._model))
            chances = self._model.run(None, {"x": data[None]})[0][0].astype(np.float32)
            best, sure = chances.argmax(axis=1), chances.max(axis=1)
            keep = (best > 0) & (best != np.concatenate([[0], best[:-1]]))
            text = "".join(self._letters[i] for i in best[keep] if i < len(self._letters))
            found.append((text.strip(), float(sure[keep].mean()) if keep.any() else 0.0))
        return found

    def read(self, page: np.ndarray, areas: list, lang: str) -> list[OcrText]:
        """What is written in each area. An area where nothing can be read gives an empty text."""
        self._use(lang)
        return [self._area(page, area.bbox, lang) for area in areas]

    def _area(self, page: np.ndarray, box: tuple, lang: str) -> OcrText:
        x0, y0 = max(0, box[0] - AROUND), max(0, box[1] - AROUND)
        part = page[y0:box[3] + AROUND, x0:box[2] + AROUND]
        lines = [((x + x0, y + y0), size, angle) for (x, y), size, angle in self.find_lines(part)]
        lines = [line for line in lines if box[0] <= line[0][0] <= box[2] and box[1] <= line[0][1] <= box[3]]
        if not lines:
            return OcrText("", 0.0, [], 0.0)
        flat = [cv2.boundingRect(cv2.boxPoints(line)) for line in lines]
        long = sum(w for _, _, w, _ in flat), sum(h for _, _, _, h in flat)
        upright = lang in ("ja", "zh", "ko") and long[1] > 1.15 * long[0]
        thick = [w if upright else h for _, _, w, h in flat]
        big = float(np.median(thick))
        if upright:                                     # small letters beside a column only say how it is pronounced
            lines, flat = zip(*[(line, f) for line, f, t in zip(lines, flat, thick) if t > 0.6 * max(thick)])
            order = sorted(range(len(lines)), key=lambda i: (-(flat[i][0] + flat[i][2] / 2), flat[i][1]))
        else:
            order = _rows(flat, big)
        strips = [self._straight(page, lines[i]) for i in order]
        read = self._letters_of([thinner(strip) for strip in strips] if lang == "ko" else strips)
        kept = [(text, sure, flat[i]) for (text, sure), i in zip(read, order) if text]
        if not kept:
            return OcrText("", 0.0, [], big)
        weight = sum(len(text) for text, _, _ in kept)
        return OcrText(join([text for text, _, _ in kept], lang), round(sum(sure * len(text) for text, sure, _ in kept) / weight, 3),
                       [(x, y, x + w, y + h) for _, _, (x, y, w, h) in kept], big)


def _rows(flat: list[tuple], big: float) -> list[int]:
    """From the top, and from left to right where parts share one line."""
    order, rows = sorted(range(len(flat)), key=lambda i: flat[i][1] + flat[i][3] / 2), []
    for i in order:
        middle = flat[i][1] + flat[i][3] / 2
        if rows and middle - rows[-1][0] < 0.5 * big:
            rows[-1][1].append(i)
        else:
            rows.append((middle, [i]))
    return [i for _, row in rows for i in sorted(row, key=lambda i: flat[i][0])]
