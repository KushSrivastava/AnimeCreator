"""Where a panel lies on the picture that is animated: cut to the drawing, not too large, and with a little more room if it is very flat."""
from dataclasses import dataclass

from animecreator.schema import PanelNote

ASPECT = 16 / 9
LONGEST = 2600                                          # pixels. More only looks rough when it is shown at 1920
FRAME = 0.0018                                          # of the panel's longer side: its drawn frame line stays out
ROOM, MOST, MOST_TALL = 1500, 0.12, 0.25                # the longer side of the view wants this many pixels; a side of the picture grows by this part at most, and by more for a tall film


@dataclass(frozen=True)
class Canvas:
    crop: tuple[int, int, int, int]                     # on the page
    scale: float
    pad: tuple[int, int, int, int]                      # painted on: left, top, right, bottom
    panel: tuple[int, int, int, int]

    @property
    def width(self) -> int:
        return round((self.crop[2] - self.crop[0]) * self.scale) + self.pad[0] + self.pad[2]

    @property
    def height(self) -> int:
        return round((self.crop[3] - self.crop[1]) * self.scale) + self.pad[1] + self.pad[3]

    def from_page(self, x: float, y: float) -> list[float]:
        return [round((x - self.crop[0]) * self.scale + self.pad[0], 1), round((y - self.crop[1]) * self.scale + self.pad[1], 1)]

    def point(self, x: float, y: float) -> list[float]:
        """From thousandths of the panel."""
        x0, y0, x1, y1 = self.panel
        return self.from_page(x0 + x * (x1 - x0) / 1000, y0 + y * (y1 - y0) / 1000)

    def size(self, w: float, h: float) -> tuple[float, float]:
        x0, y0, x1, y1 = self.panel
        return round(w * (x1 - x0) / 1000 * self.scale, 1), round(h * (y1 - y0) / 1000 * self.scale, 1)

    def box(self, box) -> list[int]:
        """A box in thousandths, kept inside the canvas."""
        (a, b), (c, d) = self.point(box[0], box[1]), self.point(box[2], box[3])
        return [max(0, int(a)), max(0, int(b)), min(self.width, round(c)), min(self.height, round(d))]


def of(panel: dict, note: PanelNote, aspect: float = ASPECT) -> Canvas:
    x0, y0, x1, y1 = panel["bbox"]
    if note.crop:
        a, b, c, d = (min(1000, max(0, v)) for v in note.crop)
        x0, y0, x1, y1 = round(x0 + a * (x1 - x0) / 1000), round(y0 + b * (y1 - y0) / 1000), round(x0 + c * (x1 - x0) / 1000), round(y0 + d * (y1 - y0) / 1000)
    line = max(2, round(FRAME * max(panel["bbox"][2] - panel["bbox"][0], panel["bbox"][3] - panel["bbox"][1])))
    x0, y0, x1, y1 = x0 + line, y0 + line, x1 - line, y1 - line
    scale = min(1.0, LONGEST / max(x1 - x0, y1 - y0))
    wide, high = round((x1 - x0) * scale), round((y1 - y0) * scale)
    pad = (0, 0, 0, 0)
    room = ROOM * min(1.0, aspect)
    if wide / high > aspect and high * aspect < room:
        more = int(min((room / aspect - high) / 2, (wide / aspect - high) / 2, (MOST if aspect > 1 else MOST_TALL) * high))
        pad = (0, more, 0, more)
    elif wide / high <= aspect and wide < room:
        more = int(min((room - wide) / 2, max(0, (high * aspect - wide) / 2), MOST * wide))
        pad = (more, 0, more, 0)
    return Canvas((x0, y0, x1, y1), scale, pad, tuple(panel["bbox"]))
