"""Quitting the download app: a visible control, and an exit after the last tab closes."""

from __future__ import annotations

import http.client
import io
import json
import re
import socket
import sys
import threading
import time
from pathlib import Path

import pytest

from white_cliff.desktop import Desktop, Presence, make_server
from white_cliff.desktop_copy import DISCLAIMER, QUIT, QUIT_AGAIN, QUIT_DONE
from white_cliff.desktop_main import open_browser, quiet_streams, run_until_closed

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _no_live_network(monkeypatch):
    def fail(*_args, **_kwargs):
        raise AssertionError("live network")

    monkeypatch.setattr("white_cliff.secclient._default_transport", fail)


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def _home(monkeypatch, tmp_path):
    home = tmp_path / "home"
    home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("APPDATA", str(home / "AppData" / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(home / "AppData" / "Local"))
    monkeypatch.setenv("XDG_DATA_HOME", str(home / ".local" / "share"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(home / ".cache"))
    monkeypatch.setattr("white_cliff.identity.sys.platform", "darwin")
    return home


def _app(monkeypatch, tmp_path, clock=None):
    _home(monkeypatch, tmp_path)
    clock = clock or _Clock()
    return Desktop.create(transport=lambda *_a: (500, b"", {}), sleep=clock.sleep, clock=clock)


# Presence: when the app may stop by itself.


def test_nobody_opens_the_page_and_the_app_stops_after_two_minutes():
    clock = _Clock()
    presence = Presence(clock)
    clock.now = 119
    assert not presence.should_quit()
    clock.now = 120
    assert presence.should_quit()


def test_the_last_tab_closing_stops_the_app_within_seconds():
    clock = _Clock()
    presence = Presence(clock)
    for second in range(0, 60, 2):
        clock.now = second
        presence.seen("tab-1")
        assert not presence.should_quit()
    presence.left("tab-1")
    clock.now += presence.grace - 1
    assert not presence.should_quit()
    clock.now += 1
    assert presence.should_quit()
    assert presence.grace <= 15


def test_a_reload_says_goodbye_and_comes_straight_back():
    clock = _Clock()
    presence = Presence(clock)
    presence.seen("tab-1")
    presence.left("tab-1")
    clock.now += 1
    presence.seen("tab-1")
    clock.now += 60
    presence.seen("tab-1")
    assert not presence.should_quit()


def test_another_open_tab_keeps_the_app_running():
    clock = _Clock()
    presence = Presence(clock)
    presence.seen("tab-1")
    presence.seen("tab-2")
    clock.now = 50
    presence.seen("tab-2")
    presence.left("tab-1")
    clock.now = 100
    assert not presence.should_quit()


def test_a_background_tab_that_pings_once_a_minute_keeps_the_app_running():
    clock = _Clock()
    presence = Presence(clock)
    presence.seen("hidden")
    presence.seen("front")
    clock.now = 60
    presence.seen("hidden")
    presence.left("front")
    clock.now = 60 + presence.grace + 1
    assert not presence.should_quit()


def test_a_browser_that_vanishes_without_goodbye_stops_the_app_after_ten_minutes():
    clock = _Clock()
    presence = Presence(clock)
    presence.seen("tab-1")
    clock.now = 10 * 60 - 1
    assert not presence.should_quit()
    clock.now = 10 * 60
    assert presence.should_quit()


def test_asking_to_quit_stops_at_once():
    clock = _Clock()
    presence = Presence(clock)
    presence.seen("tab-1")
    presence.ask_quit()
    assert presence.should_quit()


# The page and the endpoints.


def test_every_page_shows_a_quit_control_with_the_token(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path)
    first = app.handle("GET", "/", {}).body
    assert 'action="/quit"' in first
    assert QUIT in first
    form = first[first.index('action="/quit"') :]
    form = form[: form.index("</form>")]
    assert f'value="{app.token}"' in form
    app.handle("POST", "/identity", {"name": "White Cliff Test", "email": "person@example.com"})
    search = app.handle("GET", "/", {}).body
    assert 'action="/quit"' in search
    assert search.index(DISCLAIMER) < search.index('action="/quit"')


def test_quit_shows_a_calm_closed_page_and_stops(monkeypatch, tmp_path):
    clock = _Clock()
    app = _app(monkeypatch, tmp_path, clock)
    app.handle("GET", "/stay", {"tab": "tab-1"})
    assert not app.should_quit()
    page = app.handle("POST", "/quit", {})
    assert page.status == 200
    assert page.body.startswith("<!DOCTYPE html>")
    assert DISCLAIMER in page.body
    assert QUIT_DONE in page.body
    assert QUIT_AGAIN in page.body
    assert 'action="/quit"' not in page.body
    assert "/stay" not in page.body
    assert "location.replace" in page.body
    assert app.should_quit()


def test_stay_and_bye_track_the_tab(monkeypatch, tmp_path):
    clock = _Clock()
    app = _app(monkeypatch, tmp_path, clock)
    assert app.handle("GET", "/stay", {"tab": "tab-1"}).status == 204
    assert app.handle("POST", "/bye", {"tab": "tab-1"}).status == 204
    clock.now += app.presence.grace
    assert app.should_quit()


def test_the_page_pings_at_once_and_says_goodbye_when_closed(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path)
    body = app.handle("GET", "/", {}).body
    assert "sessionStorage" in body
    assert '"/stay?tab="' in body
    assert "pagehide" in body
    assert "sendBeacon" in body
    assert '"/bye"' in body
    assert "event.persisted" in body


def test_the_error_report_link_opens_beside_the_app():
    from white_cliff.present import _report_link

    link = _report_link()
    assert 'target="_blank"' in link
    assert 'rel="noopener"' in link


# Over HTTP, the way a browser asks.


def _serve(app):
    server = make_server(app)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def _post(port, path, body, origin=True):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    headers = {"Content-Type": "application/x-www-form-urlencoded", "Host": f"127.0.0.1:{port}"}
    if origin:
        headers["Origin"] = f"http://127.0.0.1:{port}"
    conn.request("POST", path, body=body, headers=headers)
    response = conn.getresponse()
    data = response.read()
    conn.close()
    return response.status, data.decode("utf-8")


def test_quit_needs_the_page_token(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path)
    server = _serve(app)
    try:
        port = server.server_address[1]
        status, _ = _post(port, "/quit", "token=wrong")
        assert status == 403
        status, _ = _post(port, "/quit", f"token={app.token}", origin=False)
        assert status == 403
        status, _ = _post(port, "/bye", "tab=tab-1&token=wrong")
        assert status == 403
        assert not app.presence.quit_asked
        status, body = _post(port, "/quit", f"token={app.token}")
        assert status == 200
        assert QUIT_DONE in body
        assert app.presence.quit_asked
    finally:
        server.shutdown()
        server.server_close()


def test_the_stay_query_names_the_tab(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path)
    server = _serve(app)
    try:
        port = server.server_address[1]
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("GET", "/stay?tab=abc123")
        assert conn.getresponse().status == 204
        conn.close()
        assert "abc123" in app.presence.tabs
    finally:
        server.shutdown()
        server.server_close()


def test_quit_stops_the_server_and_frees_the_port(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path)
    server = _serve(app)
    port = server.server_address[1]
    done = {}

    def loop():
        done["code"] = run_until_closed(server, app, sleep=time.sleep, clock=time.monotonic)

    runner = threading.Thread(target=loop, daemon=True)
    runner.start()
    status, _ = _post(port, "/quit", f"token={app.token}")
    assert status == 200
    runner.join(timeout=5)
    assert not runner.is_alive()
    assert done["code"] == 0
    with socket.socket() as probe:
        assert probe.connect_ex(("127.0.0.1", port)) != 0
    with socket.socket() as again:
        again.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        again.bind(("127.0.0.1", port))
        again.listen(1)


# Start-up details of the built app.


def test_missing_streams_are_replaced_before_anything_prints(monkeypatch):
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    quiet_streams()
    assert sys.stdout is not None and sys.stderr is not None
    print("written", file=sys.stdout)
    print("written", file=sys.stderr)
    sys.stdout.flush()
    sys.stderr.flush()


def test_present_streams_are_left_alone(monkeypatch):
    out, err = io.StringIO(), io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", err)
    quiet_streams()
    assert sys.stdout is out and sys.stderr is err


class _Seen:
    def __init__(self, after=None):
        self.after = after
        self.calls = 0

    def seen_any(self):
        self.calls += 1
        return self.after is not None and self.calls >= self.after


def test_windows_opens_one_tab_with_the_default_browser():
    opened, fallback = [], []
    clock = _Clock()
    open_browser(
        "http://127.0.0.1:1/",
        _Seen(),
        platform="win32",
        startfile=opened.append,
        fallback=fallback.append,
        environ={},
        sleep=clock.sleep,
        clock=clock,
    )
    assert opened == ["http://127.0.0.1:1/"]
    assert fallback == []


def test_windows_does_not_open_a_second_tab_when_the_first_one_arrived():
    fallback = []
    clock = _Clock()

    def startfile(_url):
        raise OSError("reported a failure after opening")

    open_browser(
        "http://127.0.0.1:1/",
        _Seen(after=3),
        platform="win32",
        startfile=startfile,
        fallback=fallback.append,
        environ={},
        sleep=clock.sleep,
        clock=clock,
    )
    assert fallback == []


def test_windows_falls_back_once_when_no_page_was_asked_for():
    fallback = []
    clock = _Clock()

    def startfile(_url):
        raise OSError("no browser")

    open_browser(
        "http://127.0.0.1:1/",
        _Seen(),
        platform="win32",
        startfile=startfile,
        fallback=fallback.append,
        environ={},
        sleep=clock.sleep,
        clock=clock,
    )
    assert fallback == ["http://127.0.0.1:1/"]
    assert clock.now <= 10


def test_mac_and_a_named_browser_use_the_standard_opener_once():
    for platform, environ in (("darwin", {}), ("win32", {"BROWSER": "recorder"})):
        opened, fallback = [], []
        open_browser(
            "http://127.0.0.1:1/",
            _Seen(),
            platform=platform,
            startfile=opened.append,
            fallback=fallback.append,
            environ=environ,
            sleep=lambda _s: None,
            clock=lambda: 0,
        )
        assert opened == []
        assert fallback == ["http://127.0.0.1:1/"]


def test_the_quit_words_are_english_only():
    for text in (QUIT, QUIT_DONE, QUIT_AGAIN):
        assert re.fullmatch(r"[A-Za-z .,']+", text), text
    assert QUIT == "Quit White Cliff"


def test_the_closed_message_is_the_same_everywhere():
    from white_cliff.desktop_copy import CLOSED
    from white_cliff.lexicon import STRINGS
    from white_cliff.present import closed_page, first_run_page, search_page

    old = "White Cliff has closed. Open it again to keep going."
    message = f"{QUIT_DONE} {QUIT_AGAIN}"
    assert CLOSED == message
    assert STRINGS["CLOSED"] == message
    closed = closed_page()
    assert QUIT_DONE in closed
    assert QUIT_AGAIN in closed
    assert old not in closed
    for page in (first_run_page(token="t"), search_page("t")):
        assert message in page
        assert old not in page


def test_the_windows_job_starts_the_program_the_way_explorer_does():
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    job = workflow.split("package-windows", 1)[1]
    assert 'scripts/smoke_quit.py --double-click "dist/White Cliff.exe"' in job
    assert "--windowed" in job
    driver = (ROOT / "scripts" / "smoke_quit.py").read_text(encoding="utf-8")
    assert "os.startfile(str(binary), cwd=str(binary.parent))" in driver
    assert "Quit stopped the program and freed the port" in driver


def test_the_double_click_check_refuses_to_run_off_windows(monkeypatch):
    import importlib.util

    spec = importlib.util.spec_from_file_location("smoke_quit", ROOT / "scripts" / "smoke_quit.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module.sys, "platform", "linux")
    assert module.main(["--double-click", "White Cliff.exe"]) == 1
