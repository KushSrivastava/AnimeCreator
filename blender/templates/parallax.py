"""Layers at different depths in front of a real camera."""


def build(scene, job, common) -> None:
    moving = job["params"].get("cast", {})              # the cutout template draws these
    for layer in job["layers"]:
        if layer["id"] not in moving:
            common.picture(layer)
