"""The download scan finds German product text and lets the English files pass."""

from __future__ import annotations

import importlib.util
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _scanner():
    spec = importlib.util.spec_from_file_location("scan_german", ROOT / "scripts" / "scan_german.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_readme_and_the_guides_hold_no_german():
    scanner = _scanner()
    for name in ("README.md", "docs/how-to-open.md", "docs/release-notes.md"):
        found = scanner._hits((ROOT / name).read_text(encoding="utf-8"))
        assert found == [], (name, found)


def test_a_text_file_with_german_fails_and_an_english_one_passes(tmp_path):
    scanner = _scanner()
    (tmp_path / "ok.md").write_text("This tool explains the numbers.\n", encoding="utf-8")
    report, _third, files = scanner.scan(tmp_path)
    assert report == [] and files == 1
    (tmp_path / "bad.md").write_text("Der Wert stieg um 5 Prozent.\n", encoding="utf-8")
    report, _third, _files = scanner.scan(tmp_path)
    assert [where for where, _found in report] == ["bad.md"]


def test_the_filter_word_lists_are_the_only_allowed_hits(tmp_path):
    scanner = _scanner()
    folder = tmp_path / "src" / "white_cliff"
    folder.mkdir(parents=True)
    (folder / "advice.py").write_text('WORDS = ["g\u00fcnstig"]\n', encoding="utf-8")
    (folder / "other.py").write_text('WORD = "g\u00fcnstig"\n', encoding="utf-8")
    report, third, _files = scanner.scan(tmp_path)
    assert [where for where, _found in report] == ["src/white_cliff/other.py"]
    assert [where for where, _found in third] == ["src/white_cliff/advice.py"]


def test_the_main_program_must_be_readable(tmp_path):
    scanner = _scanner()
    (tmp_path / "White Cliff.exe").write_bytes(b"MZ" + b"\0" * 64)
    report, _third, _files = scanner.scan(tmp_path)
    assert report and "could not be opened" in report[0][1][0]
    archive = tmp_path / "x.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("a.md", "plain")
    assert archive.is_file()


def test_a_mac_launcher_is_read_as_text_when_the_program_beside_it_opens(tmp_path, monkeypatch):
    scanner = _scanner()
    folder = tmp_path / "White Cliff.app" / "Contents" / "MacOS"
    folder.mkdir(parents=True)
    launcher = folder / "White Cliff"
    binary = folder / "white-cliff-bin"
    launcher.write_bytes(b"\xca\xfe\xba\xbe" + b"open the page")
    binary.write_bytes(b"\xcf\xfa\xed\xfe" + b"program")

    def fake_scan(path, label, report, third):
        if path.name == "white-cliff-bin":
            return 3, 2
        return 0, 0

    monkeypatch.setattr(scanner, "_scan_program", fake_scan)
    report, _third, _files = scanner.scan(tmp_path)
    assert report == []
    launcher.write_bytes(b"\xca\xfe\xba\xbe" + b"\0" * 32 + b"Der Wert stieg")
    report, _third, _files = scanner.scan(tmp_path)
    assert any(where.endswith("White Cliff") for where, _found in report)
    assert all("could not be opened" not in found[0] for _where, found in report)
    launcher.write_bytes(b"#!/bin/sh\nDer Wert stieg\n")
    report, _third, _files = scanner.scan(tmp_path)
    assert any(where.endswith("White Cliff") for where, _found in report)
    assert all("could not be opened" not in found[0] for _where, found in report)
    binary.unlink()
    launcher.write_bytes(b"open the page")
    report, _third, _files = scanner.scan(tmp_path)
    assert any("could not be opened" in found[0] for _where, found in report)
