"""The `ac` command."""
import subprocess
import sys

from animecreator import ROOT, __version__

SLOW = ("blender", "models", "e2e")
HELP = """AnimeCreator {version}

  ac test                         fast tests
  ac test blender|models|e2e      one group of slow tests
  ac --version"""


def _test(args: list[str]) -> int:
    group = args.pop(0) if args and args[0] in SLOW else None
    marks = group or " and ".join(f"not {name}" for name in SLOW)
    speed = [] if group else ["-n", "4", "--dist", "loadfile"]      # slow tests use one heavy program at a time anyway
    return subprocess.call([sys.executable, "-m", "pytest", "-m", marks, *speed, *args], cwd=ROOT)


COMMANDS = {"test": _test}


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
    return command(argv[1:])
