"""Runs on Kaggle, not on this laptop: a picture and a sentence become a short clip without sound. One file, because Kaggle takes one.

Not tested on real hardware yet. The numbers for memory and time come with the first run in the user's account.
"""
import json
import subprocess
import sys
from pathlib import Path

RATE, MOST = 24, 121                                    # the model makes 24 frames a second and learned on 121 of them
WIDE, HIGH = 1280, 704


def frames(seconds: float) -> int:
    """The model wants a multiple of four, plus one, and a little more than is needed."""
    return min(MOST, 4 * -(-int(round(seconds * RATE)) // 4) + 1)


def main() -> None:
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "-U", "diffusers", "transformers", "accelerate", "ftfy", "imageio-ffmpeg"])
    import torch
    from diffusers import AutoencoderKLWan, WanImageToVideoPipeline
    from diffusers.utils import export_to_video, load_image
    source = next(Path("/kaggle/input").rglob("batch.json"))
    batch, out = json.loads(source.read_text(encoding="utf-8")), Path("/kaggle/working")
    vae = AutoencoderKLWan.from_pretrained(batch["model"], subfolder="vae", torch_dtype=torch.float32)
    pipe = WanImageToVideoPipeline.from_pretrained(batch["model"], vae=vae, torch_dtype=torch.float16)
    pipe.enable_model_cpu_offload()
    pipe.vae.enable_tiling()
    for clip in batch["clips"]:                         # each clip is saved at once, so a run that stops loses only one
        size = (HIGH, WIDE) if clip["tall"] else (WIDE, HIGH)
        picture = load_image(str(source.parent / clip["picture"])).resize(size)
        made = pipe(image=picture, prompt=clip["prompt"], negative_prompt=batch["avoid"], width=size[0], height=size[1], num_frames=frames(clip["seconds"]),
                    num_inference_steps=batch["steps"], guidance_scale=5.0, generator=torch.Generator("cpu").manual_seed(clip["seed"])).frames[0]
        export_to_video(made, str(out / f"{clip['name']}.mp4"), fps=RATE)
        torch.cuda.empty_cache()


if __name__ == "__main__":
    main()
