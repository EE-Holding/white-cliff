#!/usr/bin/env python3
"""Time a Finder open of the Mac download.

Copies the app with ditto, sets the quarantine attribute and then removes it,
and launches it with open. Prints one timestamped line per phase.
"""

from __future__ import annotations

import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

LIMIT = 45.0
SLOW = 8.0
_USER = re.compile(r"/Users/[^/\s]+")


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def say(label: str, phase: str, elapsed: float, extra: str = "") -> None:
    tail = f" {extra}" if extra else ""
    print(f"phase {label} {phase} {_stamp()} elapsed {elapsed:.3f}{tail}", flush=True)


def public(text: str) -> str:
    return _USER.sub("<user>", text).replace("\n", " ")[:300]


def _run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True)


def _processes(token: str) -> list[tuple[str, str]]:
    return _matching(token, token_only=True)


def _app_processes(token: str) -> list[tuple[str, str]]:
    return _matching(token, token_only=False)


def _matching(token: str, *, token_only: bool) -> list[tuple[str, str]]:
    shown = _run(["ps", "-ax", "-o", "pid=,stat=,command="]).stdout
    found = []
    for line in shown.splitlines():
        parts = line.split(None, 2)
        if len(parts) < 3 or not parts[0].isdigit():
            continue
        command = parts[2]
        if int(parts[0]) in {os.getpid(), os.getppid()}:
            continue
        if "time_finder_open.py" in command or "/bin/open" in command or command.startswith("open "):
            continue
        if token in command or (not token_only and "White Cliff" in command):
            found.append((parts[0], parts[1]))
    return found


def _listening(pids: list[str]) -> int | None:
    if not pids:
        return None
    shown = _run(
        ["lsof", "-nP", "-a", "-p", ",".join(pids), "-iTCP@127.0.0.1", "-sTCP:LISTEN"]
    ).stdout
    for line in shown.splitlines():
        for part in line.split():
            if part.startswith("127.0.0.1:"):
                try:
                    return int(part.rsplit(":", 1)[-1])
                except ValueError:
                    continue
    return None


def _kill(token: str, *, apps: bool = False) -> None:
    for pid, _stat in _matching(token, token_only=not apps):
        try:
            os.kill(int(pid), signal.SIGKILL)
        except OSError:
            pass


def _port_open(path: Path) -> int | None:
    try:
        parts = path.read_text(encoding="ascii").split()
        port = int(parts[1])
    except (OSError, ValueError, IndexError):
        return None
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.2):
            return port
    except OSError:
        return None


def _copy(src: Path, dest: Path) -> None:
    if dest.exists():
        shutil.rmtree(dest)
    subprocess.run(["ditto", str(src), str(dest)], check=True)


def _quarantine_cycle(app: Path) -> None:
    _run(["xattr", "-w", "com.apple.quarantine", "0083;00000000;Safari;", str(app)])
    _run(["xattr", "-dr", "com.apple.quarantine", str(app)])


def _xattr_names(app: Path) -> str:
    shown = _run(["xattr", "-r", str(app)]).stdout
    names = sorted({line.split(":")[-1].strip() for line in shown.splitlines() if ":" in line})
    return ",".join(names) if names else "none"


def _sign_bundle(app: Path) -> int:
    return _run(["codesign", "--force", "--sign", "-", str(app)]).returncode


def as_bootloader(app: Path) -> bool:
    macos = app / "Contents" / "MacOS"
    binary = macos / "white-cliff-bin"
    launcher = macos / "White Cliff"
    if binary.is_file():
        launcher.unlink(missing_ok=True)
        binary.rename(launcher)
    if not launcher.is_file():
        return False
    _sign_bundle(app)
    return True


def as_script(app: Path) -> bool:
    macos = app / "Contents" / "MacOS"
    binary = macos / "white-cliff-bin"
    launcher = macos / "White Cliff"
    if not binary.is_file():
        return False
    launcher.write_text(
        "#!/bin/sh\n"
        'if [ -n "${WC_PHASE_LOG-}" ]; then\n'
        "  printf 'phase launcher\\n' >> \"$WC_PHASE_LOG\"\n"
        "fi\n"
        'here=$(CDPATH= cd -- "$(dirname "$0")" && pwd)\n'
        'exec "$here/white-cliff-bin"\n',
        encoding="utf-8",
    )
    launcher.chmod(0o755)
    _sign_bundle(app)
    return True


