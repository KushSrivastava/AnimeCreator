"""Fetches the one test comic: Pepper&Carrot episode 14 by David Revoy, CC BY 4.0. This is not a comic downloader.

    .venv\\Scripts\\python.exe tests\\fetch_pages.py

The pages go to tests/pages/ and stay out of git. English comes in high resolution because films are made from it.
Windows' own curl does the work: the site's IPv6 address does not answer, and Python waits a minute for it each time.
"""
import subprocess
from pathlib import Path

FOLDER = Path(__file__).parent / "pages" / "ep14"
SOURCE = "https://www.peppercarrot.com/0_sources/ep14_The-Dragon-s-Tooth"
SETS = {"en": ("en", "hi-res"), "ja": ("ja", "low-res"), "ko": ("kr", "low-res")}
PAGES = range(1, 7)                 # page 0 is the title picture and page 7 the credits
CREDIT = ("Based on the webcomic Pepper&Carrot, episode 14 \"The Dragon's Tooth\", by David Revoy, www.peppercarrot.com, "
          "licensed under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). "
          "Changes: lettering removed, frames extended, movement, voices and sound added.\n")


def is_whole(path: Path) -> bool:
    data = path.read_bytes() if path.exists() else b""
    return data.startswith(b"\xff\xd8") and data.rstrip(b"\0").endswith(b"\xff\xd9")


def main() -> None:
    wanted = {FOLDER / lang / f"{n:02}.jpg": f"{SOURCE}/{size}/{code}_Pepper-and-Carrot_by-David-Revoy_E14P{n:02}.jpg"
              for lang, (code, size) in SETS.items() for n in PAGES}
    missing = {path: url for path, url in wanted.items() if not is_whole(path)}
    if missing:
        pairs = [part for path, url in missing.items() for part in ("-o", str(path), url)]
        subprocess.run(["curl.exe", "-sS", "--fail", "-4", "--retry", "5", "--speed-limit", "5000", "--speed-time", "20", "-C", "-",
                        "--create-dirs", *pairs], check=False)
    broken = [path for path in wanted if not is_whole(path)]
    if broken:
        raise SystemExit(f"{len(broken)} of {len(wanted)} pages did not come through whole. Run this again to fetch only those.")
    (FOLDER / "CREDIT.txt").write_text(CREDIT, encoding="utf-8")
    print(f"{len(wanted)} pages are ready in {FOLDER}")


if __name__ == "__main__":
    main()
