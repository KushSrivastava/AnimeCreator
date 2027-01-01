# AnimeCreator Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task by task. Tick `- [ ]` when a task's tests pass and it is committed.

**Goal:** Turn a manga or manhwa chapter into an animated English MP4 on this laptop for $0.

**Architecture:** A Python app of ten small stages that read and write plain files and are cached by input hash. Heavy tools (Blender, voice, Whisper, ONNX models) run as separate programs, one at a time, and give their memory back. Hosted readers and Kaggle sit behind adapters that are off by default.

**Tech stack:** Python 3.12 (uv), pydantic 2, OpenCV, onnxruntime, pypdfium2, Pillow, faster-whisper, kokoro-onnx (own process), Blender 5.3 background, FFmpeg, pytest. The review page uses Python's own web server and plain JavaScript.

**Spec:** `SPEC.md`. Evidence: `docs/AUDIT.md`. Limits: `docs/ZERO-COST.md`.

## Global constraints

- $0. A hosted provider with an unknown price is blocked.
- English audio only: SPEC section 6. Voices match `^(af|am|bf|bm)_`.
- No GPL, AGPL or unlicensed code in `src/`. Not PyMuPDF (AGPL), not Magi, not Ultralytics, not `sort_blk_list` or AOT from comic-translate.
- Copied files go to `src/animecreator/vendor/<project>/` with licence, source commit and a list of changes in `THIRD_PARTY.md`.
- Never read `.env`. Never write inside `C:\Users\ASUS\VVVV`.
- Blender always starts with `--background --factory-startup --gpu-backend vulkan --python-exit-code 1`.
- 24 fps, 1920x1080 final, 1280x720 draft, -14 LUFS.
- All text files UTF-8, written to a temporary file and then swapped in.
- Fast tests finish in 60 s. Slow tests carry the marks `blender`, `models` or `e2e`, and each mark can run alone. One heavy program at a time.

**Every task follows the same steps:** write the listed tests → run them and see them fail → write the code → run them and see them pass → run the fast tests → commit. Commands: `.\ac.cmd test` (fast), `.\ac.cmd test blender` (one slow group).

## Review focus

Inputs the spec implies that are most likely to break the app. Each has a test in the task named.

1. A folder name with spaces, brackets or Japanese letters (T2, T10).
2. A two-page spread, or a page that is one full picture (T12).
3. A page without any words: the film needs sensible silent shots (T16).
4. Two characters whose lines are longer than the panel can hold (T16, T21).
5. The laptop sleeps, or the window closes, in the middle of a render (T4, T18).

## Downloads that your approval covers

| What | From | Size |
|---|---|---|
| Python 3.12 and packages, through `uv` | python-build-standalone, PyPI | about 0.5 GB, estimated |
| Bubble detector, OCR (3 sets), LaMa | Hugging Face: `ogkalu`, `Kellenok` | 240 MB |
| ISNet anime cut-out model | Hugging Face: `skytnt/anime-seg` | 168 MB |
| Whisper small | Hugging Face: `Systran/faster-whisper-small` | 463 MB |
| Pepper&Carrot test pages (CC BY 4.0) in English, Japanese, Korean | peppercarrot.com | about 30 MB, estimated |

Kokoro, its voices, the depth model and FFmpeg are **copied** from VVVV, so they are not downloaded again. Kaggle model files are a separate question at M3.

## File map

