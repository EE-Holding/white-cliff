"""Start the built app with no console, then check both ways it stops.

    python scripts/smoke_quit.py BINARY
    python scripts/smoke_quit.py --open-app "dist/White Cliff.app"
    python scripts/smoke_quit.py --double-click "dist/White Cliff.exe"

With a binary: the app starts detached from any console, opens one browser
tab, keeps the saved name and email across a restart, stops by itself
shortly after its last tab says goodbye, and stops at once on Quit. Each
time the port is free afterwards.

With --open-app (Mac): the app starts through `open`, the way Finder starts
it on a double-click, and Quit stops it.

With --double-click (Windows): the program starts through the shell, the way
Explorer starts it on a double-click, from the folder it sits in. It opens one
browser tab, and Quit stops it.

Nothing here contacts sec.gov. The saved name and email are test values.
"""

from __future__ import annotations

import http.client
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.parse
from pathlib import Path

TEST_NAME = "Example Person"
TEST_EMAIL = "person@example.com"


class Failed(Exception):
    pass


def _request(port: int, method: str, path: str, fields: dict[str, str] | None = None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    headers = {"Host": f"127.0.0.1:{port}"}
    body = None
    if method == "POST":
        body = urllib.parse.urlencode(fields or {})
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        headers["Origin"] = f"http://127.0.0.1:{port}"
        headers["Sec-Fetch-Site"] = "same-origin"
    try:
        conn.request(method, path, body=body, headers=headers)
        response = conn.getresponse()
        return response.status, response.read().decode("utf-8", "replace")
    finally:
        conn.close()


def _token(page: str) -> str:
    match = re.search(r'name="token" value="([^"]+)"', page)
    if not match:
        raise Failed("the page has no token")
    return match.group(1)


def _port_closed(port: int) -> bool:
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex(("127.0.0.1", port)) != 0


def _windows_gui(binary: Path) -> bool:
    data = binary.read_bytes()[:4096]
    offset = struct.unpack_from("<I", data, 0x3C)[0]
    if data[offset : offset + 4] != b"PE\0\0":
        raise Failed("not a Windows program")
    subsystem = struct.unpack_from("<H", data, offset + 24 + 68)[0]
    return subsystem == 2


def _recorder(folder: Path) -> tuple[Path, Path]:
    opened = folder / "opened.txt"
    if sys.platform == "win32":
        script = folder / "record-open.bat"
        script.write_text(f'@echo %1>>"{opened}"\r\n', encoding="ascii")
    else:
        script = folder / "record-open"
        script.write_text(f'#!/bin/sh\necho "$1" >> "{opened}"\n', encoding="ascii")
        script.chmod(0o755)
    return script, opened


def _environment(home: Path, url_file: Path, browser: Path) -> dict[str, str]:
    env = dict(os.environ)
    env.update(
        {
            "HOME": str(home),
            "USERPROFILE": str(home),
            "APPDATA": str(home / "AppData" / "Roaming"),
            "LOCALAPPDATA": str(home / "AppData" / "Local"),
            "XDG_DATA_HOME": str(home / ".local" / "share"),
            "XDG_CACHE_HOME": str(home / ".cache"),
            "URL_FILE": str(url_file),
            "BROWSER": str(browser),
        }
    )
    return env


def _launch(binary: Path, env: dict[str, str], url_file: Path):
    if url_file.exists():
        url_file.unlink()
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        proc = subprocess.Popen([str(binary)], env=env, creationflags=flags, close_fds=True)
    else:
        proc = subprocess.Popen(
            [str(binary)],
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    started = time.monotonic()
    while time.monotonic() - started < 180:
        if url_file.is_file():
            url = url_file.read_text(encoding="utf-8").strip()
            if url.startswith("http://127.0.0.1:"):
                port = int(url.rsplit(":", 1)[1].strip("/"))
                print(f"started in {time.monotonic() - started:.1f}s on port {port}", flush=True)
                return proc, port
        if proc.poll() is not None:
            raise Failed(f"the app exited with {proc.returncode} before it showed a page")
        time.sleep(0.2)
    proc.kill()
    raise Failed("the app did not show a page within 180s")


def _wait_exit(proc, port: int, limit: float, what: str) -> float:
    started = time.monotonic()
    try:
        code = proc.wait(timeout=limit)
    except subprocess.TimeoutExpired:
        proc.kill()
        raise Failed(f"{what}: the app was still running after {limit:.0f}s")
    took = time.monotonic() - started
    if code != 0:
        raise Failed(f"{what}: the app exited with {code}")
    deadline = time.monotonic() + 5
    while not _port_closed(port):
        if time.monotonic() > deadline:
            raise Failed(f"{what}: port {port} still answers")
        time.sleep(0.2)
    print(f"{what}: stopped {took:.1f}s later, port {port} is free", flush=True)
    return took


def check_binary(binary: Path) -> None:
    if binary.suffix.lower() == ".exe":
        if not _windows_gui(binary):
            raise Failed("the Windows program is a console program")
        print("Windows program is a windowed program (no console)", flush=True)
    work = Path(tempfile.mkdtemp(prefix="wc-quit-"))
    try:
        home = work / "home"
        home.mkdir()
        browser, opened = _recorder(work)
        url_file = work / "url.txt"
        env = _environment(home, url_file, browser)

        proc, port = _launch(binary, env, url_file)
        status, page = _request(port, "GET", "/")
        if status != 200 or "Quit White Cliff" not in page or 'action="/quit"' not in page:
            raise Failed("the first page has no Quit control")
        token = _token(page)
        status, _ = _request(port, "POST", "/identity", {"token": token, "name": TEST_NAME, "email": TEST_EMAIL})
        if status not in {200, 303}:
            raise Failed(f"saving the test name and email returned {status}")
        _request(port, "GET", "/stay?tab=smoke")
        _request(port, "POST", "/bye", {"token": token, "tab": "smoke"})
        _wait_exit(proc, port, 45, "last tab closed")

        proc, port = _launch(binary, env, url_file)
        status, page = _request(port, "GET", "/")
        if status != 200:
            raise Failed(f"the page after a restart returned {status}")
        if 'id="email"' in page or 'action="/explain"' not in page:
            raise Failed("after a restart the app asked for the name and email again")
        print("restart: the search page opened, the saved name and email were kept", flush=True)
        token = _token(page)
        status, page = _request(port, "POST", "/quit", {"token": token})
        if status != 200 or "White Cliff is closed" not in page:
            raise Failed("Quit did not show the closed page")
        _wait_exit(proc, port, 10, "Quit")

        text = opened.read_text(encoding="utf-8") if opened.is_file() else ""
        http_lines = [line for line in text.splitlines() if line.startswith("http://127.0.0.1:")]
        if len(http_lines) != 2:
            raise Failed(f"expected one app page per start (2), saw {len(http_lines)}")
        print("one app page per start", flush=True)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def check_open_app(app: Path) -> None:
    folder = Path.home() / "Library" / "Application Support" / "White Cliff"
    port_file = folder / "instance.port"
    if port_file.exists():
        port_file.unlink()
    work = Path(tempfile.mkdtemp(prefix="wc-open-"))
    try:
        browser, opened = _recorder(work)
        started = time.monotonic()
        run = subprocess.run(["open", "-n", "--env", f"BROWSER={browser}", str(app)])
        if run.returncode != 0:
            run = subprocess.run(["open", "-n", str(app)])
        if run.returncode != 0:
            raise Failed("open could not start the app")
        pid = port = 0
        while time.monotonic() - started < 180:
            try:
                parts = port_file.read_text(encoding="ascii").split()
                pid, port = int(parts[0]), int(parts[1])
                if not _port_closed(port):
                    break
            except (OSError, ValueError, IndexError):
                pass
            time.sleep(0.2)
        else:
            raise Failed("the app started with open did not show a page within 180s")
        print(f"open: started in {time.monotonic() - started:.1f}s on port {port}", flush=True)
        status, page = _request(port, "GET", "/")
        if status != 200 or "Quit White Cliff" not in page:
            raise Failed("the page from open has no Quit control")
        status, page = _request(port, "POST", "/quit", {"token": _token(page)})
        if status != 200 or "White Cliff is closed" not in page:
            raise Failed("Quit did not show the closed page")
        deadline = time.monotonic() + 10
        while True:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                break
            if time.monotonic() > deadline:
                raise Failed("the app started with open was still running 10s after Quit")
            time.sleep(0.2)
        if not _port_closed(port):
            raise Failed(f"port {port} still answers after Quit")
        print("open: Quit stopped the app and freed the port", flush=True)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _windows_process_alive(pid: int) -> bool:
    shown = subprocess.run(
        ["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True
    ).stdout
    return re.search(rf"\b{pid}\b", shown) is not None


def check_double_click(binary: Path) -> None:
    if sys.platform != "win32":
        raise Failed("--double-click runs on Windows only")
    binary = binary.resolve()
    if not _windows_gui(binary):
        raise Failed("the Windows program is a console program")
    work = Path(tempfile.mkdtemp(prefix="wc-click-"))
    saved = dict(os.environ)
    try:
        home = work / "home"
        home.mkdir()
        browser, opened = _recorder(work)
        url_file = work / "url.txt"
        os.environ.update(_environment(home, url_file, browser))
        started = time.monotonic()
        os.startfile(str(binary), cwd=str(binary.parent))
        port = 0
        while time.monotonic() - started < 180:
            if url_file.is_file():
                url = url_file.read_text(encoding="utf-8").strip()
                if url.startswith("http://127.0.0.1:"):
                    port = int(url.rsplit(":", 1)[1].strip("/"))
                    break
            time.sleep(0.2)
        else:
            raise Failed("the program started by the shell did not show a page within 180s")
        print(f"double-click: started in {time.monotonic() - started:.1f}s on port {port}", flush=True)
        record = home / "AppData" / "Roaming" / "White Cliff" / "instance.port"
        pid = int(record.read_text(encoding="ascii").split()[0])
        status, page = _request(port, "GET", "/")
        if status != 200 or "Quit White Cliff" not in page:
            raise Failed("the page after a double-click has no Quit control")
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and not (opened.is_file() and opened.read_text(encoding="utf-8").split()):
            time.sleep(0.2)
        lines = opened.read_text(encoding="utf-8").split() if opened.is_file() else []
        if len(lines) != 1:
            raise Failed(f"expected one browser tab after a double-click, saw {len(lines)}")
        print("double-click: one browser tab", flush=True)
        status, page = _request(port, "POST", "/quit", {"token": _token(page)})
        if status != 200 or "White Cliff is closed" not in page:
            raise Failed("Quit did not show the closed page")
        deadline = time.monotonic() + 10
        while _windows_process_alive(pid):
            if time.monotonic() > deadline:
                raise Failed("the program was still running 10s after Quit")
            time.sleep(0.2)
        if not _port_closed(port):
            raise Failed(f"port {port} still answers after Quit")
        print("double-click: Quit stopped the program and freed the port", flush=True)
    finally:
        os.environ.clear()
        os.environ.update(saved)
        shutil.rmtree(work, ignore_errors=True)


def main(argv: list[str]) -> int:
    try:
        if len(argv) == 2 and argv[0] == "--open-app":
            check_open_app(Path(argv[1]))
        elif len(argv) == 2 and argv[0] == "--double-click":
            check_double_click(Path(argv[1]))
        elif len(argv) == 1:
            check_binary(Path(argv[0]))
        else:
            print(__doc__, file=sys.stderr)
            return 2
    except Failed as exc:
        print(f"FAILED: {exc}", file=sys.stderr)
        return 1
    print("quit smoke passed", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