def as_executable_only(app: Path) -> bool:
    macos = app / "Contents" / "MacOS"
    binary = macos / "white-cliff-bin"
    launcher = macos / "White Cliff"
    if binary.is_file():
        launcher.unlink(missing_ok=True)
        binary.rename(launcher)
    if not launcher.is_file():
        return False
    _run(["codesign", "--remove-signature", str(app)])
    return _run(["codesign", "--force", "--sign", "-", str(launcher)]).returncode == 0


def _watch(label: str, token: str, home: Path, phase_file: Path, started: float, limit: float) -> float | None:
    port_file = home / "Library" / "Application Support" / "White Cliff" / "instance.port"
    deadline = time.monotonic() + limit
    seen = False
    uninterruptible = False
    phase_at = 0
    gone_since: float | None = None
    while time.monotonic() < deadline:
        now = time.monotonic()
        procs = _processes(token)
        if procs and not seen:
            seen = True
            say(label, "process-seen", now - started, procs[0][1])
        if procs and not uninterruptible and any("U" in stat for _pid, stat in procs):
            uninterruptible = True
            say(label, "process-uninterruptible", now - started)
        if seen and not procs:
            gone_since = now if gone_since is None else gone_since
            if now - gone_since > 2:
                say(label, "process-exited", now - started)
                return None
        else:
            gone_since = None
        if phase_file.is_file():
            text = phase_file.read_text(encoding="utf-8", errors="replace")
            if len(text) > phase_at:
                for line in text[phase_at:].splitlines():
                    if line.strip():
                        say(label, "app", now - started, public(line.strip()))
                phase_at = len(text)
        port = _port_open(port_file)
        if port is not None:
            say(label, "port-open", now - started, str(port))
            return now - started
        time.sleep(0.05)
    say(label, "gave-up", time.monotonic() - started)
    return None


def _open(label: str, app: Path, home: Path, work: Path, limit: float = LIMIT) -> float | None:
    phase_file = work / f"{label}.phases"
    url_file = work / f"{label}.url"
    started = time.monotonic()
    cmd = [
        "open",
        "-n",
        "--env",
        f"HOME={home}",
        "--env",
        f"WC_PHASE_LOG={phase_file}",
        "--env",
        f"URL_FILE={url_file}",
        "--env",
        "BROWSER=/usr/bin/true",
        str(app),
    ]
    say(label, "open-invoked", 0.0)
    # open does not exit while a warning is on screen. Do not wait for it.
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        return _watch(label, work.name, home, phase_file, started, limit)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)


def measure(src: Path, label: str, mutate, *, block_first: bool = False, block_limit: float = 45) -> float | None:
    work = Path(tempfile.mkdtemp(prefix=f"wc-time-{uuid.uuid4().hex[:8]}-"))
    home = work / "home"
    home.mkdir()
    app = work / "White Cliff.app"
    try:
        _copy(src, app)
        if mutate is not None and not mutate(app):
            say(label, "not-built", 0.0)
            return None
        if block_first:
            _run(["xattr", "-w", "com.apple.quarantine", "0083;00000000;Safari;", str(app)])
            say(label, "quarantine-on", 0.0)
            _open(label + "-blocked", app, home, work, limit=block_limit)
            _kill(work.name)
            time.sleep(0.3)
        _quarantine_cycle(app)
        say(label, "quarantine-cleared", 0.0, _xattr_names(app))
        assessed = _run(["spctl", "--assess", "--type", "execute", str(app)])
        say(label, "spctl", 0.0, "accepted" if assessed.returncode == 0 else "rejected")
        elapsed = _open(label, app, home, work)
        _kill(work.name)
        time.sleep(0.3)
        if not block_first:
            again = _open(label + "-again", app, home, work)
            say(label, "second-open", again if again is not None else -1.0)
            _kill(work.name)
        return elapsed
    finally:
        _kill(work.name)
        shutil.rmtree(work, ignore_errors=True)


