# AnimeCreator specification

Manga or manhwa pages in, animated English MP4 out. Runs on this laptop, costs $0, keeps the original art. Evidence for the choices here is in `docs/AUDIT.md`.

## 1. Scope of version 1

**In:** PDF, image folder or CBZ. Right-to-left, left-to-right and tall strips. Japanese, Korean, Chinese and English pages. 1080p 16:9 film with English voices, effects, music and subtitles. Command line and a local review page.

**Out:** downloading comics from websites; any language but English in the film; drawing new characters or new poses; lip-sync to single sounds; songs with words; a cloud service, accounts or a mobile app. Vertical 9:16, expressive voices and the app's own MCP server come in M4.

## 2. Rules that code enforces

| Rule | How |
|---|---|
| $0 | A hosted provider runs only if it is allow-listed, has a known zero price and is under its daily limit |
| English only | Section 6 |
| My files only | `rights` is required: `own`, `licensed`, `public-domain`, `personal-use`. Export prints and records a warning for `personal-use`. There is no download feature |
| Privacy | `share_pages` is `false` per project until I change it. No code path uploads a page while it is `false` |
| Secrets | Only `.env`, never logged. Claude Code has deny rules for it |
| Original art | Section 5 |
| One heavy job | A lock for the whole laptop. The next job waits |

## 3. Project folder

```
projects/<id>/
  project.json     pages/       read.json     cast.json     glossary.json
  script.json      shots.yaml   art/<shot>/   clips/<shot>/ audio/
  edits/<stage>.json            my corrections, never overwritten
  state/<stage>.json            what ran, on which inputs, with which result
  out/<id>.mp4  .srt  .jpg  contact.jpg  report.json
```

**Corrections win.** Each stage writes machine results. My changes live in `edits/`, are matched by stable ids and are laid on top. Running a stage again never loses them. A correction whose target no longer exists is reported, not dropped.

**Rerun rule.** A stage has a hash of its input files, its settings and its version. Same hash: skip. Changed: it and everything after it becomes `stale` and is shown as such.

### Main fields

| File | Fields |
|---|---|
| `project.json` | `id, title, rights, credit, direction (auto, rtl, ltr, strip), source_lang (auto, ja, ko, zh, en), aspect, share_pages, reader` |
| `read.json` | `pages[id, file, width, height]`; `panels[id, page, bbox, order, borderless]`; `texts[id, page, panel, bbox, kind, order, source_text, source_lang, confidence, speaker, sure]` |
| `kind` | `speech, thought, narration, sfx, sign`. Only the first three are voiced |
| `cast.json` | `id, name, look (30-50 words), marks (3 fixed visual marks), role, age, speech_style, crops[], voice, speed, pitch` |
| `glossary.json` | `source, english, say (pronunciation), type (name, place, technique, term)` |
| `script.json` | `scenes[id, place, time, mood]`; `beats[id, scene, panels[], function, action]`; `lines[id, text_ids[], beat, speaker, source_text, source_lang, text_en, emotion, cut]` |
| `shots.yaml` | The skill's `anime.yaml`, plus per shot: `source {page, panels, crop}, lines[], key, risk, tier, template, params, art` |

Ids are made from the page and the content of the crop, not from a counter, so inserting a panel does not move corrections to another shot.

## 4. Stages

| # | Stage | Done when | If it fails |
|---|---|---|---|
| 1 | Ingest | Every page opens, is numbered and has a direction | A corrupt page is named and skipped only if I agree |
| 2 | Read | Every text has a kind, order and panel; every panel has an order | No panel found: the page becomes one panel and is marked for review |
| 3 | Cast | Every speaker has a card, crops and one English voice | Unknown speakers get stable names such as `girl_a` |
| 4 | English script | Every voiced text is in exactly one line; every line passes section 6 | Lines without English wait for me |
| 5 | Shot plan | Plan is valid; every line and beat is in a shot; every action has an end state | The error names the shot and the field |
| – | Review page | I press Approve. `--yes` skips this for test runs | – |
| 6 | Art | No lettering left in bubbles; layers exist; original pixels unchanged outside filled areas | Simpler layers, then tier C |
| 7 | Animate | Every shot has a clip with the right size, frame rate and exact frame count | Tier drops: section 5 |
| 8 | Sound | Every line has audio; loudness is right | A failed effect is left out and listed |
| 9 | Edit | One MP4, SRT and thumbnail | Earlier files are kept |
| 10 | Check | Section 8 passes | Only failed shots are made again, twice at most |

A check that could not run reports `unchecked`, never `ok`.

**Reading without a model.** Panels, text and order come from local models and rules. Speaker and emotion stay empty and I fill them in on the review page. The film still works.

**Timing.** Speech sets shot length: 0.20 s before the first line, 0.18 s between lines, 0.30 s after the last. A shot without speech lasts 1.6 to 4 s. Long shots split at a natural pause.

## 5. Animation

### Choosing a tier

The skill's difficulty rubric (0 to 18) scores each shot.

