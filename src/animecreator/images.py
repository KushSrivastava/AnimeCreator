"""Reading and writing pictures in folders with any name. OpenCV's own functions fail outside plain English paths. Colours are BGR."""
from pathlib import Path

import cv2
import numpy as np

from animecreator.errors import AppError


def read(path: Path, flags: int = cv2.IMREAD_COLOR) -> np.ndarray:
    picture = cv2.imdecode(np.fromfile(path, np.uint8), flags) if Path(path).stat().st_size else None
    if picture is None:
        raise AppError("picture_broken", f"{Path(path).name} is not a readable picture.", "Run the step that made it again.")
    return picture


def write(path: Path, picture: np.ndarray, quality: int = 92) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    options = [cv2.IMWRITE_JPEG_QUALITY, quality] if path.suffix == ".jpg" else [cv2.IMWRITE_PNG_COMPRESSION, 1]
    cv2.imencode(path.suffix, picture, options)[1].tofile(path)
    return path


def fit(picture: np.ndarray, longest: int) -> np.ndarray:
    """Smaller, so that no side is longer than this. Never larger."""
    scale = longest / max(picture.shape[:2])
    return picture if scale >= 1 else cv2.resize(picture, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)


def soft(low: float, high: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - low) / (high - low), 0, 1)
    return t * t * (3 - 2 * t)


def disc(radius: int) -> np.ndarray:
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * radius + 1, 2 * radius + 1))
