"""From a file or folder of pages to a project with numbered pages."""
import io
import subprocess
import sys
import zipfile

import pytest
from PIL import Image

import synth
from animecreator import files, ingest, projects
from animecreator.errors import AppError


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("AC_PROJECTS", str(tmp_path / "my [манга] projects"))
    return tmp_path / "my [манга] projects"


@pytest.fixture
def pictures():
    """Three pages that are easy to tell apart."""
    return [Image.new("RGB", (300, 420), colour) for colour in ((200, 30, 30), (30, 200, 30), (30, 30, 200))]


def as_png(picture) -> bytes:
    data = io.BytesIO()
    picture.save(data, "PNG")
    return data.getvalue()


def colours(project) -> list[tuple]:
    pages = files.read_json(project.folder / "pages.json")["pages"]
    return [tuple(int(v > 100) for v in Image.open(project.folder / page["file"]).convert("RGB").getpixel((150, 200))) for page in pages]


def ingested(source, **options):
    project = projects.create(source, "public-domain", **options)
    ingest.run(project)
    return project


def test_folder_cbz_and_pdf_give_the_same_pages_in_reading_order(tmp_path, pictures):
    folder = tmp_path / "chapter 1"
    folder.mkdir()
    for name, picture in zip(("page 10.png", "page 2.png", "page 1.png"), reversed(pictures)):
        (folder / name).write_bytes(as_png(picture))
    (folder / "notes.txt").write_text("not a page")
    # by name 1, 2, 10; so blue (10) comes last
    names = {"page 1.png": pictures[0], "page 2.png": pictures[1], "page 10.png": pictures[2]}
    with zipfile.ZipFile(tmp_path / "book.cbz", "w") as book:
        for name in ("page 10.png", "page 1.png", "page 2.png"):
            book.writestr(name, as_png(names[name]))
        book.writestr("__MACOSX/page 1.png", b"junk")
    pictures[0].save(tmp_path / "book.pdf", save_all=True, append_images=pictures[1:])
    assert colours(ingested(folder)) == [(1, 0, 0), (0, 1, 0), (0, 0, 1)]
    assert colours(ingested(tmp_path / "book.cbz")) == [(1, 0, 0), (0, 1, 0), (0, 0, 1)]
    pdf = ingested(tmp_path / "book.pdf")
    assert colours(pdf) == [(1, 0, 0), (0, 1, 0), (0, 0, 1)]
    page = files.read_json(pdf.folder / "pages.json")["pages"][0]
    assert (page["width"], page["height"]) == (300, 420), "a scanned page keeps its own size"


def test_a_page_keeps_its_id_when_another_is_put_before_it(tmp_path, pictures):
    folder = tmp_path / "c"
    folder.mkdir()
    (folder / "2.png").write_bytes(as_png(pictures[0]))
    before = files.read_json(ingested(folder).folder / "pages.json")["pages"][0]["id"]
    (folder / "1.png").write_bytes(as_png(pictures[1]))
    after = files.read_json(ingested(folder).folder / "pages.json")["pages"]
    assert [page["id"] for page in after][1] == before != after[0]["id"]


@pytest.mark.parametrize("rights", ["", "fair use", None])
def test_rights_must_be_named(tmp_path, pictures, rights):
    (tmp_path / "1.png").write_bytes(as_png(pictures[0]))
    with pytest.raises(AppError) as error:
        projects.create(tmp_path / "1.png", rights)
    assert error.value.code == "rights_missing" and "personal-use" in error.value.next_step


def test_a_voice_that_is_not_english_is_refused_when_settings_load(tmp_path, pictures):
    (tmp_path / "1.png").write_bytes(as_png(pictures[0]))
    with pytest.raises(AppError) as error:
        projects.create(tmp_path / "1.png", "own", narrator="jf_alpha")
    assert error.value.code == "settings_wrong" and "jf_alpha" in error.value.message


def test_a_truncated_page_is_named(tmp_path, pictures):
    folder = tmp_path / "c"
    folder.mkdir()
    (folder / "1.png").write_bytes(as_png(pictures[0]))
    (folder / "2.jpg").write_bytes(as_png(synth.page("ltr_grid", "en", 1)[0])[:9000])
    with pytest.raises(AppError) as error:
        ingested(folder)
    assert error.value.code == "page_unreadable" and "page 2" in error.value.message.lower() and "2.jpg" in error.value.message
    assert len(colours(ingested(folder, skip_pages=[2]))) == 1, "left out only because a person said so"


