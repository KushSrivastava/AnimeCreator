"""Folds one background into a floor and a far wall, so that a camera move shows real space.

params["set3d"] = {"layer": "plate", "horizon": 300, "floor": 900, "wall": 520}      rows of the art
`floor` is the row where the floor meets the main plane, `wall` the row where the floor ends and the far wall begins.
The picture at rest does not change: each point is only pushed back along the camera's line of sight.
"""
import numpy as np

from common import MARGIN
from templates import parallax

COLUMNS = 48


def build(scene, job, common) -> None:
    wish = job["params"]["set3d"]
    layer = next(layer for layer in job["layers"] if layer["id"] == wish["layer"])
    x0, y0, x1, y1 = layer["box"]
    rows = max(24, round(COLUMNS * 2 * (y1 - y0) / (x1 - x0)))
    y = np.repeat(y0 + np.linspace(-MARGIN, 1 + MARGIN, rows + 1) * (y1 - y0), COLUMNS + 1)
    drop = wish["floor"] - wish["horizon"]                      # a floor gets farther as it nears the horizon: distance ~ 1 / height
    y = np.clip(y, wish["wall"], wish["floor"] + 0.25 * drop)
    depths = drop / (y - wish["horizon"]) - 1
    common.picture({**layer, "depth": float(depths.max())}, depths, COLUMNS, rows)
    parallax.build(scene, {**job, "layers": [other for other in job["layers"] if other is not layer]}, common)