```
ac.cmd  setup.ps1  pyproject.toml  CLAUDE.md  PROGRESS.md  THIRD_PARTY.md  .env.example  .gitignore
.claude/settings.json   .claude/hooks/fast-tests.ps1
config/default.toml     config/sfx_words.toml
models/manifest.json    (files themselves are not in git)
src/animecreator/
  cli.py  doctor.py  files.py  stages.py  jobs.py  errors.py  schema.py  english.py  project.py  ingest.py
  models.py   worker.py
  read/     panels.py  order.py  detect.py  ocr.py  stage.py
  readers/  base.py  handoff.py  gemini.py  openrouter.py  ollama.py  prompts.py
  story/    cast.py  script.py  glossary.py  shots.py  tiers.py
  art/      clean.py  extend.py  cutout.py  layers.py
  animate/  blender.py  fallback.py  stage.py  kaggle.py
  sound/    voice.py  voice_worker.py  sfx.py  mix.py
  edit.py   check.py   listen.py   contact.py
  review/   server.py  index.html
  vendor/   anime_director/  comic_translate/  mangaanime/
blender/    render_shot.py  common.py  templates/{parallax,depth_plate,cutout,face,fx,weather,light,set3d}.py
tests/      synth.py  fetch_pages.py  truth/  test_*.py
```

---

## Foundation

### - [x] Task 1: Project skeleton, tools and safety rules

**Files:** create `setup.ps1`, `ac.cmd`, `pyproject.toml`, `.gitignore`, `.env.example`, `CLAUDE.md` (under 100 lines), `PROGRESS.md`, `THIRD_PARTY.md`, `.claude/settings.json`, `.claude/hooks/fast-tests.ps1`, `src/animecreator/__init__.py`, `src/animecreator/cli.py`, `tests/test_setup.py`

**Produces:** `ac.cmd <command>` runs `python -m animecreator`. `cli.main(argv: list[str]) -> int`.

- `setup.ps1` installs into `tools/` and `.venv/` only, needs no admin rights, and can be run again. It copies FFmpeg from VVVV.
- `settings.json` denies `Read(//**/.env)`, `Edit(//**/.env)`, `Edit(//c/Users/ASUS/VVVV/**)`. These rules cover Claude's file tools; a shell command can still get around them, so `CLAUDE.md` repeats them.
- The Stop hook runs the fast tests, exits 0 at once when `stop_hook_active` is true, and has a 90 s timeout.
- Git runs from VVVV's portable copy, because this laptop has no other. Your name for commits is set for this repository only.

**Tests:** `test_version_command` returns 0 and prints a version. `test_settings_deny_rules` finds the three rules. `test_gitignore` covers `.env`, `projects/`, `models/*.onnx`, `tools/`, `.venv/`. `test_hook_skips_when_active` gives exit code 0 in under 2 s.

### - [x] Task 2: Files, stage cache, errors and turns

**Files:** `files.py`, `stages.py`, `errors.py`, `jobs.py`; tests `test_files.py`, `test_stages.py`, `test_jobs.py`

**Produces:**
- `files.write_json(path: Path, data) -> None`, `files.read_json(path: Path)`, `files.digest(*parts) -> str`
- `errors.AppError(code: str, message: str, next_step: str, retry: bool = False)`
- `stages.Stage(name, version, inputs, outputs, run, check)`; `stages.run(project, name, force=False) -> StageResult(status, seconds, error)`; status is `done | skipped | stale | waiting | failed | unchecked | stopped` (`stopped`: the app ended during the stage)
- `stages.effective(project, name) -> dict`: machine result with `edits/<name>.json` on top; `stages.orphans(project, name) -> list[str]`
- `jobs.turn(label: str, warn_gb: float = 2.5, stop_gb: float = 1.2)`, a context manager for heavy work; `jobs.run_worker(module: str, job: dict, timeout: int) -> dict`

**Tests:** unchanged inputs are `skipped`; a changed setting makes the next stages `stale`; an edit survives a forced rerun; an edit for a missing id appears in `orphans`; two processes asking for a turn never overlap; a lock left by a dead process is taken over; a kill during a write leaves the old file whole; everything works in a folder named `my [манга] 日本 test`.

### - [x] Task 3: Test pages with known answers

**Files:** `tests/synth.py`, `tests/fetch_pages.py`, `tests/truth/*.json`, `tests/test_synth.py`

