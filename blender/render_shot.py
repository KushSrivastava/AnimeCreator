"""Renders one shot. Started by the app, once for each shot:

    blender --background --factory-startup --gpu-backend vulkan --python-exit-code 1 --python render_shot.py -- job.json folder

Finished frames in the folder are kept. Each frame is written under another name first, so a crash never leaves half of one.
"""
import importlib
import importlib.util
import json
import os
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

import bpy  # noqa: E402

from common import Common  # noqa: E402


def template(name: str):
    if not name.endswith(".py"):
        return importlib.import_module(f"templates.{name}")
    spec = importlib.util.spec_from_file_location("own_template", name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def prepare(job: dict):
    for thing in list(bpy.data.objects):
        bpy.data.objects.remove(thing)
    scene = bpy.context.scene
    scene.world = None
    render = scene.render
    render.engine = "BLENDER_EEVEE"
    render.resolution_x, render.resolution_y, render.resolution_percentage = job["width"], job["height"], 100
    render.fps, render.use_persistent_data = job["fps"], True
    render.use_compositing = render.use_sequencer = render.film_transparent = False
    render.dither_intensity = 0
    render.filter_size = 0.0                            # one point for each pixel: ink lines stay as sharp as they are drawn
    render.image_settings.file_format, render.image_settings.color_mode = "PNG", "RGB"
    render.image_settings.color_depth, render.image_settings.compression = "8", 0
    scene.eevee.taa_render_samples = job["samples"]
    # Nothing here is lit. Left on, these take most of the time and 800 MB for the same picture.
    scene.eevee.use_shadows = scene.eevee.use_fast_gi = scene.eevee.use_raytracing = False
    scene.eevee.shadow_pool_size = scene.eevee.gi_irradiance_pool_size = "16"
    scene.eevee.gi_cubemap_resolution = "128"
    scene.display_settings.display_device = "sRGB"
    scene.view_settings.view_transform, scene.view_settings.look = "Standard", "None"
    scene.view_settings.exposure, scene.view_settings.gamma = 0, 1
    return scene


def swap(fresh: Path, target: Path) -> None:
    """A virus scanner can hold a fresh file for a moment, so try for two seconds."""
    for attempt in range(20):
        try:
            return os.replace(fresh, target)
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.1)


def main(job_file: str, folder: str) -> None:
    job, out = json.loads(Path(job_file).read_text(encoding="utf-8")), Path(folder)
    scene = prepare(job)
    common = Common(scene, job)
    params = job["params"]
    for name in [job["template"], *(["cutout"] if params.get("cast") else []), *(["weather", "light", "fx"] if params.get("fx") else [])]:
        template(name).build(scene, job, common)

    drawn = {}                                          # numbers of a frame -> the file that shows them
    for frame in range(job["frames"]):
        target, numbers = out / f"{frame + 1:05}.png", common.numbers(frame)
        key = repr(numbers)
        if not target.exists():
            fresh = out / "fresh.png"
            if key in drawn:
                shutil.copyfile(drawn[key], fresh)
                kind = "copied"
            else:
                common.show(numbers)
                scene.render.filepath = str(fresh).replace("{", "{{").replace("}", "}}")       # Blender reads {} as a formula
                bpy.ops.render.render(write_still=True)
                kind = "drawn"
            swap(fresh, target)
            print(f"\nAC_FRAME {frame + 1} {kind}", flush=True)
        drawn[key] = target


if __name__ == "__main__":
    main(*sys.argv[sys.argv.index("--") + 1:])
