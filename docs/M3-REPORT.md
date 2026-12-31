# Milestone 3: AI motion on Kaggle

**State on 2027-01-01: the app's side is built and tested against a stand-in for Kaggle's program. No real clip was made.** That needs a Kaggle account with a verified phone, and only you can create it. So there are no numbers here for time, memory, quality or quota, and the question of Task 28, "is it worth it?", is still open.

## What is built

- `src/animecreator/animate/kaggle.py`: sends pictures, waits, fetches clips, counts hours. `kaggle/kernel.py`: the notebook that runs there.
- Three switches must all be on: `enabled` in `config/kaggle.toml`, and `kaggle` and `share_pages` in the project. Otherwise nothing is sent, and Blender makes the shot.
- A shot goes there only if you gave it tier A (review page, or `edits/shots.json`), it is at most 5 seconds long, it is not too hard, and at most one shot in six does.
- What is sent: the first view of the shot as a picture, and a sentence about what moves. Not the title, no names, no file names. A sentence that still holds a name is refused.
- Notebook and dataset are private. The app refuses anything else before it sends something.
- The sound of a clip is thrown away. The clip is brought to the size, rate and exact length of the film.
- A run that stops halfway keeps its clips. Only the rest is asked for again, once. After that Blender makes the shot, and the report says so.
- The last tenth of the week's hours is never used. Kaggle's program has no command for the quota, so the app counts its own hours only. What you use in the browser it does not know.

## What only you can do

1. Create an account on kaggle.com and verify the phone number. Without it a notebook gets neither a graphics card nor the internet.
2. Install Kaggle's program and sign in as its page says. The key stays where that program keeps it. AnimeCreator never reads it.
3. In `config/kaggle.toml` set `enabled = true` and your user name. Correct `hours_a_week` if your account page says another number.
4. In the project's `project.json` set `"kaggle": true` and `"share_pages": true`, and give **one** short shot tier A.

## What to look at after the first clip

| Question | Why |
|---|---|
| Does it fit into the memory of a T4 (16 GB)? | One user report names up to 26 GB while the picture is decoded. The notebook keeps parts in normal memory and decodes in tiles, but this is untested |
| How many minutes for one clip? | `minutes_a_clip` is a guess until then |
| Do face and clothes stay the same? | A video model draws every picture anew, so the art is not the comic's any more |
| Is it better than Blender's shot? | If not, tier A stays off |

Only Wan 2.2 5B (Apache-2.0) is prepared. AnimeGen-I2V, the second model of the plan, needs a dataset of about 25 GB in your account and is not prepared.

Sources: [Kaggle's program, kernels](https://github.com/Kaggle/kaggle-api/blob/main/docs/kernels.md), [its metadata](https://github.com/Kaggle/kaggle-api/blob/main/docs/kernels_metadata.md), [datasets](https://github.com/Kaggle/kaggle-api/blob/main/docs/datasets.md), [the model](https://huggingface.co/Wan-AI/Wan2.2-TI2V-5B-Diffusers), [memory report](https://github.com/huggingface/diffusers/issues/12097).