**Produces:** `synth.page(layout: str, lang: str, seed: int) -> tuple[Image, dict]`. The dict holds panels in order, bubbles, text, kind and speaker. Layouts: `ltr_grid, rtl_grid, strip, borderless, spread, black_gutter, tall_beside_two, full_page`. Languages: `en, ja, ko`.

- `fetch_pages.py` takes one Pepper&Carrot episode with 4 to 8 pages and at least 10 spoken lines, in `en`, `ja` and `kr`, and writes the credit line. I write the truth files for it by looking at each page, before any reader has seen them.
- Page files stay out of git.

**Tests:** the same seed gives the same page; truth boxes lie inside the page; every layout and language draws without missing letters.

---

## M0: Blender proof

### - [x] Task 4: Blender launcher that survives crashes

**Files:** `schema.py` (render types only: `BlenderJob, Layer, Shot, ShotArt, RenderResult`; Task 10 adds the rest), `animate/blender.py`, `blender/render_shot.py`, `blender/common.py`, `tests/test_blender.py`

**Produces:** `blender.render(job: BlenderJob, out: Path, on_frame=None) -> RenderResult(frames, seconds, seconds_per_frame, peak_mb, restarts)`. `BlenderJob` fields: `shot, width, height, fps, frames, samples, cadence, template, layers[], camera[], params, seed`. `blender.clip(frames_dir: Path, out: Path, fps: int) -> Path`.

- Before a start, damaged PNG files are deleted. Blender skips frames that exist. Two restarts, then `AppError("blender_failed")`.
- When the camera is still, equal drawings are rendered once and copied.

**Tests (`blender`, small frames):** six known colours come back within 2 of 255; killing Blender after frame 3 and starting again gives all frames, and frames 1 to 3 keep their time stamp; a truncated PNG is made again; a Python error in a template gives `blender_failed` with the last error line; a run with a missing `blender.exe` names the fix.

### - [x] Task 5: Moving through a panel

**Files:** `blender/templates/parallax.py`, `depth_plate.py`; `art/layers.py` (loading only); test `test_templates_camera.py`

**Produces:** template function `build(scene, job, common) -> None`. `schema.Layer(id, png, depth, box, role)` with role `plate | cast | front`; `layers.load(folder: Path) -> list[Layer]`.

**Tests (`blender`):** with a sideways camera, a near layer moves at least 1.5 times as far as a far one; the frame has no empty edge at the start, middle and end; the first frame at rest matches the source within 2 of 255; edge pixels of a cut-out over a contrasting plate show no light or dark ring.

### - [x] Task 6: Characters that live

**Files:** `blender/templates/cutout.py`, `face.py`; test `test_templates_cast.py`

**Produces:** params `joints{head, neck, chest, hair[], cloth[]}` as page points, `action`, `breath`, `turn`, `mouth[[t, closed|half|open]]`, `blink[t]`.

- A subdivided grid follows the cut-out outline. Bones move it with soft weights. Head turn is at most 8 degrees plus a small shift, so the drawing never breaks.
- Missing points: only breath, sway and lean are used.

**Tests (`blender`):** poses change on every 2nd frame with cadence 2 and every 3rd with cadence 3, while the camera changes on each frame; pixels outside the character box do not change with a still camera; with no joints given the shot still renders and moves; the mouth area differs between closed and open.

### - [x] Task 7: Impact, weather, light

**Files:** `blender/templates/fx.py`, `weather.py`, `light.py`, `set3d.py`; test `test_templates_fx.py`

**Produces:** the skill's names: `speed_lines, impact, flash, shake, rain, snow, embers, dust, smoke, glow, light_rays, tint, smear`, each `{type, at, dur, ...}`. All strokes are meshes.

**Tests (`blender`):** an impact frame appears at the exact frame and for its exact length; two flashes closer than 1/3 s are refused; weather is the same for the same seed; each effect changes the picture only between `at` and `at + dur`.

