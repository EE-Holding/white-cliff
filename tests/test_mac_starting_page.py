"""The Mac download shows a line before the frozen program is ready."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_mac_app_shows_the_starting_line_before_the_program(tmp_path):
    app = tmp_path / "White Cliff.app"
    macos = app / "Contents" / "MacOS"
    macos.mkdir(parents=True)
    original = b"\xcf\xfa\xed\xfe-not-a-script"
    (macos / "White Cliff").write_bytes(original)
    module = _load("mac_starting_page", ROOT / "scripts" / "mac_starting_page.py")
    module.install(app)
    assert (macos / "white-cliff-bin").read_bytes() == original
    page = (app / "Contents" / "Resources" / "starting.html").read_text(encoding="utf-8")
    assert page.count(module.STARTING_LINE) == 2
    assert "http://" not in page and "https://" not in page
    assert "<script" not in page.lower()
    assert "<link" not in page.lower()
    launcher = macos / "White Cliff"
    assert launcher.stat().st_mode & 0o111
    text = launcher.read_text(encoding="utf-8", errors="replace")
    assert text.startswith("#!")
    assert "white-cliff-bin" in text
    assert "starting.html" in text
    assert "WC_PHASE_LOG" in text
    module.install(app)
    assert (macos / "white-cliff-bin").read_bytes() == original


def test_the_bundle_is_signed_only_after_its_files_are_in_place(tmp_path, monkeypatch):
    app = tmp_path / "White Cliff.app"
    macos = app / "Contents" / "MacOS"
    macos.mkdir(parents=True)
    (macos / "White Cliff").write_bytes(b"\xcf\xfa\xed\xfe program")
    module = _load("mac_starting_page_sign", ROOT / "scripts" / "mac_starting_page.py")
    monkeypatch.setattr(module.sys, "platform", "darwin")
    monkeypatch.setattr(module.shutil, "which", lambda name: "/usr/bin/codesign" if name == "codesign" else None)

    def compiled(path):
        path.write_bytes(b"\xca\xfe\xba\xbe stub")
        return True

    monkeypatch.setattr(module, "_compile_stub", compiled)
    calls = []

    def fake_run(cmd, check):
        calls.append(list(cmd))
        assert (app / "Contents" / "Resources" / "starting.html").is_file()
        assert (macos / "white-cliff-bin").is_file()

    monkeypatch.setattr(module.subprocess, "run", fake_run)
    module.install(app)
    assert calls == [["/usr/bin/codesign", "--force", "--deep", "--sign", "-", str(app)]]


def test_startup_marks_land_in_a_timing_file(tmp_path, monkeypatch):
    phase = tmp_path / "phases"
    monkeypatch.setenv("WC_PHASE_LOG", str(phase))
    url = tmp_path / "opened-url"
    monkeypatch.setenv("URL_FILE", str(url))
    monkeypatch.delenv("WHITE_CLIFF_T0", raising=False)
    module = _load("desktop_entry_timing", ROOT / "scripts" / "desktop_entry.py")
    timing = Path(str(url) + ".timing").read_text(encoding="utf-8")
    assert "timing python " in timing
    assert "timing imported " in timing
    module.mark("calling-main")
    assert "timing calling-main " in Path(str(url) + ".timing").read_text(encoding="utf-8")
    logged = phase.read_text(encoding="utf-8")
    assert "phase python " in logged
    assert "phase calling-main " in logged
    assert "T" in logged and "Z" in logged


def test_a_rejected_adhoc_signature_is_not_a_damaged_bundle():
    checker = _load("check_mac_signature", ROOT / "scripts" / "check_mac_signature.py")
    assert checker.broken_words("rejected\nsource=no usable signature") == []
    assert checker.broken_words("invalid resource directory (directory or signature have been modified)") == [
        "invalid",
        "modified",
    ]
    assert "damaged" in checker.broken_words('"White Cliff" is damaged and can\'t be opened.')
