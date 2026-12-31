"""The M0 proof: three shots, each rendered by Blender (tier B) and by the anime-director renderer (tier C).

    .venv\\Scripts\\python.exe scripts\\m0.py draft  [shot ...]     1280 x 720, to look at
    .venv\\Scripts\\python.exe scripts\\m0.py render [shot ...]     1080p clips, with time and memory
    .venv\\Scripts\\python.exe scripts\\m0.py compare               both tiers side by side, and contact sheets

Add --tier b or --tier c for one tier. Results: out/m0
"""
import shutil
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
import yaml

from animecreator import ROOT, files
from animecreator.animate import blender, fallback
from animecreator.art import layers
from animecreator.schema import Shot, ShotArt

HERE, OUT = ROOT / "tests/m0", ROOT / "out/m0"
FFMPEG = ROOT / "tools/ffmpeg/bin/ffmpeg.exe"
TIERS = {"b": "blender", "c": "render-py"}


def shots() -> dict[str, tuple[Shot, ShotArt]]:
    plan = yaml.safe_load((HERE / "shots.yaml").read_text(encoding="utf-8"))
    return {name: (Shot(id=name, **here(wish, HERE / "build" / name)), layers.load(HERE / "build" / name)) for name, wish in plan.items()}


def here(value, folder: Path):
    """Names of pictures in the plan become full paths."""
    if isinstance(value, dict):
        return {key: here(part, folder) for key, part in value.items()}
    if isinstance(value, list):
        return [here(part, folder) for part in value]
    return str(folder / value) if isinstance(value, str) and value.endswith(".png") else value


def render(names: list[str], tiers: list[str], draft: bool) -> None:
    size, known = "draft" if draft else "1080p", {}
    numbers = OUT / f"numbers-{size}.json"
    for name in names:
        shot, art = shots()[name]
        for tier in tiers:
            clip = OUT / size / f"{name}-{TIERS[tier]}.mp4"
            if tier == "b":
                frames = OUT / size / f"{name}-frames"
                result = blender.render(blender.plan(shot, art, draft), frames)
                if result.drawn or not clip.exists():
                    blender.clip(frames, clip, 24)
            else:
                result = fallback.render(shot, art, clip, draft)
            known = files.read_json(numbers) if numbers.exists() else {}
            if result.drawn == result.frames or tier == "b" and result.drawn > result.frames / 4:      # not a render that only went on
                known[f"{name}-{TIERS[tier]}"] = result.model_dump()
                files.write_json(numbers, known)
            print(f"{name} {TIERS[tier]:9} {result.frames} frames, {result.drawn} drawn, {result.seconds:.1f} s, "
                  f"{result.seconds_per_frame:.3f} s a frame, {result.peak_mb:.0f} MB, {result.restarts} restarts", flush=True)
            sheet(clip, clip.with_suffix(".jpg"))


def pictures(clip: Path, count: int = 12, width: int = 640) -> list[np.ndarray]:
    video = cv2.VideoCapture(str(clip))
    total, result = int(video.get(cv2.CAP_PROP_FRAME_COUNT)), []
    for number in np.linspace(0, total - 1, count).round().astype(int):
        video.set(cv2.CAP_PROP_POS_FRAMES, int(number))
        ok, picture = video.read()
        picture = cv2.resize(picture, (width, round(width * picture.shape[0] / picture.shape[1])), interpolation=cv2.INTER_AREA)
        cv2.putText(picture, f"{number / 24:.2f}", (8, 24), 0, 0.7, (0, 0, 0), 4, cv2.LINE_AA)
        cv2.putText(picture, f"{number / 24:.2f}", (8, 24), 0, 0.7, (255, 255, 255), 2, cv2.LINE_AA)
        result.append(picture)
    return result


def sheet(clip: Path, out: Path) -> None:
    tiles = pictures(clip)
    out.write_bytes(cv2.imencode(".jpg", np.vstack([np.hstack(tiles[i:i + 3]) for i in range(0, 12, 3)]))[1].tobytes())


def compare() -> None:
    """Left Blender, right render.py. All three shots, one after another."""
    folder, parts = OUT / "1080p", []
    for name in shots():
        part = folder / f"{name}-side.mp4"
        words = [f"[{i}:v]scale=960:540,drawtext=fontfile='C\\:/Windows/Fonts/arialbd.ttf':text='{text}':x=16:y=16:fontsize=22:fontcolor=white:"
                 f"borderw=2:bordercolor=black[v{i}]" for i, text in enumerate(("Tier B  Blender", "Tier C  render.py"))]
        subprocess.run([str(FFMPEG), "-y", "-v", "error", "-i", str(folder / f"{name}-blender.mp4"), "-i", str(folder / f"{name}-render-py.mp4"),
                        "-filter_complex", ";".join([*words, "[v0][v1]hstack"]), "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", str(part)], check=True)
        parts.append(part)
    for name, clips in [("side-by-side", parts), *[(tier, [folder / f"{name}-{tier}.mp4" for name in shots()]) for tier in TIERS.values()]]:
        listing = folder / "list.txt"
        listing.write_text("".join(f"file '{clip.as_posix()}'\n" for clip in clips), encoding="utf-8")
        subprocess.run([str(FFMPEG), "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy",
                        "-movflags", "+faststart", str(OUT / f"m0-{name}.mp4")], check=True)
        listing.unlink()
    for part in parts:
        part.unlink()
    print(*[f"{path.name}  {path.stat().st_size / 1e6:.1f} MB" for path in sorted(OUT.glob("*.mp4"))], sep="\n")


if __name__ == "__main__":
    words = sys.argv[1:]
    tiers = ["b", "c"]
    if "--tier" in words:
        at = words.index("--tier")
        tiers = [words[at + 1]]
        del words[at:at + 2]
    OUT.mkdir(parents=True, exist_ok=True)
    if words[0] == "compare":
        compare()
    elif words[0] in ("draft", "render"):
        render(words[1:] or list(shots()), tiers, words[0] == "draft")
    else:
        sys.exit(__doc__)
    if shutil.disk_usage(ROOT).free < 5e9:
        print("Less than 5 GB of disk space is left.")
