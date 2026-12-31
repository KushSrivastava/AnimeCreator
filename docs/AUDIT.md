# Repository audit

Checked on 31 December 2026. Repositories were read, not run. Decisions are **run** (as a separate program), **copy code** (with its notice), **adopt idea** (we write our own) or **ignore**.

## 1. What the audit changes in the design

| Your brief said | What I found | What the plan does |
|---|---|---|
| Card pictures raised speaker attribution from 38% to 94% | The test changed the model, the amount of context and the pictures all at once. It used 48 panels of one series, labelled by an assistant. The direction is believable; the number is not proof for cards alone | Keep cards and whole-chapter reading. Measure our own accuracy on our test pages |
| `manga-anim` is the closest product | It is a Rust program. It has no layers, no inpainting, no cut-outs and no translation, and its page reader needs Magi v2 (research only) | Take its review page and project ideas. Nothing else |
| Reuse `comic-translate` detection, OCR and inpainting | Its default inpainter (AOT) and its reading-order function match GPL-3.0 projects. The rest is clean Apache-2.0 and works without PyTorch | Copy the clean files. Use LaMa for inpainting. Write our own reading order |
| Grease Pencil for drawn effects | In Blender 5.3.1 on this laptop, a Grease Pencil object ruins the **whole** rendered frame in background mode, with both graphics backends and all four settings I tried. Plain meshes render perfectly | Speed lines, impact frames and ink strokes are built from meshes. `doctor` retests Grease Pencil, so we notice if an update fixes it |
| Blender MCP calls stop after 300 s, or 120 s | The numbers are right. At 300 s only the *waiting* stops: Blender keeps working. At 120 s the background Blender is killed | Keep every MCP call short. Final renders never use MCP |
| EEVEE speed is unknown | About 5 s a frame at 1080p with default settings, under 1 s with the settings in section 4 | Those settings become fixed defaults |
| Gemini free tier, then OpenRouter | Google no longer publishes the daily limit for the normal Gemini models; it is shown only inside your account. OpenRouter has 5 free models that accept pictures today | The app has its own daily limit and stops cleanly. The limit is a setting |

## 2. Studied in depth

