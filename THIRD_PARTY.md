# Third-party work

## Copied code

| Folder | From | Licence | Changes |
|---|---|---|---|
| `src/animecreator/vendor/anime_director/` | The `anime-director` skill, folder `scripts`: `render.py`, `ad_common.py`, `soundtrack.py`, `tts.py`, `qc.py`, `validate_plan.py` | MIT, see `LICENSE` and `NOTICE.md` in that folder | none |

## Figures for scenes of their own (`figures/`)

| File | From | Licence | Changes |
|---|---|---|---|
| `figures/parts/dragon.glb` | [Mesh2Motion](https://github.com/Mesh2Motion/mesh2motion-app), commit 342da14, `static/assets/dragon/model.glb` | CC0 1.0 for models, rigs and animations, see `figures/parts/LICENSE-CC0-mesh2motion.md` | none |
| `figures/parts/trex.glb`, `sword_F.glb`, `halberd.glb`, `hammer_C.glb`, `spear_A.glb`, `staff_A.glb` | the same project | CC0 1.0 | none |
| `figures/parts/lizard.npz` | movements of the same project | CC0 1.0 | turned into numbers by `figures/moves.py` |
| `figures/parts/people.npz`, `dragon.npz` | 19 human and 11 dragon movements of the same project | CC0 1.0 | turned into numbers by `figures/moves.py` |
| `figures/parts/Base_Male.vrm` (not in git, 17 MB) | VRoid Project, base model. Copied from the user's own project VVVV | CC0, written in the file itself | none |
| `figures/people.py`, `figures/acting.py` | the user's own project VVVV | the user's | shortened, made general |

Making a new person needs the VRM add-on for Blender. It runs inside Blender and is not shipped here.

## Recipes

No code was copied, but these were followed: how pictures are prepared for the text models, from the model card of [Kellenok/PP-OCRv6_manga](https://huggingface.co/Kellenok/PP-OCRv6_manga) (Apache-2.0) and from [ogkalu2/comic-translate](https://github.com/ogkalu2/comic-translate) (Apache-2.0, commit bafc1af). The light that a swung blade leaves in the air follows the effect notes of [img2threejs](https://github.com/img2threejs/img2threejs) (Apache-2.0).

## Models

Listed with licences, sources and checksums in `models/manifest.json`. They are downloaded by the user and are not part of this repository.

## Test comic

*Pepper&Carrot*, episode 14 "The Dragon's Tooth", by David Revoy, [www.peppercarrot.com](https://www.peppercarrot.com), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Translations by the Pepper&Carrot contributors. AnimeCreator's test films are adaptations: lettering removed, frames extended, and movement, voices and sound added. The pages are downloaded for testing and are not part of this repository.

## Separate programs

Blender (GPL) and FFmpeg (GPL build) are run as separate programs and are not shipped here.

The voice engine and the program that listens live in their own Python, `tools/voice`. Kokoro's text-to-sound step uses phonemizer and eSpeak NG (both GPL), so the app never imports them: it starts `voice_worker.py` and `listen_worker.py` as separate programs and talks to them through files. They are installed by `setup.ps1` and are not shipped here.
