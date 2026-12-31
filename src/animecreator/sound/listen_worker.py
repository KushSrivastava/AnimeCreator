"""Writes down what it hears with Whisper. Runs in its own Python (tools/voice) and shares no code with the app.

    python listen_worker.py job.json        {"model": folder, "wav": ..., "parts": [[start, end]], "out": ...}

Nobody tells it the language. For each part it says which language it heard, and the words with their times.
"""
import json
import os
import sys

import numpy as np
import soundfile
from faster_whisper import WhisperModel

RATE = 16000


def read(path: str) -> np.ndarray:
    """One channel at 16 kHz. What is too high for that rate is taken out first."""
    sound, rate = soundfile.read(path, dtype="float32", always_2d=True)
    sound = sound.mean(axis=1)
    if rate != RATE:
        if rate > RATE:
            at = np.arange(-96, 97)
            low = np.sinc(0.94 * RATE / rate * at) * np.hanning(195)[1:-1]
            sound = np.convolve(sound, low / low.sum(), "same")
        sound = np.interp(np.arange(int(len(sound) * RATE / rate)) * rate / RATE, np.arange(len(sound)), sound)
    return sound.astype(np.float32)


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as file:
        job = json.load(file)
    model, sound, heard = WhisperModel(job["model"], device="cpu", compute_type="int8", cpu_threads=6), read(job["wav"]), []
    for start, end in job["parts"]:
        part = sound[int(start * RATE):int(end * RATE)]
        language, sure, _ = model.detect_language(part)
        segments, _ = model.transcribe(part, language=language, beam_size=5, word_timestamps=True, condition_on_previous_text=False)
        words = [[word.word, round(start + word.start, 2), round(start + word.end, 2)] for segment in segments for word in segment.words or []]
        heard.append({"start": start, "end": end, "language": language, "sure": round(float(sure), 3), "words": words})
    with open(job["out"] + ".part", "w", encoding="utf-8") as file:
        json.dump(heard, file, ensure_ascii=False)
    os.replace(job["out"] + ".part", job["out"])
