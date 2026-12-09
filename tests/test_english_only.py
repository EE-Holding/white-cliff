"""White Cliff is English only: no second language, no switch, no route to one."""

from __future__ import annotations

import importlib
import json
import re
from pathlib import Path

import pytest

from white_cliff.disclaimer import DISCLAIMER
from white_cliff.pipeline import explain_filing, load_directory
from white_cliff.present import closed_page, first_run_page, result_page, search_page
from tests.test_desktop_app import _app

ROOT = Path(__file__).resolve().parents[1]
PINNED = ROOT / "pinned" / "filings"
APPLE = "0000320193-26-000026"
LETTERS = re.compile(r"[\u00e4\u00f6\u00fc\u00df\u00c4\u00d6\u00dc]")

# Filters and data that match words in other languages. They are never shown.
ALLOWED_LETTERS = {
    "src/white_cliff/advice.py",
    "src/white_cliff/redact.py",
    "src/white_cliff/data/confusables.txt",
}
PHRASES = (
    "Deutsch",
    "Sprache",
    "Dieses Werkzeug",
    "Anlageberatung",
    "Der Wert",
    "Prozent",
    "Gesch\u00e4ftsjahr",
    "/language",
    'lang="de"',
    "GERMAN",
)


def _shipped_files() -> list[Path]:
    root = ROOT / "src" / "white_cliff"
    return sorted(path for path in root.rglob("*") if path.is_file() and "__pycache__" not in path.parts)


def _screens() -> dict[str, str]:
    filing = load_directory(PINNED / APPLE)
    result = result_page(
        explain_filing(filing),
        form=filing.form,
        period=filing.period_end or "",
        filed="2026-11-01",
        url=filing.url,
        company=filing.filer,
        focus=filing.focus,
        fiscal_year_end=filing.fiscal_year_end,
    )
    return {
        "first run": first_run_page(token="t"),
        "search": search_page("t"),
        "result": result,
        "closed": closed_page(),
    }


def test_the_german_module_and_the_language_switch_are_gone():
    with pytest.raises(ImportError):
        importlib.import_module("white_cliff.german")
    i18n = importlib.import_module("white_cliff.i18n")
    for name in ("using", "set_language", "german", "GERMAN_REVIEWED", "focus_language"):
        assert not hasattr(i18n, name), name
    identity = importlib.import_module("white_cliff.identity")
    for name in ("load_language", "save_language"):
        assert not hasattr(identity, name), name


def test_every_screen_is_english_with_the_disclaimer_first_and_no_switch():
    for name, page in _screens().items():
        assert page.startswith("<!DOCTYPE html>\n<html lang=\"en\">"), name
        body = page.split("<body", 1)[1].split(">", 1)[1].lstrip()
        assert body.startswith(f'<p class="disclaimer">{DISCLAIMER}</p>'), name
        assert page.count(DISCLAIMER) >= 1
        assert 'lang="de"' not in page, name
        assert 'action="/language"' not in page, name
        assert 'class="lang"' not in page, name
        assert "Deutsch" not in page and "Sprache" not in page, name
        assert not LETTERS.search(re.sub(r"<style\b.*?</style>|<script\b.*?</script>", "", page, flags=re.S)), name


def test_the_language_route_is_gone_and_a_saved_german_choice_is_ignored(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path)
    app.handle("POST", "/identity", {"name": "Ada Example", "email": "ada@example.com"})
    stored = json.loads(app.identity_file.read_text(encoding="utf-8"))
    stored["language"] = "de"
    app.identity_file.write_text(json.dumps(stored), encoding="utf-8")
    before = app.identity_file.read_bytes()
    refused = app.handle("POST", "/language", {"language": "de", "token": app.token})
    assert refused.status == 404
    assert app.identity_file.read_bytes() == before
    home = app.handle("GET", "/", {})
    assert home.status == 200
    assert '<html lang="en">' in home.body
    assert 'lang="de"' not in home.body
    assert "Deutsch" not in home.body
    assert DISCLAIMER in home.body


def test_no_shipped_file_carries_german_text():
    offenders = []
    for path in _shipped_files():
        rel = path.relative_to(ROOT).as_posix()
        text = path.read_text(encoding="utf-8", errors="ignore")
        for phrase in PHRASES:
            if phrase in text:
                offenders.append((rel, phrase))
        if rel not in ALLOWED_LETTERS and LETTERS.search(text):
            offenders.append((rel, "umlaut"))
    assert offenders == []


def test_the_allowed_filters_hold_only_single_words():
    advice = (ROOT / "src" / "white_cliff" / "advice.py").read_text(encoding="utf-8")
    assert "\u00fcberbewertet" in advice
    redact = (ROOT / "src" / "white_cliff" / "redact.py").read_text(encoding="utf-8")
    assert "Stra\u00dfe" in redact