def _open_plain(label: str, app: Path, work: Path, limit: float) -> float | None:
    """Launch with open, the way a double-click does, and time the listening port."""
    port_file = Path.home() / "Library" / "Application Support" / "White Cliff" / "instance.port"
    try:
        port_file.unlink()
    except OSError:
        pass
    started = time.monotonic()
    say(label, "open-invoked", 0.0)
    proc = subprocess.Popen(["open", str(app)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    seen = False
    try:
        while time.monotonic() < started + limit:
            now = time.monotonic()
            procs = _app_processes(work.name)
            if procs and not seen:
                seen = True
                say(label, "process-seen", now - started, procs[0][1])
            port = _listening([pid for pid, _stat in procs])
            if port is not None:
                say(label, "port-listen", now - started, str(port))
                return now - started
            time.sleep(0.05)
        say(label, "gave-up", time.monotonic() - started)
        return None
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)


def measure_published_v010() -> dict[str, float | None]:
    """Time the published v0.1.0 zip: quarantine, a blocked open, then open again."""
    import urllib.request

    name = (
        "WhiteCliff-Mac-Apple-silicon.zip"
        if os.uname().machine == "arm64"
        else "WhiteCliff-Mac-Intel.zip"
    )
    url = f"https://github.com/EE-Holding/white-cliff/releases/download/v0.1.0/{name}"
    work = Path(tempfile.mkdtemp(prefix="wc-v010-"))
    found: dict[str, float | None] = {}
    try:
        archive = work / name
        try:
            urllib.request.urlretrieve(url, archive)
        except OSError as exc:
            say("v0.1.0", "download-failed", 0.0, type(exc).__name__)
            return found
        value = f"0083;{int(time.time()):x};Safari;{uuid.uuid4().hex.upper()}"
        _run(["xattr", "-w", "com.apple.quarantine", value, str(archive)])
        extracted = work / "unzipped"
        extracted.mkdir()
        subprocess.run(["ditto", "-x", "-k", str(archive), str(extracted)], check=True)
        quarantine = _run(["xattr", "-p", "com.apple.quarantine", str(archive)]).stdout.strip()
        _run(["xattr", "-r", "-w", "com.apple.quarantine", quarantine, str(extracted)])
        apps = [path for path in extracted.rglob("White Cliff.app") if path.is_dir()]
        if len(apps) != 1:
            say("v0.1.0", "missing-app", 0.0, str(len(apps)))
            return found
        app = apps[0]
        say("v0.1.0", "quarantine-on", 0.0)
        _open_plain("v0.1.0-blocked", app, work, 90)
        _kill(work.name, apps=True)
        time.sleep(0.3)
        _run(["xattr", "-dr", "com.apple.quarantine", str(app)])
        say("v0.1.0", "quarantine-cleared", 0.0, _xattr_names(app))
        assessed = _run(["spctl", "--assess", "--type", "execute", str(app)])
        say("v0.1.0", "spctl", 0.0, "accepted" if assessed.returncode == 0 else "rejected")
        found["v0.1.0-after-block"] = _open_plain("v0.1.0", app, work, LIMIT)
        _kill(work.name, apps=True)
        return found
    finally:
        _kill(work.name, apps=True)
        shutil.rmtree(work, ignore_errors=True)


def main(argv: list[str]) -> int:
    if sys.platform != "darwin":
        print("phase host not-a-mac", flush=True)
        return 0
    if len(argv) != 1:
        print("usage: time_finder_open.py APP", file=sys.stderr)
        return 2
    src = Path(argv[0])
    if not src.exists():
        print("phase missing-app", flush=True)
        return 1
    kind = "stub" if (src / "Contents" / "MacOS" / "white-cliff-bin").is_file() else "program"
    print(f"phase setup built-launcher {kind}", flush=True)
    published = measure_published_v010()
    for name, elapsed in published.items():
        shown = "none" if elapsed is None else f"{elapsed:.3f}"
        print(f"result {name} {shown}", flush=True)
    results: dict[str, float | None] = {}
    results.update(published)
    results["bootloader"] = measure(src, "bootloader", as_bootloader)
    results["bootloader-after-block"] = measure(
        src, "bootloader-after-block", as_bootloader, block_first=True
    )
    results["shipped"] = measure(src, "shipped", None)
    results["shipped-after-block"] = measure(src, "shipped-after-block", None, block_first=True)
    results["script-after-block"] = measure(src, "script-after-block", as_script, block_first=True)
    results["executable-only-after-block"] = measure(
        src, "executable-only-after-block", as_executable_only, block_first=True
    )
    for name, elapsed in results.items():
        shown = "none" if elapsed is None else f"{elapsed:.3f}"
        print(f"result {name} {shown}", flush=True)
    shipped = results.get("shipped")
    if shipped is None or shipped > SLOW:
        print("result shipped-slow", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