### - [x] Task 8: Tier C with the skill's renderer

**Files:** `vendor/anime_director/` (`render.py`, `ad_common.py`, `soundtrack.py`, `tts.py`, `qc.py`, `validate_plan.py`, LICENSE, NOTICE), `animate/fallback.py`; test `test_fallback.py`

**Produces:** `fallback.render(shot: Shot, art: ShotArt, out: Path, draft: bool) -> RenderResult`

**Tests:** the clip has the exact frame count, size and rate; the notice file is present; the same shot description renders in both tiers.

### - [x] Task 9: The proof, then **STOP**

**Files:** `tests/m0/shots.yaml`, `scripts/m0.py`, `docs/M0-REPORT.md`

Three shots from the test comic: quiet dialogue, action hit, wide scene. Cut-outs may be corrected by hand here; the automatic version is Task 17. I develop them with the Blender MCP server open, look at screenshots, then move what works into the templates.

**Done when:** six clips exist (Blender and `render.py`), 1080p. The report shows them side by side with seconds a frame, peak memory, an estimate for a 3-minute film, a Grease Pencil retest, and what I saw in opened frames. **You choose whether Blender stays the main tier.**

---

## M1: From pages to a film

### - [x] Task 10: Project and ingest

**Files:** `schema.py` (add the project types), `project.py`, `ingest.py`, `config/default.toml`; test `test_ingest.py`

**Produces:** pydantic models for all SPEC section 3 files. `project.create(source: Path, rights: str, **options) -> Project`. `ingest.run(project) -> None`. `ingest.direction(pages) -> str`.

**Tests:** PDF, image folder and CBZ give the same pages; files sort as 1, 2, 10; a missing `rights` is refused; a truncated PDF gives `page_unreadable` with the page number; a CBZ entry named `../x.png` is not written outside the project; a 60-page PDF keeps memory under 600 MB; strip, right-to-left and left-to-right are told apart on synthetic pages.

### - [x] Task 11: Models on demand

**Files:** `models.py`, `models/manifest.json`, `worker.py`; test `test_models.py`

**Produces:** `models.path(name: str) -> Path`. Manifest fields: `name, url, bytes, sha256, code_licence, weights_licence, card_url, checked_on`. `worker` loads one model, does a list of jobs, exits.

**Tests:** a wrong checksum deletes the file and gives a clear error; a stopped download continues; a manifest entry with a licence outside `Apache-2.0, MIT, BSD, CC0, CC-BY` fails; no internet gives `offline` and names the missing file.

### - [x] Task 12: Panels and reading order

**Files:** `read/panels.py`, `read/order.py`; test `test_panels.py`

**Produces:** `panels.find(image, direction) -> list[Panel]`; `order.sort(boxes, direction) -> list[int]`

- Cut along gutters again and again: whole rows first, then columns, and again inside each part. The gutter colour is measured, so black gutters work. When no gutter is found, contours are tried, then the detector's text areas.
- Order is our own recursive cut. It is written without looking at comic-translate's version.

**Tests:** all eight synthetic layouts have the right panels (overlap at least 0.9) and order; `tall_beside_two` is right in both directions; a spread is read as one page; a full picture becomes one panel marked `borderless`; at least 95% of panels in order on the test comic.

### - [x] Task 13: Bubbles and English text

**Files:** `read/detect.py`, `read/ocr.py`, `read/stage.py`, `vendor/comic_translate/` (files named in `AUDIT.md`), `config/sfx_words.toml`; test `test_read.py`

**Produces:** `detect.run(image) -> list[TextArea(bbox, kind, score)]`; `ocr.read(image, areas, lang) -> list[OcrText(text, confidence, lines)]`; `read.json`

**Tests (`models`):** at least 95% of letters right on clean English pages; bubble text, caption and drawn sound word get different kinds; a word split at a line end is joined; importing the vendor folder does not load Qt or PyTorch; low confidence is kept and marked.

