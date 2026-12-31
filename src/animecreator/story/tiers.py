"""How hard a shot is, and which of the three renderers makes it. The scale is the difficulty rubric of the anime-director skill, 0 to 18."""
from animecreator.schema import Planned

HARDEST, LONGEST, ONE_IN = 11, 5.0, 6                   # limits for AI video


def _held(shot: Planned) -> bool:
    first, last = shot.camera[0], shot.camera[-1]
    return max(first.w, last.w) / min(first.w, last.w) < 1.06 and abs(first.x - last.x) + abs(first.y - last.y) < 0.06 * first.w


def _actors(shot: Planned) -> list[dict]:
    return [wish for name, wish in shot.params.get("cast", {}).items() if name != "plate" and not name.startswith("sfx_")]


def score(shot: Planned) -> int:
    """Action, people, camera, length, contact and continuity, each 0 to 3."""
    effects = {fx["type"] for fx in shot.params.get("fx", [])}
    actors, first, last = _actors(shot), shot.camera[0], shot.camera[-1]
    travels = any(abs(key.get("x", 0)) + abs(key.get("y", 0)) > 60 for wish in actors for key in wish.get("move", []))
    action = 3 if "impact" in effects else 2 if travels else 1 if actors else 0
    camera = 0 if _held(shot) else 2 if len(shot.camera) > 3 or abs(first.x - last.x) + abs(first.y - last.y) > 0.6 * first.w else 1
    length = 0 if shot.seconds <= 3 else 1 if shot.seconds <= 5 else 2 if shot.seconds <= 8 else 3
    contact = 3 if "impact" in effects else 1 if travels else 0
    return action + min(3, len(actors)) + camera + length + contact + (0 if shot.id.endswith("_1") else 1)


def choose(shot: Planned, state: dict) -> str:
    """`state`: kaggle (turned on), quota (clips left), keyframes (approved shot ids), shots and chosen (how many in the film), draft."""
    if state.get("draft"):
        return "C"
    room = (state.get("chosen", 0) + 1) * ONE_IN <= state.get("shots", 0)
    if (state.get("kaggle") and state.get("quota", 0) > 0 and room and shot.id in state.get("keyframes", ()) and shot.key and shot.seconds <= LONGEST and score(shot) <= HARDEST):
        return "A"
    return "C" if _held(shot) and not shot.params.get("cast") else "B"
