# Progress

Read this first. `SPEC.md` says what the app must do, `PLAN.md` lists the tasks.

## Done

- Audit, zero-cost sheet, specification and plan. Approved on 2026-12-31 for Tasks 1 to 9 (up to M0).
- Foundation (Tasks 1 to 3): tools, safety rules, stage cache, one heavy program at a time, drawn test pages, and the answers for Pepper&Carrot episode 14 in three languages.
- M0 (Tasks 4 to 9): Blender launcher, eight templates, tier C with the skill's `render.py`, three shots in both tiers. Numbers and findings: `docs/M0-REPORT.md`.
- Independent review of M0: 11 findings, 10 corrected with tests, 1 small one open (very large scans, for Tasks 10 and 17).
- M1 approved on 2026-12-31 ("Start with Blender"): Tasks 10 to 23, then stop for the first film. Tasks 10 to 15 and 19 are done.

## Now

- Branch `m1-first-film`, not merged, not pushed. The code of all M1 tasks is written. Open: finish the art of the film, animate it, look at every shot, the slow tests, the independent review.
- Film project: `projects/the-dragon-s-tooth` (Pepper&Carrot 14, English): 16 panels, 32 lines, 52.6 s of speech.

## Next

1. Art of the film with the last corrections (panel 2: Cumin's body), then look at all 16 panels and at `shots.yaml`.
2. `.\ac.cmd run the-dragon-s-tooth --yes`: animate, mix, edit, check. Look at frames of every shot.
3. Slow groups: `.\ac.cmd test blender`, `models`, `e2e`.
4. One independent review against `SPEC.md`, one round of corrections, then **stop** for the user.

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
