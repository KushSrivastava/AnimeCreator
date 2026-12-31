# Progress

Read this first. `SPEC.md` says what the app must do, `PLAN.md` lists the tasks.

## Done

- Audit, zero-cost sheet, specification and plan. Approved on 2026-12-31 for Tasks 1 to 9 (up to M0).
- Foundation (Tasks 1 to 3): tools, safety rules, stage cache, one heavy program at a time, drawn test pages, and the answers for Pepper&Carrot episode 14 in three languages.
- M0 (Tasks 4 to 9): Blender launcher, eight templates, tier C with the skill's `render.py`, three shots in both tiers. Numbers and findings: `docs/M0-REPORT.md`.
- Independent review of M0: 11 findings, 10 corrected with tests, 1 small one open (very large scans, for Tasks 10 and 17).
- M1 approved on 2026-12-31 ("Start with Blender"): Tasks 10 to 23, then stop for the first film. Tasks 10 to 15 and 19 are done.

## Now

- Branch `m1-first-film`, not merged, not pushed. In the middle of Tasks 17 (art) and 16 (shot plan): the code is written, 266 of 266 fast tests pass, both tasks are **not finished**.
- Film project: `projects/the-dragon-s-tooth` (Pepper&Carrot 14, English). Ingest, read, cast, script and voice are done (32 lines, 52.6 s of speech).
- Its `art/` folder is from **before** the last corrections. It shows box-shaped pieces around figures (panels 3, 4, 9, 10, 11, 15), faint balloon outlines in smooth skies and grey bars above and below panel 12. The corrections pass their tests but were not yet seen on the real panels.

## Next

1. Task 17: panel 13's box takes in the page margin, because a banner sticks out of the frame. The box must follow the picture and the lettering that is cut at the top must still go (last `!!` of the crowing stayed).
2. Task 17: outlines by hand for panel 14 (Cumin and the tooth, both left out now) and the door edge at Pepper in panel 5. They go into the reader's answer, `tests/film/ep14.answer.json`.
3. Task 17: build the art again (`VERSION` in `art/stage.py` is already 2, about 13 minutes), look at all 16 panels, run the `models` test of `tests/test_art.py`. That test was not run again after the corrections.
4. Task 16: add `shots.STAGE` to `film.py` after art, run it on the film, read the plan.
5. Tasks 18, 20, 21, 22, 23, then the first film, one independent review, one round of corrections, and **stop** for the user.
- The fast tests now take 73 s, over the 60 s in `CLAUDE.md`.

## Decisions

| Date | Decision |
|---|---|
| 2026-12-31 | Timing and finish follow `VVVV\00Videos\life-paradox-draft-blender.mp4` |
| 2026-12-31 | Test comic: Pepper&Carrot episode 14 (CC BY 4.0) in English, Japanese and Korean |
| 2026-12-31 | First page reader is Claude Code through files. Hosted readers stay off |
| 2026-12-31 | Drawn strokes are meshes: Grease Pencil does not render in background mode on this laptop (tested twice) |
| 2026-12-31 | Characters are bent with point weights in Python, not with Blender bones |
| 2026-12-31 | EEVEE shadows and bounced light are off: same picture, half the time |
| 2026-12-31 | After a stop, Blender goes on at the missing frame; tier C makes the whole shot again (10 to 25 seconds) |
| 2026-12-31 | Tier C ignores depth maps: its ground is one flat picture |
| 2026-12-31 | M1: Blender is the main tier, `render.py` stays the fallback |
| 2026-12-31 | Voices and art come before the shot plan: speech sets the length, and the plan must know which figures came loose |