| Tier | When |
|---|---|
| **A** AI video on Kaggle | I turned it on, the shot is marked `key`, it scores 11 or less, lasts 5 s or less, its keyframe is approved and quota is left. At most one shot in six |
| **B** Blender | The default |
| **C** `render.py` | Drafts, held shots without a cut-out, and the fallback |

A shot that fails twice in its tier drops to the next: A to B to C. `shots.yaml` keeps the planned tier; the state file keeps the tier used and why. The report counts dropped shots, so a fallback is never hidden.

### Blender contract

- The app writes `job.json` and starts one Blender for each shot. The result is a numbered PNG sequence, then a clip.
- Always: `--background --factory-startup --gpu-backend vulkan --python-exit-code 1`. EEVEE, *Standard* transform, emission materials, few samples, uncompressed PNG.
- Existing valid frames are kept, so a stopped shot continues at the missing frame. Damaged frames are found and made again.
- No Grease Pencil and no MCP server in the app. Scripts live in `blender/` and share no code with the app.

| Template | Does |
|---|---|
| `parallax` | Layers at different depths, real camera |
| `depth_plate` | Background bent by a depth map |
| `cutout` | Character on a bendable mesh with bones: breath, head, hair, cloth |
| `face` | Mouth closed, half, open; blinks. Only when the face is big enough and the points are known |
| `fx` | Speed lines, impact frames, shake, smear, drawn strokes, all as meshes |
| `weather` | Rain, snow, embers, dust, smoke |
| `light` | Glow, rays, flicker, tint |
| `set3d` | Simple room or street when a camera move needs real space |

### Anime timing

Characters on 2s or 3s, camera and impacts on 1s. An action has anticipation (0.2-0.6 s), 2 to 4 drawings of travel, a hold on contact (2-6 frames) and a settle (0.3-1.0 s). Every shot has something held and something alive.

### Faithful art

- Outside filled lettering and extended edges, a still frame must match the source within 2 of 255 after scaling.
- Extended areas never overlap original pixels, except for a seam of 1.5% of the short side.
- Cut-outs use straight-to-premultiplied alpha and cleaned edge colours. The halo check compares the edge ring with the art on both sides.

## 6. English only

1. **Text gate.** `text_en` must exist, contain a Latin letter, and contain no letter from any other script. That covers Japanese, Korean, Chinese and Devanagari.
2. **One door.** The voice engine accepts only a line object that passed the gate. There is no function that speaks a plain string.
3. **Voices.** Only names starting `af_`, `am_` (American) and `bf_`, `bm_` (British). Others are rejected when the settings load. There is no language setting.
4. **Drawn sound words** become effects through a lookup table. They have no route to the voice engine.
5. **Gasps, laughs, shouts** are neutral effects. Music has no words. Crowd ambience is made by code without speech. Sound from video models is thrown away when the clip arrives.
6. **Translation** gives natural spoken English that fits the character and the time, about 2.5 words a second, using the glossary.
7. **Proof.** Whisper listens to the finished voice track without being told the language. Every 30-second part must be English. Word error rate is reported for the film and for each line. A line fails above 20%, or on any wrong word if it has three words or fewer. All failed lines are listed.

## 7. Sound and picture

24 frames a second, 1920 x 1080 (draft 1280 x 720), H.264, yuv420p, BT.709, AAC 48 kHz. -14 LUFS ±1, peak below -1 dBTP. Music and ambience drop at least 8 dB under speech. Subtitles come from `text_en`, two lines at most, clear of faces where possible.

## 8. Targets

Measured on the test pages. Real numbers are reported, including misses.

| Check | Target |
|---|---|
| Panel order | ≥ 95% |
| Characters read, clean English lettering | ≥ 95% |
| Right speaker before my corrections, with a hosted reader | ≥ 90% |
| Dialogue lines missing | 0 |
| Non-English lines | 0 |
| Speech and subtitle offset | ≤ 100 ms |
| Film length against plan | ≤ 2% |
| Black or frozen parts not in the plan | 0 |
| Every shot opened and looked at | 100% |

Numbers cannot judge everything. Before a milestone is called done, frames of every shot are opened to look for leftover lettering, halos, cropped faces, broken joints, drifting art and a slideshow feeling.

## 9. Errors, memory, long jobs

- Every error has a code, a plain sentence, whether a retry can help, and what to do next.
- Below 2.5 GB of free memory the app warns and says which programs use the most. Below 1.2 GB heavy work waits. Models are loaded one at a time in a program that exits.
- Pages are handled one at a time, so a 60-page chapter needs no more memory than a short one.
- Closing the window, sleep or a crash loses at most the frame in progress.

## 10. Honest limits

- The comic is flat art. Characters can breathe, turn slightly, blink, talk, lean and slide. They cannot walk, turn round or show a side that was never drawn, except in tier A.
- Your Blender test used characters built in 3D for that film. Panels from a comic will look more like a very good motion comic than like that test.
- Tier A clips are 832 x 480 before enlarging, so they look softer than the shots around them.
- Tightly cropped panels leave little art to move the camera across.
