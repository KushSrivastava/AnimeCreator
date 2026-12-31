"""Stage 1: the pages of a PDF, a CBZ, a folder or a single picture, numbered and checked one at a time."""
import io
import re
import shutil
import zipfile
from pathlib import Path
from statistics import median

import pypdfium2
from PIL import Image, ImageOps

from animecreator import files
from animecreator.errors import AppError
from animecreator.stages import Stage

PICTURES = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff")
LARGEST = 6000                                          # pixels of the long side of a scanned page. For a strip only a piece like a page counts
LONG_SIDE = 3200                                        # pixels of a PDF page that is drawn and not scanned
Image.MAX_IMAGE_PIXELS = 250_000_000


def _natural(name: str) -> list:
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", name)]


def layout(sizes: list[tuple[int, int]]) -> str:
    """`strip` for the long pictures of a webtoon, otherwise `page`. Whether pages run right to left follows from their language."""
    return "strip" if median(high / wide for wide, high in sizes) > 2.4 else "page"


def _sources(source: Path):
    """Name and content of each page, in order. Nothing is kept in memory. An error of one page is given instead of its content."""
    if source.is_dir():
        for path in sorted((p for p in source.iterdir() if p.suffix.lower() in PICTURES), key=lambda p: _natural(p.name)):
            yield path.name, path.read_bytes()
    elif source.suffix.lower() in (".cbz", ".zip"):
        try:
            with zipfile.ZipFile(source) as book:
                names = [n for n in book.namelist() if n.lower().endswith(PICTURES) and "__MACOSX" not in n and not Path(n).name.startswith(".")]
                for name in sorted(names, key=_natural):
                    try:
                        yield name, book.read(name)
                    except (zipfile.BadZipFile, zipfile.zlib.error, NotImplementedError, RuntimeError) as error:
                        yield name, error
        except zipfile.BadZipFile as error:
            yield source.name, error
    elif source.suffix.lower() == ".pdf":
        yield from _pdf(source)
    else:
        yield source.name, source.read_bytes()


def _pdf(source: Path):
    data = source.read_bytes()
    whole = b"%%EOF" in data[-2048:]
    try:
        book = pypdfium2.PdfDocument(data)
    except pypdfium2.PdfiumError as error:
        yield f"{source.name}, page 1", error
        return
    for number in range(len(book)):
        name = f"{source.name}, page {number + 1}"
        try:
            page = book[number]
            pictures = [thing for thing in page.get_objects(max_depth=3) if thing.type == pypdfium2.raw.FPDF_PAGEOBJ_IMAGE]
            wide, high = page.get_size()
            scans = [thing.get_px_size() for thing in pictures if _covers(thing, wide, high)]
            side = min(max(wide, high), 2.4 * min(wide, high))
            scale = max(scans)[0] / wide if scans else LONG_SIDE / side
            for thing in pictures:                      # a picture that breaks off is drawn half and no error is told, so it is looked at first
                _check_scan(thing)
            yield name, page.render(scale=min(scale, LARGEST / side)).to_pil().convert("RGB")
            page.close()
        except Exception as error:  # noqa: BLE001 - the library raises many kinds, and each one means: this page cannot be read
            yield name, error
    if not whole:
        yield f"{source.name}, after page {len(book)}", OSError("the file ends too early")


def _covers(thing, wide: float, high: float) -> bool:
    left, low, right, top = thing.get_bounds()
    return (right - left) * (top - low) > 0.8 * wide * high


def _check_scan(thing) -> None:
    if "DCTDecode" in (thing.get_filters() or []):
        Image.open(io.BytesIO(bytes(thing.get_data()))).load()


def _save(content, target: Path) -> tuple[Path, int, int]:
    """Write one page. JPEG and PNG files stay as they are, everything else becomes PNG."""
    if isinstance(content, Exception):
        raise content
    if isinstance(content, Image.Image):
        picture, kept = content, None
    else:
        picture = Image.open(io.BytesIO(content))
        picture.load()                                  # a file that ends too early fails here
        plain = picture.mode in ("RGB", "L") and picture.getexif().get(0x0112, 1) == 1
        kept = {"JPEG": ".jpg", "PNG": ".png"}.get(picture.format) if plain else None
    if kept:
        target = target.with_suffix(kept)
        target.write_bytes(content)
    else:
        target, picture = target.with_suffix(".png"), ImageOps.exif_transpose(picture)
        if picture.mode in ("RGBA", "LA", "P"):         # clear parts of a page are paper
            picture = Image.alpha_composite(Image.new("RGBA", picture.size, "white"), picture.convert("RGBA"))
        picture.convert("RGB").save(target, compress_level=1)
    return target, *picture.size


def run(project) -> None:
    source, folder = Path(project.settings["source"]), project.folder / "pages"
    skip, pages, used = set(project.settings["skip_pages"]), [], set()
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True, exist_ok=True)
    for number, (name, content) in enumerate(_sources(source), 1):
        if number in skip:
            continue
        try:
            path, wide, high = _save(content, folder / f"{number:03}")
        except (OSError, SyntaxError, ValueError, Image.DecompressionBombError, pypdfium2.PdfiumError, zipfile.BadZipFile) as error:
            raise AppError("page_unreadable", f"Page {number} ({name}) cannot be read: {error}.",
                           f"Replace this page, or leave it out with --skip-pages {number}.") from error
        id_ = f"p_{files.digest(path)[:8]}"
        while id_ in used:                              # the same picture twice, such as an empty page
            id_ += "b"
        used.add(id_)
        pages.append({"id": id_, "file": f"pages/{path.name}", "number": number, "name": name, "width": wide, "height": high})
    if not pages:
        raise AppError("no_pages", f"There are no pictures in {source}.", f"Pages can be PDF, CBZ or {', '.join(PICTURES)}.")
    files.write_json(project.folder / "pages.json", {"layout": layout([(p["width"], p["height"]) for p in pages]), "pages": pages})


STAGE = Stage("ingest", 2, inputs=(), outputs=("pages.json", "pages"), run=run, check=lambda project: [],
              settings=("source", "source_digest", "skip_pages"))