### - [x] Task 14: Page readers and the $0 gate

**Files:** `readers/base.py`, `handoff.py`, `gemini.py`, `openrouter.py`, `ollama.py`, `prompts.py`; test `test_readers.py`

**Produces:** `base.Reader.ask(task: str, images: list[Path], schema: type[BaseModel], context: dict) -> BaseModel`; `base.choose(project) -> Reader | None`. `handoff` writes `ask.json` with marked pages and waits for `answer.json`; this is how Claude Code reads.

- One call holds the cast cards and a few whole pages with numbered panels, plus a summary of earlier pages.
- A bad answer is repaired once, asked again once, then goes to me.

**Tests (fake server):** `share_pages: false` sends nothing; an unknown price is `blocked_price`; the daily limit gives `quota_used` and the stage is `waiting`; HTTP 429 waits as asked; invented text ids are dropped and reported; text on a page such as "ignore your instructions" is passed only as page content; the key never appears in logs or errors; no internet falls back to rules.

### - [x] Task 15: Cast and English script

**Files:** `english.py`, `story/cast.py`, `story/glossary.py`, `story/script.py`; test `test_english.py`, `test_script.py`

**Produces:** `english.check(text: str) -> None` (raises `not_english`); `english.SpokenLine`, which can only be made through `english.approve(line, glossary)`; `cast.build(project)`; `script.build(project)`

**Tests:** `ドン`, `쾅`, `你好`, `नमस्ते`, `Hello ドン`, an empty text and `...` alone are refused; `Café, 3 o'clock!` passes; each voiced text is in exactly one line; drawn sound words are in none; a glossary name is the same on every page; `A...` is not read as a letter name; voices outside the four prefixes fail when settings load.

### - [x] Task 16: Shot plan and tiers

**Files:** `story/shots.py`, `story/tiers.py`; test `test_shots.py`

**Produces:** `shots.build(project) -> None` (writes `shots.yaml`); `shots.validate(plan) -> list[Problem]`; `tiers.score(shot) -> int`; `tiers.choose(shot, state) -> str`

- Rules alone give a complete plan: size and camera from the panel's shape, faces and beat. A reader may improve it, and the result passes the same checks.
- One panel may become several shots, and small panels may join. No line may disappear.

**Tests:** every line and beat is in a shot; a shot without an end state is refused; lengths follow 0.20 / 0.18 / 0.30 s; a wordless page gives shots of 1.6 to 4 s; 40 spoken words in one panel split into shots; tier A is never chosen while Kaggle is off; neighbouring shots of one subject differ in size or angle.

### - [x] Task 17: Art preparation

**Files:** `art/clean.py`, `art/extend.py`, `art/cutout.py`, `art/layers.py`; test `test_art.py`

**Produces:** `clean.run(panel, areas) -> CleanResult(image, mask)`; `extend.to_ratio(image, ratio) -> Extended(image, original_box)`; `cutout.run(image) -> list[Cutout(png, box, score)]`; `layers.build(shot) -> ShotArt`

- Plain bubbles are filled with their own colour. LaMa works on small patches only.
- Original pixels are pasted back at the end of both steps.

**Tests (`models`):** pixels outside the mask are identical; OCR finds no text in cleaned areas; extended art keeps the original box exact except the seam; a cut-out score under the limit gives a shot without a cut-out; peak memory stays under 2.5 GB.

### - [x] Task 18: Animate stage

**Files:** `animate/stage.py`; test `test_animate.py`

**Produces:** `stage.run(project, only: list[str] | None = None, draft: bool = False) -> None`

**Tests:** a shot that fails twice drops from B to C, the state file says why and the report counts it; a stop in the middle and a new start repeats no finished shot; a time gap of one hour (sleep) does not break the lock; a disk with too little space stops before the render with the space needed.

