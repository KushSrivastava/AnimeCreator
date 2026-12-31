# What costs nothing, and where it stops

Checked on 31 December 2026. Free plans change, so the app reads its limits from settings and stops at them.

**The rule in code:** every hosted service must be in an allow-list *and* show a known price of zero. An unknown price counts as paid and is blocked. Nothing switches to another service silently.

## 1. Everything that could cost money

| Need | Usual paid tool | What we use | Limit | At the limit |
|---|---|---|---|---|
| Read panels, bubbles, text | Vision API | ONNX models on the laptop | None | – |
| Understand the page: speakers, action, emotion | GPT, Claude or Gemini API | One of the four readers in section 2 | See section 2 | Falls back to rules and your corrections. The film can still be finished |
| Translate Japanese, Korean, Chinese | DeepL, GPT | The same readers | See section 2 | Lines wait on the review page. An untranslated line blocks the voice stage; it is never spoken |
| Remove lettering, fill art | Photoshop, Flux | LaMa on the laptop | None | – |
| Extend a panel to 16:9 | Image model | Mirrored and blurred edges, or LaMa for narrow strips. Original pixels are always pasted back | Wide gaps look plain | The shot is framed tighter instead |
| Cut out characters | Remove.bg | ISNet anime model on the laptop | Fine hair is imperfect | Fix the mask, or use the shot without a cut-out |
| Animate most shots | After Effects, Live2D | Blender on the laptop | Time: see `AUDIT.md` section 4 | Slower shots drop to tier C |
| Animate key shots | Kling, Veo, Runway | AnimeGen-I2V or Wan 2.2 5B on Kaggle | About 30 GPU hours a week | The shot is made in Blender |
| English voices | ElevenLabs | Kokoro on the laptop | None. Little emotion | – |
| Expressive voices | ElevenLabs | Qwen3-TTS or Chatterbox Turbo on Kaggle | Same Kaggle hours | Kokoro |
| Sound effects | Epidemic Sound | Made by code, CC0 recordings, MOSS-SoundEffect v2 on Kaggle | Same Kaggle hours | Sounds made by code |
| Music | Suno | Made by code: instrumental, six moods | Simple music | Your own file, if you have the rights |
| Prove the voice is English | Paid transcription | Whisper small on the laptop | None | – |
| Edit, subtitles, loudness | Premiere | FFmpeg | None | – |

## 2. The four page readers

You choose one in the settings. **Hosted readers are off until you turn them on for a project.**

| Reader | Cost | Limit found | Privacy |
|---|---|---|---|
| **Claude Code** (this session reads the pages you ask it to) | Uses the plan you already have | Your plan's limits | Pages go to Anthropic under your account's terms |
| **Gemini free tier** | $0 | Google does not publish the daily number for the normal models; it is shown in your AI Studio account. The app starts with a limit of 20 requests a day until you enter yours | **Google may use what you send on the free tier to improve its products.** Use it for free comics, not for unpublished pages |
| **OpenRouter `:free`** | $0 | 20 requests a minute, 50 a day without buying credits. Five free models accept pictures today | Depends on the company behind each model. Some keep or train on input |
| **Ollama** | $0 | None | Nothing leaves the laptop. With 8 GB of memory only a small model fits, so expect many corrections |

Keep the Gemini key on a Google project **without billing**. I cannot see from the app whether a project has billing, so this part is up to you.

A 20-page chapter read in groups of 4 pages needs about 5 to 10 requests, so even the small limits are enough for a chapter.

## 3. Kaggle

- **Quota:** Kaggle's page says 30 GPU hours a week, "sometimes higher". The session limit is reported as 9 or 12 hours, and the pages disagree. We read the real numbers in your account at M3.
- **You need:** an account with a verified phone number. You create it and put the key in place yourself.
- **Private:** notebooks and datasets are created as private, and the app checks this before it uploads a picture.
- **Storage:** AnimeGen Q4 with its text encoder and 4-step LoRA is about 25 GB. It goes into one private dataset, so it is not downloaded in each run.
- **Not proven:** nobody I found has published a time for this model on Kaggle's T4. M3 measures it before you decide how many key shots a week make sense.

## 4. What cannot be free

- **Studio-quality movement in every shot.** Full AI video for a whole chapter needs a strong graphics card for many hours. We use it for a few shots only.
- **Drawing new poses that stay true to the character.** Free tools that do this either change the art or need more memory than we have.
- **Actor-quality emotion.** The free voices are clear, not great actors.
- **Lip movement that matches every sound.** We do open, half-open and closed mouths from the loudness of the voice.
- **Speed.** A chapter takes hours, not minutes. The queue continues after a restart, so it can run overnight.
