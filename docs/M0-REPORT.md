# M0: is Blender good enough to be the main tier?

2026-12-31, this laptop: Intel i5-1235U, Iris Xe graphics, 8 GB of memory. Blender 5.3.1 in background mode (Vulkan).

**Answer: yes, I recommend Blender as the main tier and `render.py` as the fallback.** Blender is about twice as slow, but the frames of a three-minute film still take only about 21 minutes, and it can do what comics need most: bend hair and heads, move flames and smoke, and give impact frames clean colours. Sharpness and colours are not a reason to choose it: there both are equal.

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
| Dialogue | 120 | 36.3 s, 0.303 s a frame | 1,982 MB | 17.4 s, 0.145 s a frame | 696 MB |
| Action | 96 | 27.6 s, 0.288 s a frame | 2,150 MB | 9.7 s, 0.101 s a frame | 682 MB |
| Wide scene | 120 | 34.3 s, 0.286 s a frame | 1,889 MB | 22.9 s, 0.191 s a frame | 673 MB |
| **All** | 336 | **98.3 s, 0.292 s a frame** | | **50.0 s, 0.149 s a frame** | |

No restarts. Times include starting the program. About 2.4 GB of memory was free at the start, so nothing else heavy can run beside Blender.

**A three-minute film (4,320 frames), calculated from these numbers, not measured:**

| Step | Blender | `render.py` |
|---|---|---|
| Frames | 21 min | 11 min |
| MP4 files | 2 min | included |
| Cutting layers, 20 to 31 s a shot, about 40 shots | 13 to 21 min | the same |

Voices, sound and the final edit come on top. M1 will measure them.

## What each tier can do

| | Blender | `render.py` |
|---|---|---|
| Depth between layers while the camera moves | yes | yes, in the same places (tested) |
| Depth inside one picture, such as ground that comes towards you | yes | no: the ground moves as one flat picture, up to about 100 pixels away from its place in Blender (wide scene) |
| Sharpness, brightness and colours of the art | the same | the same, after two corrections (see below) |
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

Mistakes I found this way and corrected: a cut edge visible in the picture, a white line under closed eyes, a grey patch in the impact frame, a sleeping cat outside the frame, a washed-out snow scene in `render.py`, a seam beside the dragon's jaw.

**Two corrections in favour of `render.py`.** Its first clips were softer and darker than Blender's. Both came from my code, not from the renderer: it got pictures that were too wide and made them smaller, and I had set the dark corners about three times too strong. The clips you see now are without both mistakes.

## What the independent review found

A fresh AI reviewer, started without my notes from the work, checked the code against `SPEC.md`. Verdict: "yes with fixes". It found eleven points. Ten are corrected, each with a test that failed first:

- If the app was closed by force, `render.py` and FFmpeg went on working and could spoil the next clip.
- Two renders of the same shot could mix their frames.
- A chain of flashes could get past the limit of three a second.
- A virus scanner that held a file for a moment ended the whole shot.
- A stage that was stopped halfway counted as finished.
- A clip with missing or old frames counted as good.
- The first version of this report judged `render.py` wrongly.
- The cut edges of figures became visible in a strong shake or a wide pull-out.
- `setup.ps1` did not recover from a stopped copy.
- A sleeping laptop looked like a program that hangs.

One smaller point is open: very large scans look rough when they are shown whole (tested with 4,800 pixels shown at 1,920). M1 will make them smaller before they are animated.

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
