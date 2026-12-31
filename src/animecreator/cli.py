"""The `ac` command."""
import argparse
import os
import subprocess
import sys
import webbrowser
from pathlib import Path

from animecreator import ROOT, __version__, files, projects, stages
from animecreator.errors import AppError
from animecreator.schema import RIGHTS

SLOW = ("blender", "models", "e2e")
HELP = """AnimeCreator {version}: comic pages in, animated English film out.

  ac make <pages> --rights own|licensed|public-domain|personal-use
                                  a film from a PDF, a CBZ, a folder or a picture.
                                  --title, --credit, --direction ltr|rtl|strip, --lang en|ja|ko|zh, --reader handoff|none|gemini|openrouter|ollama,
                                  --draft (smaller and faster), --vertical (for the phone), --no-music, --skip-pages 3,5, --yes (do not stop at the plan)
  ac run <project> [stage]        go on with a project, or make one stage again. --yes, --draft
  ac review <project>             look at what was read, correct it and approve it, in the browser. --port, --no-browser
  ac status [project]             what is finished
  ac open <project>               play the film
  ac doctor                       what is ready and what is missing
  ac mcp                          the same commands as tools for an assistant

  ac test                         fast tests
  ac test blender|models|e2e      one group of slow tests
  ac --version"""


def _test(args: list[str]) -> int:
    group = args.pop(0) if args and args[0] in SLOW else None
    marks = group or " and ".join(f"not {name}" for name in SLOW)
    speed = [] if group else ["-n", "4", "--dist", "loadfile"]      # slow tests use one heavy program at a time anyway
    return subprocess.call([sys.executable, "-m", "pytest", "-m", marks, *speed, *args], cwd=ROOT)


def _parser(command: str, about: str) -> argparse.ArgumentParser:
    return argparse.ArgumentParser(prog=f"ac {command}", description=about)


def _make(args: list[str]) -> int:
    from animecreator import film
    parser = _parser("make", "Make a film from comic pages.")
    parser.add_argument("source", type=Path)
    parser.add_argument("--rights", choices=RIGHTS, help="by which right you use these pages")
    parser.add_argument("--title")
    parser.add_argument("--credit", help="who made the comic, and under which licence. It is shown at the end")
    parser.add_argument("--direction", choices=("auto", "rtl", "ltr", "strip"))
    parser.add_argument("--lang", dest="source_lang", choices=("auto", "ja", "ko", "zh", "en"))
    parser.add_argument("--reader", choices=("handoff", "none", "gemini", "openrouter", "ollama"))
    parser.add_argument("--subtitles", choices=("burn", "soft"))
    parser.add_argument("--no-music", dest="music", action="store_false", default=None)
    parser.add_argument("--skip-pages", type=lambda text: [int(number) for number in text.split(",")])
    parser.add_argument("--vertical", dest="aspect", action="store_const", const="9:16", default="16:9", help="1080 x 1920, for the phone. It is a project of its own")
    parser.add_argument("--draft", action="store_true", help="1280 x 720, to look at")
    parser.add_argument("--yes", action="store_true", help="do not stop at the plan")
    options = vars(parser.parse_args(args))
    source, rights, yes = options.pop("source"), options.pop("rights"), options.pop("yes")
    project = projects.create(source, rights, **options)
    print(f"{project.settings['title']}, in {project.folder}")
    if project.settings["rights"] == "licensed" and not project.settings["credit"]:
        print("  Most licences ask for a credit. Add it with --credit.")
    return film.make(project, yes)


def _run(args: list[str]) -> int:
    from animecreator import film, jobs
    parser = _parser("run", "Go on with a project.")
    parser.add_argument("project")
    parser.add_argument("stage", nargs="?", choices=[stage.name for stage in film.ORDER], help="make only this one, also when it is finished")
    parser.add_argument("--draft", action="store_true")
    parser.add_argument("--yes", action="store_true")
    options = parser.parse_args(args)
    project = projects.load(options.project)
    if project.settings["draft"] != options.draft:
        project.settings["draft"] = options.draft
        files.write_json(project.folder / "project.json", project.settings)
    if options.stage:
        with jobs.only_one(project.folder):
            return film.one(project, options.stage, force=True)
    return film.make(project, options.yes)


def _film_of(project) -> Path | None:
    made = project.folder / "edit.json"
    film = project.folder / files.read_json(made)["film"] if made.exists() else None
    return film if film and film.exists() else None


def _status(args: list[str]) -> int:
    from animecreator import film
    parser = _parser("status", "What is finished.")
    parser.add_argument("project", nargs="?")
    name = parser.parse_args(args).project
    if not name:
        for path in sorted(projects.home().glob("*/project.json")):
            print(f"  {path.parent.name:<40} {_film_of(projects.Project(path.parent, {})) or 'no film yet'}")
        return 0
    project = projects.load(name)
    for stage, result in stages.status(project).items():
        print(f"  {stage:<8} {film.DOES.get(stage, ''):<28} {result.status:<10}" + (f" {result.error['message']}" if result.error else ""))
    for table in ("read", "cast", "glossary", "reading", "script", "shots"):
        if any((project.folder / f"{table}.{kind}").exists() for kind in ("json", "yaml")):
            for lost in stages.orphans(project, table):
                print(f"  A correction fits nothing any more: edits/{table}.json, {lost}")
    print(f"  Film: {_film_of(project) or 'none yet'}")
    return 0


def _open(args: list[str]) -> int:
    parser = _parser("open", "Play the film.")
    parser.add_argument("project")
    project = projects.load(parser.parse_args(args).project)
    film = _film_of(project)
    if film is None:
        raise AppError("no_film", f"{project.id} has no film yet.", f"Make it with: ac run {project.id} --yes")
    os.startfile(film)
    return 0


def _review(args: list[str]) -> int:
    from animecreator.review import server
    parser = _parser("review", "Correct and approve what was read, in the browser.")
    parser.add_argument("project")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true", help="only print the address")
    options = parser.parse_args(args)
    with server.Server(projects.load(options.project), options.port) as running:
        address = f"http://127.0.0.1:{running.server_address[1]}/"
        print(f"The review page: {address}\nOnly this laptop can open it. Stop it with Ctrl+C.", flush=True)
        if not options.no_browser:
            webbrowser.open(address)
        running.serve_forever()
    return 0


def _doctor(args: list[str]) -> int:
    from animecreator import doctor
    _parser("doctor", "What is ready and what is missing.").parse_args(args)
    found = doctor.run()
    for name, (state, about) in found.items():
        print(f"  {name:<10} {state:<10} {about}")
    return int(any(state in ("missing", "unchecked") for state, _ in found.values()))


def _mcp(args: list[str]) -> int:
    from animecreator import mcp_server
    _parser("mcp", "Be a tool for an assistant that speaks MCP. The assistant starts this command by itself.").parse_args(args)
    return mcp_server.serve()


COMMANDS = {"make": _make, "run": _run, "status": _status, "open": _open, "review": _review, "doctor": _doctor, "mcp": _mcp, "test": _test}


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(HELP.format(version=__version__))
        return 0
    if argv[0] == "--version":
        print(f"AnimeCreator {__version__}")
        return 0
    command = COMMANDS.get(argv[0])
    if command is None:
        print(f"There is no command '{argv[0]}'. Commands: {', '.join(COMMANDS)}", file=sys.stderr)
        return 2
    try:
        return command(argv[1:])
    except AppError as error:
        print(f"{error.message}\n{error.next_step}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nStopped. The same command goes on from here.", file=sys.stderr)
        return 130
