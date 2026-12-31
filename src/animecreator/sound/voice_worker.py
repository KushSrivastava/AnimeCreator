"""Speaks lines with Kokoro. Runs in its own Python (tools/voice), because Kokoro uses eSpeak NG, which is GPL. It shares no code with the app.

    python voice_worker.py job.json        {"model": ..., "styles": ..., "lines": [{"say", "voice", "speed", "out"}]}
"""
import json
import os
import sys

import soundfile
from kokoro_onnx import Kokoro

if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as file:
        job = json.load(file)
    kokoro = Kokoro(job["model"], job["styles"])
    for line in job["lines"]:
        samples, rate = kokoro.create(line["say"], voice=line["voice"], speed=line["speed"], lang="en-gb" if line["voice"][0] == "b" else "en-us")
        soundfile.write(line["out"] + ".part", samples, rate, format="WAV", subtype="FLOAT")
        os.replace(line["out"] + ".part", line["out"])
