"""Shown figures and their sentences, and the saved identity file."""

import json
import re

from white_cliff.compare import Cell
from white_cliff.identity import save_identity
from white_cliff.present import search_page
from tests.test_cards import _column, _html, _quarter, _short

def _plain(html_text: str) -> str:
    text = re.sub(r"<[^>]+>", "", html_text)
    return text.replace("\u00a0", " ").replace("\u2212", "-")


def _percent_fact(value, fact_id, start="2026-01-26", end="2026-04-26"):
    from dataclasses import replace

    return replace(_quarter(value, fact_id, start, end), unit="percent")


def test_a_change_line_matches_the_percents_on_the_bars():
    apart = _html(
        _percent_fact("74.975", "gapnow", "2026-04-27", "2026-07-26"),
        _column(_percent_fact("74.934", "gapthen")),
        None,
        measure="margin",
    )
    shown = _plain(apart)
    assert "rose 0.1 percentage points from the prior quarter" in shown
    assert "unchanged" not in shown.casefold()
    assert "75.0 percent" in shown and "74.9 percent" in shown
    same = _html(
        _percent_fact("75.04", "samenow", "2026-04-27", "2026-07-26"),
        _column(_percent_fact("74.96", "samethen")),
        None,
        measure="margin",
    )
    agreed = _plain(same)
    assert "unchanged" in agreed.casefold()
    assert "0.1 percentage points" not in agreed
    money = _short(
        _html(
            _quarter("100.04", "moneynow", "2026-04-27", "2026-07-26"),
            _column(_quarter("100", "moneythen")),
            None,
        )
    )
    assert money == "It was $0.04 higher than the prior quarter."
    assert "unchanged" not in money.casefold()


def test_a_chart_label_does_not_end_in_two_periods():
    current = _quarter("100", "dotnow", "2026-04-27", "2026-07-26")
    missing = Cell(False, missing_period='the "prior" period', basis="absent")
    html_text = _html(current, missing, None)
    label = re.search(r'aria-label="([^"]*)"', html_text).group(1)
    assert label.endswith(".")
    assert not label.endswith("..")
    assert ".." not in label
    assert "&quot;" in label
    assert 'aria-label="' in html_text


def test_the_result_grid_fills_the_column_and_only_percents_are_underlined():
    style = search_page("t").split("</style>", 1)[0]
    assert "grid-template-columns: 1fr 1fr" in style
    assert 'grid-template-areas: "head value" "date date"' in style
    assert "align-items: last baseline" in style
    assert ".change-line a { color: #0a4b8f; text-decoration: none;" in style
    assert ".cmp a.pct, .change-line a.pct" in style
    assert "text-decoration: underline" in style.split(".cmp a.pct, .change-line a.pct", 1)[1].split("}", 1)[0]
    narrow = style.split("@media (max-width: 480px)", 1)[1].split("@media", 1)[0]
    assert ".chart { flex-direction: column;" in narrow
    line = _html(
        _quarter("110", "ulnow", "2026-04-27", "2026-07-26"),
        _column(_quarter("100", "ulthen")),
        None,
    )
    short = line.split('class="chart"', 1)[0]
    percent = re.search(r'<a class="pct" href="#(pct-[0-9a-f]+)">10\.0 percent</a>', short)
    period = re.search(r'<a class="per" href="(https://www\.sec\.gov/[^"]+)">', short)
    assert percent is not None and period is not None
    note = re.search(rf'<p class="pct-note" id="{percent.group(1)}">(.*?)</p>', line, flags=re.S)
    assert note is not None
    links = re.findall(r'href="(https://www\.sec\.gov/[^"]+)"', note.group(1))
    assert len(links) == 2 and len(set(links)) == 2


def test_saving_an_identity_keeps_unknown_keys_and_the_first_backup(tmp_path):
    path = tmp_path / "identity.json"
    path.write_text(
        json.dumps({"name": "A Person", "email": "a@example.com", "seat": "second"}) + "\n",
        encoding="utf-8",
    )
    save_identity(path, "B Person", "b@example.com")
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored["seat"] == "second"
    assert stored["name"] == "B Person"
    path.write_bytes(b"{not json")
    save_identity(path, "C Person", "c@example.com")
    backup = path.with_name("identity.json.bak")
    assert backup.read_bytes() == b"{not json"
    path.write_bytes(b"{still bad")
    save_identity(path, "D Person", "d@example.com")
    assert backup.read_bytes() == b"{not json"
    assert json.loads(path.read_text(encoding="utf-8"))["name"] == "D Person"
