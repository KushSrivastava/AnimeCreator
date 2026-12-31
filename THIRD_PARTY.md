# Third-party work

## Copied code

| Folder | From | Licence | Changes |
|---|---|---|---|
| `src/animecreator/vendor/anime_director/` | The `anime-director` skill, folder `scripts`: `render.py`, `ad_common.py`, `soundtrack.py`, `tts.py`, `qc.py`, `validate_plan.py` | MIT, see `LICENSE` and `NOTICE.md` in that folder | none |

## Recipes

No code was copied, but these were followed: how pictures are prepared for the text models, from the model card of [Kellenok/PP-OCRv6_manga](https://huggingface.co/Kellenok/PP-OCRv6_manga) (Apache-2.0) and from [ogkalu2/comic-translate](https://github.com/ogkalu2/comic-translate) (Apache-2.0, commit bafc1af).

## Models

Listed with licences, sources and checksums in `models/manifest.json`. They are downloaded by the user and are not part of this repository.

## Test comic

*Pepper&Carrot*, episode 14 "The Dragon's Tooth", by David Revoy, [www.peppercarrot.com](https://www.peppercarrot.com), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Translations by the Pepper&Carrot contributors. AnimeCreator's test films are adaptations: lettering removed, frames extended, and movement, voices and sound added. The pages are downloaded for testing and are not part of this repository.

## Separate programs

Blender (GPL) and FFmpeg (GPL build) are run as separate programs and are not shipped here.

The voice engine and the program that listens live in their own Python, `tools/voice`. Kokoro's text-to-sound step uses phonemizer and eSpeak NG (both GPL), so the app never imports them: it starts `voice_worker.py` and `listen_worker.py` as separate programs and talks to them through files. They are installed by `setup.ps1` and are not shipped here.
