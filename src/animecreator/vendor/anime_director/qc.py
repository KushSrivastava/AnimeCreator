#!/usr/bin/env python3
"""Measure a finished film against its plan, and lay every shot out on a contact sheet to be looked at.

    python qc.py build/FILM.mp4 build/plan.resolved.yaml

Numbers catch what eyes miss (loudness, stray black frames, a shot that never moves). They cannot tell you that a
hand is wrong or that a joke does not land: open contact_sheet.png as well.
"""
from __future__ import annotations

import argparse
import re
import subprocess
from pathlib import Path

from ad_common import ffmpeg_exe, load_plan, need, timeline

np = need("numpy")
cv2 = need("cv2", "opencv-python-headless")


def report(video: Path, plan: dict, out: Path) -> bool:
    fps, tl = plan["project"]["fps"], timeline(plan)
    cap = cv2.VideoCapture(str(video))
    W, H = int(cap.get(3)), int(cap.get(4))
    want = {}
    for s, at, n in tl:
        last = max(0, n - 3 - int(s.get("fade_out", 0)))          # look at the picture, not at the fade
        head = re.search(r"(?:fade|dissolve|whip)\w*\s+(\d+)", str(s.get("transition", "")))
        for j, f in enumerate((min(last, max(2, int(n * 0.08), int(head.group(1)) if head else 0)), min(last, n // 2), last)):
            want[at + f] = (s["id"], j)
    cells, stats, prev, i, cur = {}, {s["id"]: {"d": [], "dark": 0, "n": n} for s, _, n in tl}, None, 0, 0
    while True:
        ok, f = cap.read()
        if not ok:
            break
        while cur + 1 < len(tl) and i >= tl[cur + 1][1]:
            cur, prev = cur + 1, None
        g = cv2.cvtColor(cv2.resize(f, (160, max(2, 160 * H // W)), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        st = stats[tl[cur][0]["id"]]
        st["dark"] += g.mean() < 3
        if prev is not None:
            st["d"].append(float(cv2.absdiff(g, prev).mean()))
        prev = g
        if i in want:
            cells[want[i]] = cv2.resize(f, (320, 320 * H // W) if W >= H else (180, 180 * H // W), interpolation=cv2.INTER_AREA)
        i += 1
    bad, note = [], []
    total = tl[-1][1] + tl[-1][2]
    if abs(i - total) > 2:
        bad.append(f"length: {i} frames, plan says {total}")
    for s, at, n in tl:
        st, sid = stats[s["id"]], s["id"]
        d = np.array(st["d"] or [0])
        moved = float((d > 0.05).mean())
        if d.max() < 0.12:
            bad.append(f"{sid}: F2, the picture never changes")
        elif d.mean() < 0.06 and n > fps * 2.5:
            note.append(f"{sid}: very still ({moved:.0%} of frames change). Fine for a deliberate hold, F2 otherwise")
        fade = "fade" in str(s.get("transition", "")) or s.get("fade_out")
        if st["dark"] > (fps * 0.8 if fade else 2) and s.get("background") != "#000000":
            bad.append(f"{sid}: {st['dark']} black frames")
    p = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", str(video), "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True, errors="replace")
    tail = p.stderr[p.stderr.rfind("Summary:"):]
    lufs, peak = re.search(r"I:\s+(-?[\d.]+|-inf) LUFS", tail), re.search(r"Peak:\s+(-?[\d.]+|-inf) dBFS", tail)
    lufs, peak = (float(x.group(1)) if x else None for x in (lufs, peak))
    if lufs is None:
        bad.append("no audio track")
    else:
        if not -16 <= lufs <= -13:
            note.append(f"loudness {lufs} LUFS; -14 is the online target")
        if peak > -0.9:
            bad.append(f"true peak {peak} dBTP; keep it at or below -1")
    # contact sheet: first / middle / last of every shot
    if cells:
        ch, cw = next(iter(cells.values())).shape[:2]
        cols = 2 if W >= H else 4
        rows = (len(tl) + cols - 1) // cols
        sheet = np.full((rows * (ch + 26) + 6, cols * (cw * 3 + 22) + 6, 3), 30, np.uint8)
        for k, (s, at, n) in enumerate(tl):
            x, y = 6 + (k % cols) * (cw * 3 + 22), 6 + (k // cols) * (ch + 26)
            cv2.putText(sheet, f"{s['id']}  {at / fps:.1f}s  {n / fps:.1f}s  {s.get('size', '')}  {str(s.get('function', ''))[:60]}".encode("ascii", "replace").decode(), (x, y + 13), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (230, 230, 230), 1, cv2.LINE_AA)
            for j in range(3):
                if (s["id"], j) in cells:
                    sheet[y + 19:y + 19 + ch, x + j * (cw + 4):x + j * (cw + 4) + cw] = cells[(s["id"], j)]
        cv2.imencode(".png", sheet)[1].tofile(str(out / "contact_sheet.png"))
    lines = [f"# QC: {video.name}", "", f"- {W}x{H}, {fps} fps, {i / fps:.2f}s, {len(tl)} shots, average shot {i / fps / len(tl):.1f}s", f"- loudness {lufs} LUFS, true peak {peak} dBTP", ""]
    lines += ["## Must fix", *[f"- {b}" for b in bad]] if bad else ["Measured checks pass."]
    if note:
        lines += ["", "## Decide", *[f"- {n}" for n in note]]
    lines += ["", "## Look at contact_sheet.png and answer", "- Does every shot show what its function line claims?", "- Is anyone cut off, floating, overlapping text, or on the wrong side of the line?",
              "- Does light come from the same side in every shot of the scene?", "- With the sound off, does the story still read?"]
    (out / "qc_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for l in lines[2:4] + [f"  MUST FIX {b}" for b in bad] + [f"  DECIDE   {n}" for n in note]:
        print("  " + l.lstrip("- "))
    return not bad


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("video")
    p.add_argument("plan")
    a = p.parse_args()
    plan, _ = load_plan(a.plan)
    raise SystemExit(0 if report(Path(a.video), plan, Path(a.video).resolve().parent) else 2)


if __name__ == "__main__":
    main()
