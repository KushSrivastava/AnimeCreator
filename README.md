# AnimeCreator

Comic pages in, an animated film with English voices, sound effects, music and subtitles out. It runs on this laptop, costs nothing and sends nothing away unless you switch that on.

## Set up once

```powershell
powershell -ExecutionPolicy Bypass -File setup.ps1 -Models
```

```powershell
.\ac.cmd doctor
```

## Make a film

Use only pages that you may use. `--rights` is `own`, `licensed`, `public-domain` or `personal-use`. A `personal-use` film must not be published.

```powershell
.\ac.cmd make "C:\path\to\pages" --rights own --draft
```

It takes a PDF, a CBZ, a picture or a folder, and stops at the plan. Then you look at it in the browser, correct it and approve it:

```powershell
.\ac.cmd review <project>
```

```powershell
.\ac.cmd run <project> --yes
```

The film is then in `projects\<project>\out\`. Without `--draft` it is made in 1080p. `--vertical` makes a 1080 x 1920 film for the phone, as a project of its own.

Everything that is finished is kept. After a stop, `run` goes on where it was. Corrections are kept in `projects\<project>\edits\`.

## Who reads the pages

Finding panels and lettering happens on this laptop. Who speaks, what happens and the translation need a reader: Claude Code through files (the default), Ollama on this laptop, or a hosted service that you switch on yourself. With `--reader none` the app makes a film without that knowledge.

## What to expect

- The comic's own drawings move: figures, hair, mouths, eyes, weather, light and camera. It stays a moving comic, not a studio anime.
- A scene in 3D moves far more, but each one is a Python file written by hand. `projects\ember-post` is made of 14 of them.
- Motion from a video model on Kaggle is prepared but off, and was never tried for real: `docs\M3-REPORT.md`.
- Measured numbers, misses included: `docs\ACCURACY.md`.

More: `PROGRESS.md` (state and known limits), `SPEC.md` (what it must do), `THIRD_PARTY.md` (licences).