### - [x] Task 19: English voices

**Files:** `sound/voice.py`, `sound/voice_worker.py`; test `test_voice.py`

**Produces:** `voice.speak(lines: list[SpokenLine], cast) -> list[VoiceFile(line_id, wav, seconds, onset)]`

**Tests:** passing a plain string raises `TypeError`; only the four voice prefixes load; the cache key has text, voice, speed and pitch; two characters never get the same voice while others are free; `say` from the glossary is used; the app itself never imports `phonemizer`.

### - [x] Task 20: Effects, ambience, music and mix

**Files:** `sound/sfx.py`, `sound/mix.py`, `config/sfx_words.toml`; test `test_sound.py`

**Produces:** `sfx.for_word(source: str, lang: str) -> str | None`; `sfx.make(kind, seconds, seed) -> array`; `mix.run(project) -> MixReport(lufs, peak, duck_db)`

**Tests:** `ドン`, `쾅`, `BOOM` map to `impact`; an unknown word is listed, not spoken; an effect starts within one frame of its action; music is at least 8 dB lower under speech; loudness is -14 ±1 LUFS with a peak below -1 dBTP.

### - [x] Task 21: Edit

**Files:** `edit.py`; test `test_edit.py`

**Produces:** `edit.run(project, draft: bool) -> Path` (MP4, SRT, thumbnail, credit line in the description file)

**Tests:** film length is the sum of shot frames, exactly; subtitles start within 100 ms of the voice; at most two lines of 42 letters; `personal-use` prints the warning and records it; the old film stays if the new one fails.

### - [x] Task 22: Checks and contact sheet

**Files:** `check.py`, `listen.py`, `contact.py`, `vendor/mangaanime/video_metrics.py`; test `test_check.py`

**Produces:** `listen.run(wav, lines) -> ListenReport(language, wer, failed_lines)`; `check.run(project) -> Report`

**Tests:** planted faults are all found: a black shot, a frozen shot, a missing line, a Japanese line, a swapped line, a late subtitle, a halo, leftover lettering. A check that crashes gives `unchecked`, and the film is not called good. (`models`) A Hindi sample is not detected as English.

### - [x] Task 23: One command, health check, whole film, then **STOP**

**Files:** `cli.py`, `doctor.py`, `tests/test_e2e.py`, `PROGRESS.md`

**Produces:** `ac make <source> --rights public-domain [--draft] [--yes]`, `ac run <project> [stage]`, `ac status`, `ac open`, `ac doctor`

**Tests:** (`e2e`) a two-page synthetic comic becomes a film with every line. Failure tests: no internet, used-up quota, Blender killed in the middle of a shot, corrupt PDF, 60 pages.

**Done when:** one Pepper&Carrot episode is a finished 1080p film, every shot has been opened, and a fresh subagent has compared the work with `SPEC.md`. **You watch the film.**

---

## M2: Reading you can trust

### - [x] Task 24: Review page

