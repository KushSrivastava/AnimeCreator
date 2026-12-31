"""Looks into finished clips, so that a short or broken one is never taken for a good one."""
import json
import subprocess
from pathlib import Path

from animecreator import ROOT

BIN = ROOT / "tools" / "ffmpeg" / "bin"


def about(clip: Path) -> tuple[int, str]:
    """How many frames a clip holds, and the note it was made with. An unreadable clip holds none."""
    done = subprocess.run([str(BIN / "ffprobe.exe"), "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                           "stream=nb_read_packets:format_tags=comment", "-of", "json", str(clip)], capture_output=True, encoding="utf-8", errors="replace")
    said = json.loads(done.stdout or "{}") if done.returncode == 0 else {}
    frames = [int(stream.get("nb_read_packets", 0)) for stream in said.get("streams", [])]
    return frames[0] if frames else 0, said.get("format", {}).get("tags", {}).get("comment", "")
