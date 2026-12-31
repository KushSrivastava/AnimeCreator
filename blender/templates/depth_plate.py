"""A background bent by a depth map, so that a camera move shows space inside one picture.

params["depth_map"] = {"layer": "plate", "png": "...", "near": -0.1, "far": 0.6}    white in the map is near
"""
import numpy as np

from common import MARGIN, pixels
from templates import parallax

COLUMNS = 160


def build(scene, job, common) -> None:
    wish = job["params"]["depth_map"]
    layer = next(layer for layer in job["layers"] if layer["id"] == wish["layer"])
    rest = {**job, "layers": [other for other in job["layers"] if other is not layer]}

    x0, y0, x1, y1 = layer["box"]
    rows = max(2, round(COLUMNS * (y1 - y0) / (x1 - x0)))
    near = pixels(wish["png"])[..., 0]
    u, v = np.meshgrid(np.linspace(-MARGIN, 1 + MARGIN, COLUMNS + 1), np.linspace(-MARGIN, 1 + MARGIN, rows + 1))
    column = np.clip(u * (near.shape[1] - 1), 0, near.shape[1] - 1)
    row = np.clip(v * (near.shape[0] - 1), 0, near.shape[0] - 1)
    depths = wish["far"] + (wish["near"] - wish["far"]) * _smooth(near, row.ravel(), column.ravel())
    common.picture({**layer, "depth": wish["far"]}, depths, COLUMNS, rows)
    parallax.build(scene, rest, common)


def _smooth(image: np.ndarray, row: np.ndarray, column: np.ndarray) -> np.ndarray:
    r, c = np.floor(row).astype(int), np.floor(column).astype(int)
    r1, c1 = np.minimum(r + 1, image.shape[0] - 1), np.minimum(c + 1, image.shape[1] - 1)
    a, b = row - r, column - c
    return (image[r, c] * (1 - b) + image[r, c1] * b) * (1 - a) + (image[r1, c] * (1 - b) + image[r1, c1] * b) * a