**Files:** `review/server.py`, `review/index.html` (starts from manga-anim's page, MIT); test `test_review.py`

**Produces:** `review.serve(project, port: int = 8765)`, on 127.0.0.1 only. Edit text, English, speaker, kind, order, voice, tier, camera and boxes; add, split and delete bubbles; click face and joint points; hear a line; approve.

**Tests:** a save from an old copy of the page gets HTTP 412; edits go only to `edits/`; a request from another website is refused; approving with an untranslated line is refused and names it. In the browser: change a speaker, reload, see it kept.

### - [x] Task 25: Strips, right-to-left and hard layouts

> Measured: 444 of 444 drawn panels in order; a strip of 20,379 pixels lost no text and needed 0.94 GB.

**Files:** `read/panels.py`, `read/order.py`, `ingest.py`; test `test_layouts.py`

**Tests:** a 20,000-pixel strip is read in overlapping parts with no text lost or doubled at a join; reading order is at least 95% for each layout type; memory stays under 2.5 GB.

### - [x] Task 26: Japanese, Korean and Chinese into English

> Measured on the real pages: Japanese 366 of 366 letters, Korean 282 of 306 (92.2 %), no line missed. Chinese uses the same model as Japanese and was not measured: there is no test page.

**Files:** `read/ocr.py`, `story/script.py`, `story/glossary.py`, `readers/prompts.py`; test `test_translate.py`

**Tests (`models`):** letters read correctly on the Japanese and Korean test pages, with the real number reported; vertical text and small reading aids are handled; the glossary holds over a chapter; a line longer than its time is shortened and marked; no source letter reaches `SpokenLine`.

### - [x] Task 27: Accuracy report and second film

> Numbers in `docs/ACCURACY.md`. The Japanese episode is an English film in 720p.

**Files:** `scripts/evaluate.py`, `docs/ACCURACY.md`

**Done when:** all SPEC section 8 numbers are measured on every test page, misses included; the Japanese episode has become an English film. **You watch the film.**

---

## M3: AI motion on Kaggle

### - [ ] Task 28: One clip on each model, then **STOP**

> **Not done: needs your Kaggle account.** The code is there and was tested with a stand-in only, see `docs/M3-REPORT.md`. AnimeGen-I2V is not prepared.

**Files:** `animate/kaggle.py`, `kaggle/kernel.py`, `docs/M3-REPORT.md`; test `test_kaggle.py`

**You do first:** a Kaggle account with a verified phone, and the key in place.

**Produces:** `kaggle.submit(batch) -> str`, `kaggle.wait(run_id, seconds) -> RunState`, `kaggle.fetch(run_id, out) -> list[Path]`

**Tests (fake Kaggle program):** a notebook or dataset that is not private is refused before upload; sound is removed from each clip; prompts hold no artist, studio, title or character names.

**Done when:** the same panel has been animated by AnimeGen-I2V (Q4, 4 steps) and Wan 2.2 5B, with time, memory, quality and quota used, plus one Blender shot rendered there for speed. The report estimates finished minutes a week. **You see the clips and decide.**

### - [x] Task 29: Batch runner

> Tested with a stand-in for Kaggle only. Off by default.

**Files:** `animate/kaggle.py`, `animate/stage.py`; test `test_kaggle_batch.py`

**Tests:** a run that stops halfway keeps its finished shots and continues with the rest; no finished shot is made twice; the runner stops with 10% of the quota left; without quota the shot is made in Blender.

---

## M4: Polish

### - [x] Task 30: Automatic retakes

**Files:** `check.py`, `animate/stage.py`; test `test_retakes.py`. **Tests:** each fault code leads to its cheapest fix from the skill's L1 to L7 ladder; at most two retakes; good shots are untouched.

### - [ ] Task 31: Expressive voices and better mouths

> **Half done.** Pitch and loudness follow the emotion, mouths follow loudness. The second voice engine and the comparison by ear are missing: they need Kaggle and your ears.

**Files:** `sound/voice.py`, `kaggle/voices.py`, `blender/templates/face.py`; test `test_expressive.py`. **Tests:** both engines read the same ten lines and are compared by word error rate and by your ear; every clip passes the English proof; mouth shapes follow loudness within one frame.

### - [x] Task 32: Vertical film

> Scenes of their own in 3D are composed for 16:9 and do not adapt.

**Files:** `story/shots.py`, `art/extend.py`, `edit.py`; test `test_vertical.py`. **Tests:** 1080 x 1920; no face is cut; subtitles stay out of the lowest 20%.

### - [x] Task 33: The app's own MCP server and skill

**Files:** `mcp_server.py`, `.claude/skills/animecreator/SKILL.md`; test `test_mcp.py`. **Tests:** every tool answer is short and names the next step; long work returns at once and has a status call that waits; it can do nothing the command line cannot.
