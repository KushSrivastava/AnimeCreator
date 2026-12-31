"""One picture with frames of every shot, to look over the whole film at a glance."""
import subprocess
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from animecreator import images, screen, stages, timeline
from animecreator.animate import stage as animate
from animecreator.animate.clips import BIN
from animecreator.errors import AppError

WIDTH, HEIGHT, LABEL, COLUMNS = 400, 225, 44, 2         # one frame, the words above it, and shots beside each other
PARTS = (0.08, 0.5, 0.94)                               # when in a shot


def frames(film: Path, numbers: list[int], width: int = WIDTH, height: int = HEIGHT) -> list[np.ndarray]:
    """Some frames of a film, read in one go."""
    wanted = sorted(set(numbers))
    choose = "+".join(f"eq(n\\,{number})" for number in wanted)
    done = subprocess.run([str(BIN / "ffmpeg.exe"), "-v", "error", "-i", str(film), "-/filter:v", "pipe:0", "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                          input=f"select='{choose}',scale={width}:{height}:in_color_matrix=bt709:flags=area".encode(), capture_output=True)
    found = np.frombuffer(done.stdout, np.uint8)
    if done.returncode or found.size != len(wanted) * width * height * 3:
        raise AppError("film_broken", f"Frames of {film.name} could not be read: {done.stderr.decode(errors='replace').strip()[-200:]}", "Run the edit step again.", retry=True)
    by_number = dict(zip(wanted, found.reshape(-1, height, width, 3)))
    return [by_number[number] for number in numbers]


def sheet(project, film: Path, out: Path) -> Path:
    times, made = timeline.of(project), animate.made(project)
    lines = {line["id"]: line for line in stages.effective(project, "script")["lines"]}
    numbers = [times.starts[shot.id] + min(round(shot.seconds * timeline.FPS) - 1, int(part * shot.seconds * timeline.FPS)) for shot in times.shots for part in PARTS]
    width, height = (WIDTH, HEIGHT) if screen.of(project) is screen.WIDE else (HEIGHT, WIDTH)
    pictures = frames(film, numbers, width, height)
    wide, rows = len(PARTS) * width + 16, -(-len(times.shots) // COLUMNS)
    whole = Image.new("RGB", (COLUMNS * wide, rows * (height + LABEL)), "#16161a")
    draw, font = ImageDraw.Draw(whole), ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", 15)
    for number, shot in enumerate(times.shots):
        x, y = number % COLUMNS * wide, number // COLUMNS * (height + LABEL)
        start, tier = times.starts[shot.id] / timeline.FPS, made.get(shot.id, {}).get("tier", "?")
        said = " / ".join(f"{lines[line.id]['speaker']}: {lines[line.id]['text_en']}" for line in shot.lines if line.id in lines)
        draw.text((x + 4, y + 3), f"{shot.number}  {shot.id}  {int(start // 60)}:{start % 60:04.1f}  {shot.seconds:.1f} s  tier {tier}  {shot.size}", font=font, fill="#ffffff")
        draw.text((x + 4, y + 22), said[:wide // 8], font=font, fill="#b8c4ff")
        for i in range(len(PARTS)):
            picture = pictures[number * len(PARTS) + i]
            whole.paste(Image.fromarray(cv2.cvtColor(picture, cv2.COLOR_BGR2RGB)), (x + i * width, y + LABEL))
    return images.write(out, cv2.cvtColor(np.array(whole), cv2.COLOR_RGB2BGR), quality=88)
