"""All stages from pages to film, in order. Importing this module makes them known to `stages`."""
from animecreator import check, edit, files, ingest, jobs, retakes, stages, timeline
from animecreator.animate import stage as animate
from animecreator.art import stage as art
from animecreator.read import stage as read
from animecreator.review import server as review
from animecreator.sound import mix, voice
from animecreator.story import cast, script, shots

ORDER = (ingest.STAGE, read.STAGE, cast.STAGE, script.STAGE, voice.STAGE, art.STAGE, shots.STAGE, animate.STAGE, mix.STAGE, edit.STAGE, check.STAGE)
stages.STAGES.update({stage.name: stage for stage in ORDER})

DOES = {"ingest": "take in the pages", "read": "find panels and lettering", "cast": "who is who", "script": "English lines", "voice": "speak the lines", "art": "prepare the drawings", "shots": "plan the shots",
        "animate": "animate every shot", "sound": "effects, music and mix", "edit": "put the film together", "check": "look and listen"}
OK, FAILED, WAITING = 0, 1, 3                           # what the command gives back
SHOWN = 5                                               # so many problems of the reading are printed


def _say(name: str, result: stages.StageResult) -> None:
    long = f"{result.seconds:.0f} s" if result.seconds else ""
    print(f"  {name:<8} {DOES[name]:<28} {result.status:<10} {long}", flush=True)
    if result.note:
        print(f"    {result.note}", flush=True)
    if result.error:
        print(f"\n{result.error['message']}\n{result.error['next_step']}".rstrip(), flush=True)


def _told(project, name: str) -> tuple[list[str], str]:
    """What a person should know after a stage, and the file with the rest of it."""
    if name == "read":
        return read.told(project), "read.json"
    if name == "cast" and (project.folder / "reading.json").exists():
        return files.read_json(project.folder / "reading.json")["problems"], "reading.json"
    if name == "script":
        return script.told(project), "script.json"
    if name == "art" and (project.folder / "art").exists():
        return art.told(project), "out/report.json"
    return [], ""


def one(project, name: str, force: bool = False) -> int:
    result = stages.run(project, name, force)
    _say(name, result)
    if result.status in ("done", "skipped"):
        found, place = _told(project, name)
        for problem in found[:SHOWN]:
            print(f"    {problem}", flush=True)
        if len(found) > SHOWN:
            print(f"    and {len(found) - SHOWN} more in {project.folder / place}", flush=True)
    return {"failed": FAILED, "waiting": WAITING}.get(result.status, OK)


def make(project, yes: bool = False) -> int:
    """Run everything that is not finished. It stops where a person is needed, and goes on from there the next time."""
    with jobs.only_one(project.folder):
        for stage in ORDER[:ORDER.index(animate.STAGE)]:
            if code := one(project, stage.name):
                return code
        if problems := shots.check(project):            # a correction of the plan is not a new input of its stage
            print(f"\nThe shot plan does not work: {'; '.join(problems[:SHOWN])}.\nCorrect it in {project.folder / 'edits' / 'shots.json'} and run the command again.", flush=True)
            return FAILED
        times = timeline.of(project)
        if not yes and not review.is_approved(project):
            print(f"\nThe plan is ready: {len(times.shots)} shots, {len(times.lines())} lines, {int(times.seconds // 60)}:{int(times.seconds % 60):02} minutes.\nLook at them and approve them with: ac review {project.id}\nOr read the lines in {project.folder / 'script.json'} and the shots in "
                  f"{project.folder / 'shots.yaml'}.\nWrite changes into {project.folder / 'edits'}, because these two files are made again: script.json there with "
                  '{"lines": {"<id>": {"text_en": "..."}}}, or shots.json with {"shots": {"<id>": {"tier": "C"}}}.'
                  f"\nIf they are right, go on with: ac run {project.id} --yes{' --draft' if animate.is_draft(project) else ''}", flush=True)
            return WAITING
        for _ in range(retakes.MOST + 1):
            for stage in ORDER[ORDER.index(animate.STAGE):]:
                if code := one(project, stage.name):
                    break
            failed = code == FAILED and stage is check.STAGE
            if not failed or not (again := retakes.plan(project)):
                for hint in retakes.told(project)[:SHOWN] if failed else []:
                    print(f"  {hint}", flush=True)
                break
            for retake in again:
                print(f"  shot {retake.shot} was {retake.fault} and is {retake.what} ({retake.rung})", flush=True)
        if code == OK:
            _done(project)
        return code


def _done(project) -> None:
    report = files.read_json(project.folder / "out/report.json")
    print(f"\nThe film: {project.folder / files.read_json(project.folder / 'edit.json')['film']}")
    for finding in report["checks"]:
        if finding["status"] == "unchecked":
            print(f"Not checked: {finding['name']} ({'; '.join(finding['problems'])})")
    for note in report["notes"]:
        print(f"  {note}")
