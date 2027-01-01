# Progress

Read this first. `SPEC.md` says what the app must do, `PLAN.md` lists the tasks.

## Done

- Audit, zero-cost sheet, specification and plan. Approved on 2026-12-31 for Tasks 1 to 9 (up to M0).
- Foundation (Tasks 1 to 3): tools, safety rules, stage cache, one heavy program at a time, drawn test pages, and the answers for Pepper&Carrot episode 14 in three languages.
- M0 (Tasks 4 to 9): Blender launcher, eight templates, tier C with the skill's `render.py`, three shots in both tiers. Numbers and findings: `docs/M0-REPORT.md`.
- Independent review of M0: 11 findings, 10 corrected with tests, 1 small one open (very large scans, for Tasks 10 and 17).
- M1 (Tasks 10 to 23), approved on 2026-12-31 ("Start with Blender"): pages in, film out, with `ac make` and `ac run`.
- First film: `projects/the-dragon-s-tooth/out/the-dragon-s-tooth.mp4` (Pepper&Carrot 14, English): 16 panels, 24 shots, all in Blender, 32 lines, 1:28 minutes, 1080p. All checks pass: loudness -14.2 LUFS, 2.8 % of the words heard differently, subtitles at most 17 ms off.
- Independent review of M1: 3 serious and 10 important findings and 2 smaller ones corrected with tests, together with 3 faults found on the way. The rest is listed under "Known limits".

- Second comic, a strip that the user supplied (`projects/solo-leveling-0`, rights `personal-use`, private draft): `out/solo-leveling-0.mp4`, 28 shots (26 Blender, 2 simpler renderer), 38 lines, 1:32 minutes, 1080p, all checks pass (-14.1 LUFS, 3.3 % of the words heard differently, subtitles at most 29 ms off). For it the app learned: strips keep their size, a correction of `null` takes a panel out, `keep` leaves spoken words on a screen, lips stay closed for thoughts and narration, captions may lie outside their picture, and the camera never races. Clips of both renderers now fit into one film (they counted time differently, and pictures were lost), a shout such as "Hyaaah" is one sound, and the listening check no longer blames a gasp.
- The faults that were left in that film (shots 2 to 4, 20 and 24) are corrected. A note can now say what goes on behind a balloon (`behind`) and what stays when a figure moves (`stays`). Loose figures carry no specks of the background, and a subtitle that lies on kept lettering gets a dark strip.
- Option A, the leap test (approved on 2026-12-31 for this one scene): shot 24 of `solo-leveling-0` is a 3D scene with four cuts, 5.0 instead of 3.0 seconds. Jin-woo is built from the free VRoid base figure, the dragon and all movements come from Mesh2Motion (CC0), sky and rocks from the comic's panel. 22 repositories were read for it; Mesh2Motion was the one that filled the gap. The film is now 1:34 minutes and all checks pass.
- For it the app learned: a shot's `template` may be a `.py` file of the project, for example `scenes/leap.py`. A change of that folder or of `figures/` makes the clip again, and the report names such shots, because the art check can not judge them.
- Night of 2027-01-01, on the user's request ("implement all the other remaining phases"):
  - **"Ember Post"**, an original film in 3D: `projects/ember-post/out/ember-post.mp4`, 14 scenes, 13 lines, 1:54 minutes, 1080p, all checks pass (-14.2 LUFS, 3.7 % of the words heard differently, all of them numbers written as digits; subtitles at most 20 ms off). Story, people, creature and places were made for it, see its `STORY.md`.
  - M2 is complete: review page (`ac review`), hard layouts and long strips, Japanese and Korean into English, accuracy report (`docs/ACCURACY.md`), and the Japanese episode as an English film (`projects/the-dragon-s-tooth-from-japanese`, 720p).
  - M3: the app's side for Kaggle is built and was tested with a stand-in. Off. No real clip exists (`docs/M3-REPORT.md`).
  - M4: automatic retakes, vertical films, MCP server and skill. Voices now change pitch and loudness with the emotion.

## Now

- **The user watches "Ember Post".** Branch `m1-first-film`, not merged, not pushed. All tests pass: 690 fast, 12 models, 58 Blender, 2 end to end.
- **The 3D version of `solo-leveling-0` was stopped and will not be continued.** It rebuilt the series' own characters and retold its story as a new film. The film made from the user's pages before is unchanged, and so are its corrections. What was begun lies in that project's `scenes/` and `work/`.

## Next

1. The user's remarks on "Ember Post".
2. Task 28, only if the user makes a Kaggle account: one clip, then decide.
3. The rest of Task 31: a second voice engine, compared by the user's ear.

## Known limits

- 3D scenes are written by hand, one Python file for each. The figures are simpler than the comic's drawing: plain faces, one hair colour, a low-detail dragon. Every new character needs its own builder.
- A project's own scenes are in `projects/`, so git does not keep them. `Base_Male.vrm` is not in git either.
- Large balloons over detailed drawings still leave a plain, painted area. A reader's `behind` helps, but what the balloon hid is a guess.
- The dark strip under a subtitle needs kept lettering that was found as text. A drawn title logo is not, so the last shot of `solo-leveling-0` has none.
- Without a reader's notes figures do not move by themselves, and tall panels are only travelled from top to bottom.
- Figures that cannot be cut out cleanly move as soft patches.
- About 12 minutes of art and 14 minutes of rendering for these 16 panels on this laptop.
- Small faults left open: names in capitals ignore the glossary's pronunciation; 16-bit grey PNGs turn white; FFmpeg is not ended with the app while mixing or editing; a comic without words made with `--no-music` fails the loudness check.

- A drawn-out "Nooo" is read as "noo-oh". A line's `say` in `edits/script.json` corrects it.
- `ac run` without `--draft` turns a draft project into a 1080p one without saying so.
- In strips, captions that stand alone on the paper are found as panels. For now a person or reader merges them in `edits/read.json`; doing it automatically belongs to M2.
- Women in 3D scenes are shaped from the free male base figure, because that is the only one with a CC0 licence here. Hands and faces are simple, and mouths open and close without forming single sounds.
- 3D scenes are composed for 16:9 and are not adapted to vertical films.
- Nobody has listened to the films but a program. Loudness, words and timing are measured; whether voices and music sound good is for the user to say.
- Japanese is taken to run from right to left. A translated comic that runs from left to right needs `--direction ltr`; the app says so.
- A finished reading does not notice that its answer file was changed. `ac run <project> cast` reads it again.
- Korean lettering that is drawn by hand is read with 92 of 100 letters right, tuned on the same six pages that it was measured on.
- Chinese was never measured.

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
| 2026-12-31 | Numbers alone are not spoken but listed; the English gate stays strict |
| 2026-12-31 | A line fails above 20 % wrong words; lines of up to three words only when something else is heard |
| 2026-12-31 | 3D may replace the comic's drawing only in the shots that the user names. So far: the leap |
| 2026-12-31 | Corrections go into `edits/`. A result changed by hand is kept as `<name>.changed.json` |
| 2027-01-01 | The night film is an original story instead of a 3D retelling of Solo Leveling: that would copy the series' characters and story |
| 2027-01-01 | The film's peak is measured after compression, because AAC draws peaks higher |
| 2027-01-01 | Kaggle needs three switches, and a shot goes there only when it was given tier A by hand |
| 2027-01-01 | A vertical film is a project of its own, so that the wide one stays as it is |
| 2027-01-01 | Korean strips are thinned before reading: 92 instead of 90 letters in 100 |
