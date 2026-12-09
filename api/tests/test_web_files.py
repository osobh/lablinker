"""The app serves a folder's index.html (the slides at /slides) and still falls back to the web app."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
os.environ.setdefault("LAB_DATA_DIR", str(ROOT / "var-test"))

from app.main import web_file  # noqa: E402


def _dist(root):
    (root / "assets").mkdir()
    (root / "slides").mkdir()
    (root / "index.html").write_text("app")
    (root / "slides" / "index.html").write_text("slides")
    (root / "assets" / "a.js").write_text("js")


def test_a_folder_serves_its_index_and_other_paths_serve_the_app(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    _dist(dist)
    assert web_file(dist, "slides").read_text() == "slides"
    assert web_file(dist, "slides/").read_text() == "slides"
    assert web_file(dist, "assets/a.js").read_text() == "js"
    assert web_file(dist, "").read_text() == "app"
    assert web_file(dist, "talk/anything").read_text() == "app"


def test_a_path_cannot_leave_the_built_folder(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("app")
    (tmp_path / "secret.txt").write_text("outside")
    assert web_file(dist, "../secret.txt").read_text() == "app"
    assert web_file(dist, "..").read_text() == "app"
