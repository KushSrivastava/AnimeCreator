# AnimeCreator

Manga and manhwa pages in, animated English MP4 out. Local, free, keeps the original art.
Read `PROGRESS.md` first (done, next, decisions). `SPEC.md` is the authority, `PLAN.md` the task list.

## Commands

    powershell -ExecutionPolicy Bypass -File setup.ps1 -Models    tools, packages, models
    .\ac.cmd make <pages> --rights own --draft --yes    a film; without --yes it stops at the plan
    .\ac.cmd run <project> [stage]    go on, or make one stage again; also: status, open
    .\ac.cmd review <project>    look, correct and approve in the browser; saves to `edits/`
    .\ac.cmd make <pages> --rights own --vertical    1080 x 1920, a project of its own
    .\ac.cmd mcp    the same commands as tools for an assistant
    .\ac.cmd test                fast tests, on four cores
    .\ac.cmd test blender        one slow group: blender, models or e2e
    .\ac.cmd doctor              what is ready and what is missing

Git, Python and FFmpeg are not on PATH. Git is `C:\Users\ASUS\VVVV\tools\git\cmd\git.exe`; Python is `.venv\Scripts\python.exe`; FFmpeg is `tools\ffmpeg\bin`.

## Rules

- **$0.** No paid API, card, trial or rented GPU. An unknown price counts as paid.
- **English audio only.** Voices match `^(af|am|bf|bm)_`. Only an approved `SpokenLine` reaches the voice engine.
- **Never read, print or commit `.env`.** The deny rules in `.claude/settings.json` cover the file tools, not every shell command, so do not get around them in a shell.
- **Never write inside `C:\Users\ASUS\VVVV`.** Running its programs is fine.
- **No GPL, AGPL or unlicensed code in `src/`.** Copied files go to `src/animecreator/vendor/` and into `THIRD_PARTY.md`.
- **Never replace the comic's art.** Outside filled lettering and extended edges the pixels stay the same. Exception: a 3D scene for a shot that the user named (`template: scenes/<name>.py`, parts in `figures/`).
- **No comic downloader.** `tests/fetch_pages.py` fetches one CC BY test comic and nothing else.
- Commit small steps locally. Ask before pushing or creating a GitHub repository.
- One heavy program at a time (8 GB of memory).

## Gotchas

- Blender always needs `--background --factory-startup --gpu-backend vulkan --python-exit-code 1`.
- **Grease Pencil does not render** in background mode on this laptop (Blender 5.3.1: Vulkan gives an empty frame, OpenGL wrong line colours). Draw strokes as meshes.
- Shadows in EEVEE stay off: with no lights they doubled the time and took 800 MB.
- EEVEE's default of 64 samples and compressed PNG make a frame about five times slower.
- `scene.view_settings.view_transform` must be `Standard`, or Blender changes the comic's colours.
- `blender/` runs inside Blender's own Python and shares no code with `src/`. They talk through `job.json`.
- Blender 5 reads `{}` in a render path as a formula. `render_shot.py` doubles the braces.
- Start programs with `jobs.start`, so that they end together with the app, even when it is killed.
- Blender mixes light, `render.py` mixes finished colours. The same `alpha` gives different darkness; `fallback.py` converts it.
- 3D scenes (`scenes/*.py`, class `Film` in `figures/stage3d.py`) call `self.view` before `self.sky`, and are composed for 16:9 only.
- Two Blenders at once crash this laptop. A test that renders waits behind a running film.
- Kaggle is off (`config/kaggle.toml`) and was only tested with a stand-in, see `docs/M3-REPORT.md`.
- On Windows a virus scanner can hold a fresh file for a moment. Use `files.write_json` and `files.replace`.
