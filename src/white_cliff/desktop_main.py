"""Open White Cliff in the browser on this computer."""

from __future__ import annotations

import os
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

from white_cliff.desktop import Desktop, make_server
from white_cliff.identity import app_data_dir


class Instance:
    """One running copy. A second launch opens that copy."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self._fd: int | None = None

    def start_or_url(self, probe, sleep=time.sleep) -> tuple[bool, str | None]:
        """Return (True, None) to start, or (False, url) to open a live copy."""
        self.directory.mkdir(parents=True, exist_ok=True)
        found = self._live(probe)
        if found:
            return False, found
        lock_path = self.directory / "instance.lock"
        fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
        if os.fstat(fd).st_size == 0:
            os.write(fd, b"\0")
        os.lseek(fd, 0, os.SEEK_SET)
        if not _lock(fd):
            os.close(fd)
            for _ in range(40):
                found = self._live(probe)
                if found:
                    return False, found
                sleep(0.05)
            return False, self._live(probe)
        self._fd = fd
        found = self._live(probe)
        if found:
            self._release()
            return False, found
        return True, None

    def publish(self, port: int) -> None:
        path = self.directory / "instance.port"
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, f"{os.getpid()} {int(port)}\n".encode("ascii"))
        finally:
            os.close(fd)

    def _live(self, probe) -> str | None:
        record = read_instance(self.directory)
        if record is None:
            return None
        pid, port = record
        if not pid_alive(pid) or not probe(port):
            return None
        return "http://127.0.0.1:" + str(port) + "/"

    def _release(self) -> None:
        fd = self._fd
        self._fd = None
        if fd is not None:
            os.close(fd)


def read_instance(directory: Path) -> tuple[int, int] | None:
    path = directory / "instance.port"
    try:
        parts = path.read_text(encoding="ascii").split()
        pid, port = int(parts[0]), int(parts[1])
    except (OSError, ValueError, IndexError):
        return None
    if pid <= 0 or port <= 0 or port > 65535:
        return None
    return pid, port


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _lock(fd: int) -> bool:
    if sys.platform == "win32":
        import msvcrt

        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            return False
    import fcntl

    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def probe_port(port: int) -> bool:
    url = f"http://127.0.0.1:{port}/stay"
    try:
        with urllib.request.urlopen(url, timeout=0.4) as response:
            return response.status in {200, 204}
    except (OSError, ValueError):
        return False


def run_until_closed(server, desktop, *, sleep, clock) -> int:
    """Serve until Quit, until the last tab has closed, or until nobody came."""
    try:
        while not desktop.should_quit():
            sleep(0.25)
    except KeyboardInterrupt:
        return 0
    finally:
        server.shutdown()
        server.server_close()
    return 0


def quiet_streams() -> None:
    """A program started by a double-click has no console. Give print a place to go."""
    for name in ("stdout", "stderr"):
        if getattr(sys, name, None) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))


def open_browser(
    url: str,
    desktop,
    *,
    platform: str = sys.platform,
    startfile=None,
    fallback=None,
    environ=None,
    sleep=time.sleep,
    clock=time.monotonic,
    wait: float = 8,
) -> None:
    """Open the page in one browser tab.

    On Windows the default browser is asked once. Some systems report a failure
    after the tab has opened, so the standard opener is tried only when no page
    was asked for within a few seconds.
    """
    environ = os.environ if environ is None else environ
    fallback = fallback or webbrowser.open
    if platform != "win32" or environ.get("BROWSER"):
        fallback(url)
        return
    startfile = startfile or getattr(os, "startfile")
    try:
        startfile(url)
        return
    except OSError:
        pass
    deadline = clock() + wait
    while clock() < deadline:
        if desktop.seen_any():
            return
        sleep(0.25)
    if not desktop.seen_any():
        fallback(url)


def _forget(slot: "Instance") -> None:
    record = read_instance(slot.directory)
    if record is not None and record[0] == os.getpid():
        try:
            (slot.directory / "instance.port").unlink()
        except OSError:
            pass


def note_phase(label: str) -> None:
    """Write a startup mark when the program was started from the download entry."""
    mark = getattr(sys.modules.get("__main__"), "mark", None)
    if callable(mark):
        mark(label)


def _note(url: str) -> None:
    """Leave the address where a caller asked for it, before the browser opens."""
    path = os.environ.get("URL_FILE", "")
    if not path:
        return
    try:
        Path(path).write_text(url + "\n", encoding="utf-8")
    except OSError:
        return


def main() -> int:
    quiet_streams()
    slot = Instance(app_data_dir())
    owner, running = slot.start_or_url(probe_port)
    if running:
        note_phase("already-running")
        _note(running)
        webbrowser.open(running)
        return 0
    if not owner:
        return 0
    desktop = Desktop.create()
    note_phase("before-server")
    server = make_server(desktop)
    note_phase("server-bound")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    slot.publish(port)
    note_phase("published")
    try:
        address = f"http://127.0.0.1:{port}/"
        _note(address)
        threading.Thread(target=open_browser, args=(address, desktop), daemon=True).start()
        return run_until_closed(server, desktop, sleep=time.sleep, clock=time.monotonic)
    except KeyboardInterrupt:
        server.shutdown()
        server.server_close()
        return 0
    finally:
        _forget(slot)


if __name__ == "__main__":
    raise SystemExit(main())
