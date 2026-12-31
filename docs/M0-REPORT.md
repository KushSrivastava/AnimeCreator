# M0: is Blender good enough to be the main tier?

2026-12-31, this laptop: Intel i5-1235U, Iris Xe graphics, 8 GB of memory. Blender 5.3.1 in background mode (Vulkan).

**Answer: yes, I recommend Blender as the main tier and `render.py` as the fallback.** Blender is about twice as slow, but a three-minute film still takes about 21 minutes, and it can do what comics need most: bend hair and heads, move flames and smoke, and give impact frames clean colours.

## The clips

One shot description (`tests/m0/shots.yaml`) and one set of layers, rendered twice. 1920 x 1080, 24 frames a second, no sound yet.

| Film | File |
|---|---|
| Both next to each other | `out/m0/m0-side-by-side.mp4` |
| Blender only | `out/m0/m0-blender.mp4` |
| `render.py` only | `out/m0/m0-render-py.mp4` |

Single clips and contact sheets lie in `out/m0/1080p/`. Art: Pepper&Carrot episode 14 by David Revoy, CC BY 4.0. The art was cut, moved and animated for this test.

## Numbers

| Shot | Frames | Blender | Memory | `render.py` | Memory |
|---|---|---|---|---|---|
| Dialogue | 120 | 34.6 s, 0.289 s a frame | 1,959 MB | 18.4 s, 0.153 s a frame | 697 MB |
| Action | 96 | 29.6 s, 0.309 s a frame | 2,052 MB | 11.2 s, 0.116 s a frame | 666 MB |
| Wide scene | 120 | 34.5 s, 0.287 s a frame | 2,149 MB | 25.7 s, 0.214 s a frame | 664 MB |
| **All** | 336 | **98.7 s, 0.294 s a frame** | | **55.2 s, 0.164 s a frame** | |

No restarts. Times include starting the program. About 2.4 GB of memory was free at the start, so nothing else heavy can run beside Blender.

**A three-minute film (4,320 frames), calculated from these numbers, not measured:**

| Step | Blender | `render.py` |
|---|---|---|
| Frames | 21 min | 12 min |
| MP4 files | 2 min | included |
| Cutting layers, 20 to 31 s a shot, about 40 shots | 13 to 21 min | the same |

Voices, sound and the final edit come on top. M1 will measure them.

## What each tier can do

| | Blender | `render.py` |
|---|---|---|
| Depth while the camera moves | yes | yes, in the same places (tested) |
| Mouth, blink, breathing | yes | yes |
| Hair, cloth and tails that bend | yes | no |
| Head turns | yes, up to 8 degrees | no |
| Flames, smoke, steam that flow | yes | no |
| Smear on fast moves | yes | no |
| Glow around one lamp | yes | only a weak bloom over the whole picture |
| Impact frame | figure and speed lines in two colours | whole picture in black and white, busier |

## What I saw in the frames

I opened contact sheets of all shots and full-size frames of each one.

- **Dialogue:** clean edges, the teacher's mouth and head move, the pupil blinks, dust floats in the light. The best of the three.
- **Action:** held breath, black impact frame, flash, pull-out, heroes flying in. The timing reads well.
- **Wide:** real depth between sign, house and birds. Windows and the pot glow.

Mistakes I found this way and corrected: a cut edge visible in the picture, a white line under closed eyes, a grey patch in the impact frame, a sleeping cat outside the frame, a washed-out snow scene in `render.py`.

**Still not perfect:**

- Closed eyes are the open eye pressed together. In a close-up a faint straight line is visible on the skin for two or three frames.
- The background behind a removed figure is painted by a model. Seen closely it is softer than the original, and one or two brightness levels off at the edge.
- Mouths have three shapes. That is enough for anime timing, not for exact lip-reading.
- No walking, no turning around, no new poses. Neither tier can draw those from one picture.
- **I corrected the layers of these three shots by hand** (outlines in `tests/m0/art.yaml`). Doing it automatically is Task 17, and its results will be rougher. This is the biggest risk for M1.

## Two findings

**Shadows cost half the time.** EEVEE calculates shadows and bounced light even when nothing is lit. Without them the picture is identical (largest difference 0 of 255), a frame of 960 x 540 takes 0.17 s instead of 0.33 s and Blender needs 800 MB less.

**Grease Pencil still does not work here.** Tested again on Blender 5.3.1 in background mode:

| Graphics | Grease Pencil lines | The same lines as meshes |
|---|---|---|
| Vulkan | the whole frame is empty | correct |
| OpenGL | background correct, lines in a wrong, dark colour | correct |

Speed lines and all other strokes therefore stay meshes.

## Do it again

    .\.venv\Scripts\python.exe scripts\m0_art.py clean
    .\.venv\Scripts\python.exe scripts\m0_art.py layers
    .\.venv\Scripts\python.exe scripts\m0.py render
    .\.venv\Scripts\python.exe scripts\m0.py compare
