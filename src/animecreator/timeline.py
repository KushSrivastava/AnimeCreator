"""When everything happens in the film. Picture and sound both read their times here, so they cannot drift apart. All in frames."""
from dataclasses import dataclass

from animecreator import stages
from animecreator.schema import Planned

FPS = 24


@dataclass(frozen=True)
class Times:
    shots: list[Planned]
    starts: dict[str, int]                              # shot id -> its first frame
    card: int                                           # frames of the end card

    @property
    def frames(self) -> int:
        return sum(round(shot.seconds * FPS) for shot in self.shots) + self.card

    @property
    def seconds(self) -> float:
        return self.frames / FPS

    def lines(self) -> list[tuple[str, float]]:
        """(line id, seconds from the start of the film). A line that goes on in the next shot is listed once."""
        return [(line.id, self.starts[shot.id] / FPS + line.at) for shot in self.shots for line in shot.lines if line.at >= 0]


def of(project) -> Times:
    shots, starts, at = [Planned(**shot) for shot in stages.effective(project, "shots")["shots"]], {}, 0
    for shot in shots:
        starts[shot.id] = at
        at += round(shot.seconds * FPS)
    return Times(shots, starts, round(project.settings.get("end_card", 0) * FPS))
