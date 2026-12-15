"""Each download zip carries SHA256SUMS.txt over its own files, and CI checks it."""

from __future__ import annotations

import hashlib
import importlib.util
import os
import re
import stat
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _sums():
    spec = importlib.util.spec_from_file_location("zip_sums", ROOT / "scripts" / "zip_sums.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _stage(tmp_path: Path) -> Path:
    stage = tmp_path / "WhiteCliff-Windows"
    (stage / "White Cliff.app" / "Contents" / "MacOS").mkdir(parents=True)
    (stage / "White Cliff.app" / "Contents" / "MacOS" / "White Cliff").write_bytes(b"program")
    (stage / "how-to-open.html").write_bytes(b"steps\n")
    more = stage / "more"
    more.mkdir()
    (more / "how-to-app.png").write_bytes(b"\x89PNG picture")
    return stage


def _zip(stage: Path, dest: Path, *, symlink: bool = False) -> Path:
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(stage.rglob("*")):
            name = stage.name + "/" + path.relative_to(stage).as_posix()
            if path.is_dir():
                archive.writestr(name + "/", b"")
            else:
                archive.write(path, name)
        if symlink:
            info = zipfile.ZipInfo(stage.name + "/White Cliff.app/Contents/Current")
            info.external_attr = (stat.S_IFLNK | 0o755) << 16
            archive.writestr(info, "MacOS")
    return dest


def test_the_list_covers_every_file_but_itself(tmp_path):
    sums = _sums()
    stage = _stage(tmp_path)
    sums.write_sums(stage)
    lines = (stage / "more" / "SHA256SUMS.txt").read_text(encoding="ascii").splitlines()
    names = [line.split("  ", 1)[1] for line in lines]
    assert names == sorted(names)
    assert names == [
        "White Cliff.app/Contents/MacOS/White Cliff",
        "how-to-open.html",
        "more/how-to-app.png",
    ]
    assert (stage / "more" / "SHA256SUMS.txt").is_file()
    for line in lines:
        digest, name = line.split("  ", 1)
        assert re.fullmatch(r"[0-9a-f]{64}", digest)
        assert hashlib.sha256((stage / name).read_bytes()).hexdigest() == digest


def test_a_good_zip_passes_the_check(tmp_path):
    sums = _sums()
    stage = _stage(tmp_path)
    sums.write_sums(stage)
    archive = _zip(stage, tmp_path / "WhiteCliff-Windows.zip", symlink=True)
    assert sums.check_zip(archive) == []


def test_a_zip_without_the_list_fails(tmp_path):
    sums = _sums()
    stage = _stage(tmp_path)
    archive = _zip(stage, tmp_path / "WhiteCliff-Windows.zip")
    problems = sums.check_zip(archive)
    assert problems and "SHA256SUMS.txt" in problems[0]


def test_a_changed_or_unlisted_file_fails(tmp_path):
    sums = _sums()
    stage = _stage(tmp_path)
    sums.write_sums(stage)
    (stage / "how-to-open.html").write_bytes(b"changed\n")
    (stage / "extra.png").write_bytes(b"new")
    archive = _zip(stage, tmp_path / "WhiteCliff-Windows.zip")
    problems = " ".join(sums.check_zip(archive))
    assert "how-to-open.html" in problems
    assert "extra.png" in problems


def test_the_check_reads_backslash_names(tmp_path):
    sums = _sums()
    stage = _stage(tmp_path)
    sums.write_sums(stage)
    archive = tmp_path / "WhiteCliff-Windows.zip"
    with zipfile.ZipFile(archive, "w") as out:
        for path in sorted(stage.rglob("*")):
            if path.is_file():
                out.write(path, stage.name + "\\" + str(path.relative_to(stage)).replace(os.sep, "\\"))
    assert sums.check_zip(archive) == []


def test_the_command_line_exits_nonzero_on_a_bad_zip(tmp_path):
    sums = _sums()
    stage = _stage(tmp_path)
    archive = _zip(stage, tmp_path / "WhiteCliff-Windows.zip")
    assert sums.main(["check", str(archive)]) == 1
    sums.main(["write", str(stage)])
    archive = _zip(stage, tmp_path / "again.zip")
    assert sums.main(["check", str(archive)]) == 0


def test_every_package_job_writes_and_checks_the_list():
    text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    apple = text.split("package-apple-silicon:", 1)[1].split("package-intel-mac:", 1)[0]
    intel = text.split("package-intel-mac:", 1)[1].split("package-windows:", 1)[0]
    windows = text.split("package-windows:", 1)[1]
    for job in (apple, windows):
        assert "scripts/pack_download.py" in job
        assert "scripts/zip_sums.py check" in job
    assert "scripts/check_universal.py" in apple
    assert "scripts/check_universal.py" in intel
    assert "needs: package-apple-silicon" in intel
    assert "target-architecture universal2" in apple
    assert "WhiteCliff-Mac-Intel" not in text


def test_the_guide_says_what_the_list_inside_the_zip_is():
    for path in (ROOT / "docs" / "how-to-open.md", ROOT / "src" / "white_cliff" / "data" / "how-to-open.md"):
        text = path.read_text(encoding="utf-8")
        assert "SHA256SUMS.txt" in text
        assert "each file in the folder" in text
        assert "separate file named SHA256SUMS.txt, next to the zips" in text
        assert "Inside each zip" not in text
        windows = text.split("## Windows", 1)[1]
        assert "Screenshot from the Mac build" not in windows


def test_the_separate_checksum_file_lists_every_release_file():
    sentence = (
        "all 9 release files: the two zips, how-to-open.md and the six how-to pictures"
    )
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    guides = (
        ROOT / "docs" / "how-to-open.md",
        ROOT / "src" / "white_cliff" / "data" / "how-to-open.md",
    )
    pictures: list[str] = []
    for path in guides:
        text = path.read_text(encoding="utf-8")
        found = sorted(set(re.findall(r"\((how-to-[^)]+\.png)\)", text)))
        assert len(found) == 6
        assert "It is in the more folder." in text
        assert sentence in text
        assert "one long number for each zip" not in text
        pictures = found
    assert sentence in readme
    assert "It is in the more folder." in readme
    assert "one long number for each zip" not in readme
    for name in pictures:
        assert (ROOT / "docs" / name).is_file()
    release_files = [
        "WhiteCliff-Mac.zip",
        "WhiteCliff-Windows.zip",
        "how-to-open.md",
        *pictures,
    ]
    assert len(release_files) == 9
    assert len(set(release_files)) == 9


def test_markdown_keeps_unix_line_endings_on_every_computer():
    text = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "*.md text eol=lf" in text.splitlines()
