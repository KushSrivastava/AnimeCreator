"""Small pictures and measurements for the render tests."""
from pathlib import Path

import cv2
import numpy as np

from animecreator.schema import BlenderJob, CameraKey, Layer

W, H = 320, 180


def save(path: Path, rgba: np.ndarray) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    code = cv2.COLOR_RGBA2BGRA if rgba.shape[2] == 4 else cv2.COLOR_RGB2BGR
    ok, data = cv2.imencode(".png", cv2.cvtColor(rgba, code))
    path.write_bytes(data.tobytes())            # cv2.imwrite cannot write to folders with Japanese names
    return path


def load(path: Path) -> np.ndarray:
    return cv2.cvtColor(cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)


def frame(folder: Path, number: int) -> np.ndarray:
    return load(folder / f"{number:05}.png").astype(int)


def landscape(w: int = W, h: int = H, seed: int = 1) -> np.ndarray:
    """Smooth shades with some hard ink lines, never near black."""
    rng = np.random.default_rng(seed)
    soft = cv2.resize(rng.integers(90, 235, (5, 8, 3), np.uint8), (w, h), interpolation=cv2.INTER_CUBIC)
    for _ in range(12):
        a, b = rng.integers(0, (w, h), (2, 2)).tolist()
        cv2.line(soft, a, b, (60, 60, 70), 2)
    return np.clip(soft, 55, 245)


def sticker(w: int, h: int, colour, soft: float = 0.0) -> np.ndarray:
    """A filled ellipse on a clear picture. The clear pixels are black, as cut-outs often have them."""
    alpha = np.zeros((h, w), np.uint8)
    cv2.ellipse(alpha, (w // 2, h // 2), (w // 2 - 3, h // 2 - 3), 0, 0, 360, 255, -1, cv2.LINE_AA)
    if soft:
        alpha = cv2.GaussianBlur(alpha, (0, 0), soft)
    picture = np.zeros((h, w, 4), np.uint8)
    picture[..., 3] = alpha
    picture[alpha > 0, :3] = colour
    return picture


def job(layers: list[Layer], camera=None, **options) -> BlenderJob:
    options = {"shot": "T1", "width": W, "height": H, "frames": 1, "samples": 1, "art": (W, H), **options}
    camera = camera or [CameraKey(x=options["art"][0] / 2, y=options["art"][1] / 2, w=options["art"][0])]
    return BlenderJob(layers=layers, camera=camera, **options)


def plate(folder: Path, picture: np.ndarray, id: str = "plate", depth: float = 0.0) -> Layer:
    return Layer(id=id, png=save(folder / f"{id}.png", picture), depth=depth, box=(0, 0, picture.shape[1], picture.shape[0]))


def centre(picture: np.ndarray, colour, near: int = 60) -> tuple[float, float]:
    """The middle of everything that has this colour."""
    ys, xs = np.nonzero(np.abs(picture - np.array(colour)).max(axis=2) < near)
    assert len(xs), f"nothing has the colour {colour}"
    return xs.mean(), ys.mean()