def test_a_truncated_pdf_names_the_page(tmp_path):
    pages = [synth.page("ltr_grid", "en", seed)[0] for seed in (1, 2, 3)]
    pages[0].save(tmp_path / "whole.pdf", save_all=True, append_images=pages[1:])
    data = (tmp_path / "whole.pdf").read_bytes()
    (tmp_path / "cut.pdf").write_bytes(data[:len(data) // 2])
    with pytest.raises(AppError) as error:
        ingested(tmp_path / "cut.pdf")
    assert error.value.code == "page_unreadable" and "page" in error.value.message.lower() and any(c.isdigit() for c in error.value.message)


def test_a_cbz_cannot_write_outside_the_project(tmp_path, pictures, home):
    with zipfile.ZipFile(tmp_path / "bad.cbz", "w") as book:
        book.writestr("../../x.png", as_png(pictures[0]))
    project = ingested(tmp_path / "bad.cbz")
    assert [p for p in tmp_path.rglob("*.png") if project.folder not in p.parents] == []


def test_a_source_without_pages_says_so(tmp_path):
    (tmp_path / "empty").mkdir()
    for source in (tmp_path / "empty", tmp_path / "nothing here.pdf"):
        with pytest.raises(AppError) as error:
            ingested(source)
        assert error.value.code in ("no_pages", "source_missing")


def test_strips_and_pages_are_told_apart():
    shapes = {name: synth.page(name, "ko", 1)[0].size for name in ("strip", "ltr_grid", "spread")}
    assert ingest.layout([shapes["strip"]] * 3) == "strip"
    assert ingest.layout([shapes["ltr_grid"], shapes["spread"]]) == "page"


def test_a_long_strip_in_a_pdf_keeps_its_own_size(tmp_path):
    """The limit is for large scans. A strip is long because it holds many pictures, and shrunk it would only be blurred."""
    Image.new("RGB", (850, 9000), "white").save(tmp_path / "strip.pdf")
    page = files.read_json(ingested(tmp_path / "strip.pdf").folder / "pages.json")["pages"][0]
    assert (page["width"], page["height"]) == (850, 9000)


def test_the_same_source_is_the_same_project_and_others_never_share_a_folder(tmp_path, pictures):
    for place in ("a", "b"):
        (tmp_path / place / "chapter").mkdir(parents=True)
        (tmp_path / place / "chapter" / "1.png").write_bytes(as_png(pictures[0]))
    first = projects.create(tmp_path / "a/chapter", "own", title="My film")
    again = projects.create(tmp_path / "a/chapter", "own")
    other = projects.create(tmp_path / "b/chapter", "own")
    assert first.folder == again.folder != other.folder
    assert again.settings["title"] == "My film", "what was set before stays"
    assert projects.load(first.id).settings == again.settings


def test_a_project_is_named_after_its_title(tmp_path, pictures):
    (tmp_path / "en").mkdir()
    (tmp_path / "en" / "1.png").write_bytes(as_png(pictures[0]))
    assert projects.create(tmp_path / "en", "own", title="The Dragon's Tooth").id == "the-dragon-s-tooth"

@pytest.mark.e2e
def test_sixty_pages_need_no_more_memory_than_a_few(tmp_path):
    """Pages are handled one at a time. The import runs in its own process, so that its highest memory use can be read."""
    page = synth.page("ltr_grid", "en", 1)[0].resize((1600, 2272))
    page.save(tmp_path / "long.pdf", save_all=True, append_images=[page] * 59)
    code = ("import sys, psutil; from pathlib import Path; from animecreator import ingest, projects;"
            "ingest.run(projects.create(Path(sys.argv[1]), 'own')); print(psutil.Process().memory_info().peak_wset // 2**20)")
    done = subprocess.run([sys.executable, "-c", code, str(tmp_path / "long.pdf")], capture_output=True, text=True, timeout=110)
    assert done.returncode == 0, done.stderr
    assert int(done.stdout) < 600
