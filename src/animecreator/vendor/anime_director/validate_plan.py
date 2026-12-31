#!/usr/bin/env python3
"""Check anime.yaml before spending a single render. Deterministic, instant, free.

    python validate_plan.py anime.yaml [--strict]

ERROR  the build would fail or the film would be wrong.   WARN  a directing problem worth a decision.
Where a finding predicts a known failure, it carries the F-code from references/failure-modes.md.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

from ad_common import SHOT_ID, SKILL_ROOT, is_moving, key, load_plan, need, timeline

SIZES = ["EWS", "WS", "MLS", "MS", "MCU", "CU", "ECU"]
SOUP = re.compile(r"\b(masterpiece|best quality|8k|4k|ultra[- ]?(detailed|hd|realistic)|hyper[- ]?realistic|award[- ]winning|stunning|epic|breathtaking|trending on \w+|cinematic|amazing)\b", re.I)
STUDIOS = re.compile(r"\b(ghibli|kyoto animation|kyoani|ufotable|mappa|wit studio|studio trigger|madhouse|toei|disney|pixar|dreamworks|naruto|one piece|dragon ?ball|demon slayer|attack on titan|jujutsu|pokemon|sailor moon|evangelion|totoro)\b", re.I)
EMOTION = re.compile(r"\b(he|she|they) (is|feels?|looks?|seems?|are) (sad|angry|afraid|scared|happy|nervous|anxious|lonely|defeated|determined)\b", re.I)
ASL = {"action": (1.0, 3.0), "shonen": (1.0, 3.0), "thriller": (2.0, 5.0), "drama": (3.0, 7.0), "slice-of-life": (4.0, 8.0), "romance": (3.0, 7.0), "comedy": (2.0, 5.0),
       "horror": (3.0, 8.0), "mecha": (1.5, 4.0), "dark-fantasy": (2.5, 6.0), "seinen-noir": (3.0, 7.0), "explainer": (2.0, 6.0)}


def lens_names() -> list[str]:
    import yaml
    f = SKILL_ROOT / "references" / "director-registry.yaml"
    if not f.exists():
        return []
    return [d["name_en"] for d in yaml.safe_load(f.read_text(encoding="utf-8"))["directors"]]


def check(plan: dict, base: Path) -> tuple[list[str], list[str]]:
    from render import ACTIONS, CAMERA_MOVES, FX, PROPS
    from soundtrack import BEDS, MOODS, SFX
    err, warn = [], []
    P, shots = plan["project"], plan["shots"]
    w, h = P["size"]
    if w % 2 or h % 2:
        err.append(f"project.size {w}x{h}: both numbers must be even")
    if P["fps"] not in (12, 24, 25, 30, 48, 60):
        warn.append(f"project.fps {P['fps']} is unusual; anime timing assumes 24")
    lens = P.get("lens", "none")
    if isinstance(lens, list):
        err.append("project.lens: one director lens at a time; pick the one that serves the turn of the scene")
    elif lens not in (None, "none"):
        import yaml
        ids = [d["id"] for d in yaml.safe_load((SKILL_ROOT / "references" / "director-registry.yaml").read_text(encoding="utf-8"))["directors"]]
        if lens not in ids:
            err.append(f"project.lens '{lens}' is not in references/director-registry.yaml")
    seen, names = set(), lens_names()

    def words(where, text):
        if not text:
            return
        if m := SOUP.search(text):
            warn.append(f"{where}: '{m.group(0)}' tells a model nothing. Replace it with something visible (references/prompt-lexicon.md)")
        if m := STUDIOS.search(text):
            err.append(f"{where}: names '{m.group(0)}'. Describe the method (line, light, layers, timing), never a studio, title or character")
        for n in names:
            if re.search(rf"\b{re.escape(n)}\b", text, re.I):
                err.append(f"{where}: director's name '{n}' inside a generation prompt. Write out the lens's visible choices instead")
        if m := EMOTION.search(text):
            warn.append(f"{where}: '{m.group(0)}' is an emotion, not behaviour. Say what the body does (F4)")

    def file_ok(where, f):
        if f and not (base / f).exists():
            err.append(f"{where}: file not found: {f}")

    for who, c in plan["cast"].items():
        if not isinstance(c, dict):
            err.append(f"cast.{who}: needs a mapping with at least 'identity'")
            continue
        if c.get("rig"):
            file_ok(f"cast.{who}.rig", c["rig"])
        n = len(str(c.get("identity", "")).split())
        if not n:
            warn.append(f"cast.{who}: no identity string; the character cannot be held on-model outside the rig (F1)")
        elif n > 70:
            warn.append(f"cast.{who}: identity string is {n} words; 30-50 holds better")
    for a in plan.get("art") or []:
        words(f"art {a.get('out')}", a.get("prompt", ""))
        if not a.get("out") or not a.get("prompt"):
            err.append("art: every entry needs 'out' and 'prompt'")

    prev = None
    for i, s in enumerate(shots):
        sid = str(s.get("id", f"#{i + 1}"))
        if not SHOT_ID.match(sid):
            err.append(f"{sid}: shot ids are SH01, SH02 or SH04a")
        if sid in seen:
            err.append(f"{sid}: duplicate id")
        seen.add(sid)
        dur = s.get("dur")
        if dur != "auto" and (not isinstance(dur, (int, float)) or dur <= 0):
            err.append(f"{sid}: dur must be seconds > 0, or 'auto' to fit the dialogue")
            dur = 3
        d = 3.0 if dur == "auto" else float(dur)
        if not s.get("function"):
            err.append(f"{sid}: no story function. A shot without one is deleted, not improved")
        b = s.get("blocking") or {}
        if not isinstance(b, dict) or not b.get("end"):
            warn.append(f"{sid}: blocking has no end state (F5)")
        if s.get("size") and s["size"] not in SIZES:
            err.append(f"{sid}: size '{s['size']}' is not one of {' '.join(SIZES)}")
        for f in ("size", "lens", "light"):
            if not s.get(f):
                warn.append(f"{sid}: '{f}' is undecided")
        cad = s.get("cadence", P["cadence"])
        if cad not in (1, 2, 3, 4):
            err.append(f"{sid}: cadence must be 1, 2, 3 or 4 (drawings held for that many frames)")
        cam = s.get("camera") or {}
        cam = {"move": cam} if isinstance(cam, str) else cam
        mv = cam.get("move", "locked")
        if mv not in CAMERA_MOVES:
            err.append(f"{sid}: camera move '{mv}' unknown. One of: {', '.join(CAMERA_MOVES)}")
        words(f"{sid} motion_prompt", s.get("motion_prompt", ""))
        layers = s.get("layers") or []
        if not layers:
            err.append(f"{sid}: no layers, so nothing to draw")
        moving = mv != "locked" or any(f.get("type") not in ("vignette", "letterbox", "tint", "blur", "glow") for f in s.get("fx") or [])
        subject = False
        for L in layers:
            for k in ("src", "clip"):
                file_ok(sid, L.get(k))
            for f in (L.get("sprites") or {}).values():
                file_ok(sid, f)
            if "clip" in L:
                subject = moving = True
            if any(is_moving(v) for v in (L.get("anim") or {}).values()):
                moving = True
            if "rig" in L:
                subject = True
                c = plan["cast"].get(L["rig"])
                if not c or not c.get("rig"):
                    err.append(f"{sid}: cast member '{L['rig']}' has no rig")
                acts = L.get("action", "idle")
                for a in [k[1] for k in acts] if isinstance(acts, list) else [acts]:
                    if a not in ACTIONS:
                        err.append(f"{sid}: action '{a}' unknown. One of: {', '.join(ACTIONS)}")
                    elif a != "still":
                        moving = True
                for pr in (L.get("props") or {}).values():
                    if pr not in PROPS and not Path(pr).exists():
                        err.append(f"{sid}: prop '{pr}' unknown. One of: {', '.join(PROPS)}")
        if not moving:
            warn.append(f"{sid}: nothing moves; this will read as a slide (F2). Give it a body action, an environmental motion or one camera move")
        for f in s.get("fx") or []:
            if f.get("type") not in FX:
                err.append(f"{sid}: fx '{f.get('type')}' unknown. One of: {', '.join(FX)}")
        for c in s.get("sfx") or []:
            if c.get("file"):
                file_ok(sid, c["file"])
            elif c.get("kind") not in SFX:
                err.append(f"{sid}: sfx '{c.get('kind')}' unknown. One of: {', '.join(SFX)}")
            if dur != "auto" and float(c.get("at", 0)) >= d:
                warn.append(f"{sid}: sfx '{c.get('kind') or c.get('file')}' at {c['at']}s lands after the shot ends")
        onscreen = {L["rig"] for L in layers if "rig" in L}
        for l in s.get("dialogue") or []:
            if l.get("who") not in plan["cast"]:
                err.append(f"{sid}: speaker '{l.get('who')}' is not in cast")
            elif l["who"] not in onscreen and not l.get("offscreen") and not any(L.get("who") == l["who"] for L in layers):
                warn.append(f"{sid}: {l['who']} speaks but is not in frame; add 'offscreen: true' if that is meant")
            need_s = float(l.get("at", 0)) + len(l.get("text", "")) / 14
            if dur != "auto" and need_s > d + 0.2:
                warn.append(f"{sid}: line needs about {need_s:.1f}s but the shot is {d:g}s; the build will stretch the shot to fit")
        if prev:
            a, b2 = prev.get("size"), s.get("size")
            same_cast = {L.get("rig") for L in prev.get("layers") or [] if "rig" in L} == onscreen and onscreen
            if a in SIZES and b2 in SIZES and same_cast and abs(SIZES.index(a) - SIZES.index(b2)) < 2 and prev.get("angle") == s.get("angle") and not s.get("match_cut"):
                warn.append(f"{prev['id']}->{sid}: {a} to {b2} of the same subject at the same angle is a jump cut. Change size by two steps or the angle by 30 degrees, or set match_cut: true")
            side = lambda q: {L["rig"]: key((L.get("anim") or {}).get("x"), 0, (L.get("pos") or [0.5])[0]) for L in q.get("layers") or [] if "rig" in L}
            pa, pb = side(prev), side(s)
            both = [k for k in pa if k in pb]
            if len(both) >= 2 and (pa[both[0]] - pa[both[1]]) * (pb[both[0]] - pb[both[1]]) < 0 and not s.get("axis_break"):
                warn.append(f"{prev['id']}->{sid}: {both[0]} and {both[1]} swap sides; that crosses the 180-degree line (F7). Set axis_break: true if it is the point")
            if all(q.get("camera") not in (None, {}, "locked") and (q["camera"] if isinstance(q["camera"], str) else q["camera"].get("move")) == mv for q in (prev,)) and mv not in ("locked", "drift") and not s.get("match_cut"):
                warn.append(f"{prev['id']}->{sid}: same camera move twice running; it will feel automatic")
        prev = s
    au = plan.get("audio") or {}
    if au.get("bed", "room") not in BEDS:
        err.append(f"audio.bed '{au['bed']}' unknown. One of: {', '.join(BEDS)}")
    ms = au.get("music") if isinstance(au.get("music"), list) else [au.get("music")]
    for m in filter(None, ms):
        mood = m if isinstance(m, str) else m.get("mood")
        if mood and mood not in MOODS:
            err.append(f"audio.music mood '{mood}' unknown. One of: {', '.join(MOODS)}")
    if not err and all(isinstance(s.get("dur"), (int, float)) for s in shots):
        total = sum(s["dur"] for s in shots)
        asl, g = total / len(shots), str(P.get("genre", ""))
        if g in ASL and not ASL[g][0] <= asl <= ASL[g][1] and lens in (None, "none"):
            warn.append(f"average shot length {asl:.1f}s is outside {g}'s usual {ASL[g][0]:g}-{ASL[g][1]:g}s")
        t = P.get("target_seconds")
        if t and abs(total - t) > max(1.0, 0.1 * t):
            warn.append(f"shots add up to {total:.1f}s against a target of {t}s")
        if len(shots) > 3 and len({round(s["dur"], 1) for s in shots}) == 1:
            warn.append("every shot is the same length; a cut needs a shape, not a pulse")
    return err, warn


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("plan")
    p.add_argument("--strict", action="store_true", help="warnings fail too")
    a = p.parse_args()
    plan, base = load_plan(a.plan)
    err, warn = check(plan, base)
    for e in err:
        print("ERROR", e)
    for w in warn:
        print("WARN ", w)
    secs = sum(s["dur"] for s in plan["shots"] if isinstance(s.get("dur"), (int, float)))
    print(f"{len(plan['shots'])} shots, {secs:.1f}s planned: {len(err)} error(s), {len(warn)} warning(s)")
    raise SystemExit(1 if err or (a.strict and warn) else 0)


if __name__ == "__main__":
    main()
