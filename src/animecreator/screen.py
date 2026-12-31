"""The form of the film: wide, or tall for the phone. Everything that depends on it asks here."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Screen:
    """All in pixels of the finished film."""
    width: int
    height: int
    letters: int                                        # in a line of a subtitle
    font: int
    side: int                                           # free beside a subtitle, below it, and above one at the top
    below: int
    above: int

    @property
    def aspect(self) -> float:
        return self.width / self.height

    def sized(self, draft: bool) -> tuple[int, int]:
        return (self.width * 2 // 3, self.height * 2 // 3) if draft else (self.width, self.height)


WIDE = Screen(1920, 1080, 42, 56, 160, 58, 58)
TALL = Screen(1080, 1920, 26, 62, 80, 410, 230)         # phone apps lay their buttons over the lowest fifth


def of(project) -> Screen:
    return TALL if project.settings.get("aspect") == "9:16" else WIDE


def size(project) -> tuple[int, int]:
    return of(project).sized(bool(project.settings.get("draft")))