| Repository | Code licence | Decision | Reason |
|---|---|---|---|
| [SolvAI/MangAnime](https://github.com/SolvAI/MangAnime) | MIT | **Copy code** (few files) and **adopt idea** | Copy `src/eval/video_metrics.py` (black, frozen, silent and broken clips, on the CPU) and small helpers for JSON repair, coverage and speakable text. Adopt: read the chapter → write a screenplay → plan shots. Its prompts are written for one series, its cards come from a fan wiki, and it never mixes the sound effects it plans |
| [maxgfr/manga-anim](https://github.com/maxgfr/manga-anim) | MIT | **Copy code** (one page) and **adopt idea** | `reader/index.html` (290 lines) is a good start for the review page. Lessons: keep my corrections in a separate file, give panels stable ids, and mark later stages as out of date. Needs Apple Silicon, so it cannot run here |
| [ogkalu2/comic-translate](https://github.com/ogkalu2/comic-translate) | Apache-2.0, except two parts that match GPL-3.0 code | **Copy code** (listed files only) | Detector, text lines, PP-OCR, lettering masks, "fill a plain bubble with its own colour", LaMa patches. **Not copied:** AOT inpainting, `sort_blk_list`, `visualize_textblocks`, Pororo, all Qt and PyTorch parts |
| [nexu-io/opentv](https://github.com/nexu-io/opentv) | Apache-2.0 | **Adopt idea**, plus **copy code** for one function | The five skills are short and mostly name paid models. Useful: three fixed visual marks per character, one start and one end pose per action, an "end state" and a "preserve" list in motion prompts. `shared/image-expand.ts` pastes the original pixels back after a picture is extended, which is exactly our "never redraw" rule |
| [OpenMontageInc/OpenMontage](https://github.com/OpenMontageInc/OpenMontage) | AGPL-3.0 (one folder is CC BY-NC-SA) | **Adopt idea** | Stage files with success checks, saved checkpoints, and a budget gate. Its own gate is weak: a tool with no price counts as free. Ours blocks anything without a known zero price. Its character animation code is only a placeholder |
| [lab/blender_mcp](https://projects.blender.org/lab/blender_mcp) | GPL-3.0-or-later | **Run** (development only) | Already installed in your Blender 5.3 (add-on 1.0.3) and already registered in this session. Generated code is **not** sandboxed and nothing is saved first. Videos and images made with it are yours |

## 3. Confirmed quickly

| Repository | Code licence | Decision | Reason |
|---|---|---|---|
| [k2-fsa/OmniVoice](https://github.com/k2-fsa/OmniVoice) | Apache-2.0; **weights CC BY-NC** | Ignore | The non-commercial line appears only in the text of the model card. An automatic licence check would miss it |
| [lyogavin/airllm](https://github.com/lyogavin/airllm) | Apache-2.0 | Ignore | It can use a processor, but it reads the model from disk again and again, so it is far too slow here |
| [Nutlope/hallmark](https://github.com/Nutlope/hallmark) | MIT | Ignore | Web design skill |
| [DeusData/codebase-memory-mcp](https://github.com/DeusData/codebase-memory-mcp) | MIT | Ignore for now | Useful only in large codebases |
| [msitarzewski/agency-agents](https://github.com/msitarzewski/agency-agents) | MIT | Ignore | Role prompts, no pipeline code |
| [FFmpeg/FFmpeg](https://github.com/FFmpeg/FFmpeg) | LGPL-2.1+, or GPL with x264 | **Run** | Separate program. We never ship `ffmpeg.exe` in the repository |
| [heygen-com/hyperframes](https://github.com/heygen-com/hyperframes) | Apache-2.0 | Ignore | Its 19 sound effects come from Pixabay. They may be used inside a video but not shipped as files, so we make our own sounds |
| [neuregex/freefield](https://github.com/neuregex/freefield) | MIT; models are not | **Adopt idea** | `inpaint` loads gated FLUX weights and `sfx` loads gated Stable Audio weights. Both need 10 GB or more of graphics memory |
| [debpalash/VoiceStudio](https://github.com/debpalash/VoiceStudio) | AGPL-3.0 | **Adopt idea** | Its default voice model is non-commercial (OmniVoice) |
| [FlashML-org/FreeVideo](https://github.com/FlashML-org/FreeVideo) | Apache-2.0 | **Adopt idea** | Errors with a code, "can I retry" and a next step; status calls that wait |
| [PurpleDoubleD/locally-uncensored](https://github.com/PurpleDoubleD/locally-uncensored) | AGPL-3.0 | **Adopt idea** | Errors that say what to do next |
| [FujiwaraChoki/MoneyPrinter](https://github.com/FujiwaraChoki/MoneyPrinter) | MIT | **Adopt idea** | Small queue that can be cancelled. Its version needs Postgres in Docker |
| [iart-ai/motion-skills](https://github.com/iart-ai/motion-skills) | MIT | **Adopt idea** | Good numbers for camera moves and overshoot, nothing about anime timing. Those come from your skill |
| [pmndrs/postprocessing](https://github.com/pmndrs/postprocessing) | Zlib | **Adopt idea** | Glow and grain; done in Blender or FFmpeg |
| [synvia-corp/Open-Higgsfield](https://github.com/synvia-corp/Open-Higgsfield) | MIT | **Adopt idea** | A worker that takes one job, exits and gives its memory back |
| [remotion-dev/remotion](https://github.com/remotion-dev/remotion) | Own licence | Ignore | A second film engine |
| [Zulko/moviepy](https://github.com/Zulko/moviepy) | MIT | Ignore | A second film engine |
| [dimforge/rapier](https://github.com/dimforge/rapier) | Apache-2.0 | Ignore | No physics needed |
| [zhouzi/TheaterJS](https://github.com/zhouzi/TheaterJS) | MIT | Ignore | Typing effect |
| [Tonejs/Tone.js](https://github.com/Tonejs/Tone.js) | MIT | Ignore | Browser audio |
| [codesiddhant/3d-animator-lite](https://github.com/codesiddhant/3d-animator-lite) | All rights reserved | Ignore, **do not copy** | Its licence forbids copies, even rewritten ones |
| [wide-trace/open-higgsfield](https://github.com/wide-trace/open-higgsfield) | None found | Ignore | No licence means no right to copy |
| [D3voz/openjutsu](https://github.com/D3voz/openjutsu) | MIT; models are not | Ignore | Face swapping, needs an NVIDIA card |

### Your own work

| Source | Licence | Decision |
|---|---|---|
| `anime-director` skill | MIT | **Copy code**: `render.py`, `soundtrack.py`, `tts.py`, `qc.py`, `validate_plan.py`, `ad_common.py`, with the notice. It is loaded here as a plugin, not from `.claude/skills/`; that works the same |
| `VVVV` | Yours | **Copy ideas into Python**: the turn-taking lock and advice list (`jobs.mjs`), joining clips without re-encoding (`join.mjs`), zero-price filter (`writer.mjs`), `depth.py`, `sound.py`, `music.py`. The folder stays untouched |

## 4. Measured on this laptop

A test scene (one background, five moving cut-outs, no lights) with Blender 5.3.1 in background mode, while other programs were open. These are first numbers from flat test colours, not a promise. M0 replaces them with real shots.

| Settings | 1080p | 720p |
|---|---|---|
| Blender's defaults (64 samples, compressed PNG) | 5.2 s a frame | 3.4 s |
| 8 samples, uncompressed PNG | 1.8 s | – |
| The same with `--gpu-backend vulkan` | 1.2 s | – |
| The same, keeping data between frames | 0.9 s | 0.6 s |
| 1 sample, keeping data between frames | 0.4 s | – |

- **Colour:** six known colours came back within 1 of 255 using emission materials and the *Standard* transform.
- **Memory:** Blender reached 2.5 GB. The laptop had 1.5 to 2.5 GB free, so closing other programs before a render matters.
- **What it means:** one finished minute is 1,440 frames. That is about 10 to 22 minutes of rendering at 1080p, and less where the camera holds still and drawings are reused.

## 5. Licences of model weights

| Model | Weights licence | Used for |
|---|---|---|
| ogkalu/comic-text-and-bubble-detector (int8, 11 MB) | Apache-2.0 | Bubbles and text |
| Kellenok/PP-OCRv6_manga (12 MB) | Apache-2.0 | Japanese and Chinese text |
| ogkalu/ppocr-v5-onnx (22 MB for two) | Apache-2.0 | Korean and English text |
| ogkalu/lama-manga-onnx-dynamic (206 MB) | Apache-2.0 | Filling art behind lettering |
| skytnt/anime-seg ISNet (168 MB) | Apache-2.0 | Character cut-outs |
| Depth Anything V2 **Small** (26 MB) | Apache-2.0. The larger sizes are not | Depth |
| Kokoro-82M (88 MB and 27 MB voices) | Apache-2.0 | English voices |
| Systran/faster-whisper-small (463 MB) | MIT | Proof that the audio is English |
| AnimeGen-I2V, Wan 2.2 TI2V-5B | Apache-2.0 | Tier A on Kaggle |
| Qwen3-TTS, MOSS-SoundEffect v2 | Apache-2.0 | Expressive voices and effects on Kaggle |
| Chatterbox Turbo | MIT. Every file carries an inaudible watermark | Expressive voices, option |
| **Not allowed:** Magi v2 and v3, MMAudio, OmniVoice, InsightFace, Ultralytics YOLO | Research, non-commercial or AGPL | – |

## 6. Not verified

- Speed, memory and accuracy of every model on this laptop. Each gets a measurement in the plan.
- Where `detector-v4-s_int8.onnx` was trained; its card describes a larger version.
- The official terms of *Give My Regards to Black Jack*. News reports say any use is free, but I did not find the author's own text, so it is not a test comic yet.
- `phonemizer` and eSpeak NG, which Kokoro's helper package uses, are GPL. The voice engine therefore runs as its own program and is installed by you, not shipped with the app.
