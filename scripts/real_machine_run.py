"""Run a downloaded White Cliff release on a real Mac or Windows runner, the way a person would.

    python scripts/real_machine_run.py TAG ASSET OUTDIR
    python scripts/real_machine_run.py --ci-run RUN_ID ASSET OUTDIR

Downloads ASSET and SHA256SUMS.txt from the public release TAG and checks the sum.
When CI_RUN_ID is set, or --ci-run is given, it instead downloads the zip built by that
run of ci.yml and checks the sum shipped beside it. It marks the zip
as downloaded from the internet (com.apple.quarantine on a Mac, Mark-of-the-Web on Windows),
unzips it, opens the app the way a double-click does, and records whether Gatekeeper or
SmartScreen stops it. If it does, the run takes a screenshot of the block, records the step as
BLOCKED, then stands in for the human's way past it (Mac: remove the quarantine, which stands in
for Privacy & Security > Open Anyway; Windows: Unblock-File, which stands in for More info > Run
anyway) and goes on. It then types the name and email, explains AAPL twice, each time from a
fresh unzip with empty app data, and writes the pages, screenshots, links, steps.txt and
result.json to OUTDIR.

Nothing here can wait forever: every launch, wait, command and browser action has a hard timeout
(WC_RM_STEP_TIMEOUT_S, default 90), child processes are killed on a timeout, and a watchdog ends
the whole run after WC_RM_BUDGET_S (default 1200 s, well inside the 30-minute job limit),
writing result.json first.

Result per machine (result.json): "first_run_blocked" (friction) is kept apart from "result"
(correctness). PASS only if everything after the stand-in passed.

No name or email is written here. They come only from WC_TEST_NAME and WC_TEST_EMAIL, and their
values are replaced in every line this script writes.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
from pathlib import Path

import psutil

REPO = "EE-Holding/white-cliff"
MAC = sys.platform == "darwin"
WIN = sys.platform == "win32"


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, "") or default)
    except ValueError:
        return default


STEP_TIMEOUT = _env_float("WC_RM_STEP_TIMEOUT_S", 90)        # every launch/wait/command
EXPLAIN_TIMEOUT = _env_float("WC_RM_EXPLAIN_TIMEOUT_S", 180)  # the app fetching a filing from sec.gov
DOWNLOAD_TIMEOUT = _env_float("WC_RM_DOWNLOAD_TIMEOUT_S", 300)
BUDGET = _env_float("WC_RM_BUDGET_S", 1200)                   # the whole run

NAME = os.environ.get("WC_TEST_NAME", "")
EMAIL = os.environ.get("WC_TEST_EMAIL", "")
UA = f"{NAME} {EMAIL}"
WORK = Path.home() / "Downloads" / "wc-real-machine"
TAG = ASSET = CI_RUN = ""
OUT = Path("out").resolve()
LOG = None
T0 = time.time()
SUMMARY: dict = {"result": "FAIL", "reason": "not finished", "steps": [], "runs": {}}
_LOCK = threading.RLock()
_SPAWNED: list[subprocess.Popen] = []


def init(argv: list[str]) -> None:
    global TAG, ASSET, OUT, LOG, CI_RUN
    args = argv[1:]
    CI_RUN = os.environ.get("CI_RUN_ID", "").strip()
    if args and args[0] == "--ci-run":
        if len(args) != 4:
            raise SystemExit("usage: real_machine_run.py --ci-run RUN_ID ASSET OUTDIR")
        CI_RUN = args[1].strip()
        ASSET, OUT = args[2], Path(args[3]).resolve()
    elif len(args) != 3:
        raise SystemExit("usage: real_machine_run.py TAG ASSET OUTDIR")
    else:
        TAG, ASSET, OUT = args[0], args[1], Path(args[2]).resolve()
    if CI_RUN:
        TAG = "ci-" + CI_RUN
    OUT.mkdir(parents=True, exist_ok=True)
    LOG = open(OUT / "steps.txt", "a", encoding="utf-8")


def scrub(text: str) -> str:
    """Never let the test name or email (or anything else typed into the app) reach a log."""
    for secret, label in ((EMAIL, "<test-email>"), (NAME, "<test-name>")):
        if secret:
            text = text.replace(secret, label)
    return text


def step(text: str) -> None:
    line = scrub(time.strftime("%Y-%m-%dT%H:%M:%SZ ", time.gmtime()) + f"(+{time.time() - T0:6.1f}s) {text}")
    with _LOCK:
        if LOG:
            LOG.write(line + "\n")
            LOG.flush()
    print(line, flush=True)


def record(name: str, status: str, detail: str = "") -> None:
    """status is PASS, FAIL, BLOCKED or INFO; it lands in result.json next to the log line."""
    with _LOCK:
        SUMMARY["steps"].append({"step": name, "status": status, "detail": scrub(detail)[:600],
                                 "at_s": round(time.time() - T0, 1)})
    step(f"[{status}] {name}" + (f": {detail}" if detail else ""))


def write_summary() -> None:
    with _LOCK:
        SUMMARY["elapsed_s"] = round(time.time() - T0, 1)
        SUMMARY["tag"], SUMMARY["asset"] = TAG, ASSET
        SUMMARY["step_timeout_s"], SUMMARY["budget_s"] = STEP_TIMEOUT, BUDGET
        text = scrub(json.dumps(SUMMARY, indent=2, default=str))
        try:
            (OUT / "result.json").write_text(text, encoding="utf-8")
        except OSError:
            pass


# ---------------------------------------------------------------- processes with hard timeouts

def kill_tree(proc: psutil.Process) -> None:
    try:
        kids = proc.children(recursive=True)
    except psutil.Error:
        kids = []
    for p in kids + [proc]:
        try:
            p.kill()
        except psutil.Error:
            pass


def run(cmd: list[str], timeout: float | None = None, check: bool = False) -> tuple[int | None, str]:
    """Run a command with a hard timeout. Returns (exit code or None if it timed out, output).
    On a timeout the command and everything it started is killed."""
    timeout = STEP_TIMEOUT if timeout is None else timeout
    try:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True,
                             errors="replace")
    except OSError as exc:
        return 127, f"could not start {cmd[0]}: {exc}"
    try:
        out, _ = p.communicate(timeout=timeout)
        if check and p.returncode:
            raise subprocess.CalledProcessError(p.returncode, cmd, out)
        return p.returncode, (out or "").strip()
    except subprocess.TimeoutExpired:
        kill_tree(psutil.Process(p.pid))
        try:
            out, _ = p.communicate(timeout=5)
        except Exception:
            out = ""
        return None, f"TIMEOUT after {timeout:.0f}s: {' '.join(cmd[:3])}... " + (out or "").strip()[-500:]


def sh(cmd: list[str], timeout: float | None = None) -> str:
    return run(cmd, timeout)[1]


def spawn(cmd: list[str]) -> subprocess.Popen:
    """Start something that may never return (open, a launcher) without waiting for it."""
    p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    _SPAWNED.append(p)
    return p


def call_with_timeout(fn, timeout: float, *args):
    """Run fn(*args) in a daemon thread; (True, value) or (False, error text) if it did not finish."""
    box: dict = {}

    def target() -> None:
        try:
            box["v"] = fn(*args)
        except BaseException as exc:  # noqa: BLE001
            box["e"] = f"{type(exc).__name__}: {exc}"

    t = threading.Thread(target=target, daemon=True)
    t.start()
    t.join(timeout)
    if t.is_alive():
        return False, f"TIMEOUT after {timeout:.0f}s"
    if "e" in box:
        return False, box["e"]
    return True, box.get("v")


def app_procs() -> list[psutil.Process]:
    """The app and anything started from the unzipped folder (the bundled Python, an orphaned launcher)."""
    out = []
    me = {os.getpid(), os.getppid()}
    for p in psutil.process_iter(["name", "exe"]):
        try:
            name = p.info["name"] or ""
            exe = p.info["exe"] or ""
            if p.pid in me:
                continue
            if name.startswith("White Cliff") or (str(WORK) in exe and exe):
                out.append(p)
        except psutil.Error:
            continue
    return out


def cleanup_processes(why: str) -> None:
    for p in _SPAWNED:
        if p.poll() is None:
            kill_tree(psutil.Process(p.pid))
    _SPAWNED.clear()
    left = app_procs()
    for p in left:
        kill_tree(p)
    if MAC:  # a Gatekeeper dialog can stay on screen; its agent restarts by itself
        run(["killall", "CoreServicesUIAgent"], 10)
    if left:
        step(f"cleanup ({why}): killed {len(left)} leftover process(es)")


# ---------------------------------------------------------------- screenshots

PS_SHOT = (
    "Add-Type -AssemblyName System.Windows.Forms,System.Drawing;"
    "$b=[System.Windows.Forms.Screen]::PrimaryScreen.Bounds;"
    "$bmp=New-Object System.Drawing.Bitmap $b.Width,$b.Height;"
    "$g=[System.Drawing.Graphics]::FromImage($bmp);"
    "$g.CopyFromScreen($b.Location,[System.Drawing.Point]::Empty,$b.Size);"
    "$bmp.Save('%s',[System.Drawing.Imaging.ImageFormat]::Png);$g.Dispose();$bmp.Dispose()"
)


def screenshot(path: Path) -> bool:
    """Capture the desktop. Returns True if a file was written. Never blocks longer than 30 s."""
    try:
        if MAC:
            run(["screencapture", "-x", str(path)], 30)
        elif WIN:
            run(["powershell", "-NoProfile", "-NonInteractive", "-Command", PS_SHOT % str(path).replace("'", "''")], 30)
        else:
            return False
        if not path.is_file() and not MAC:
            from PIL import ImageGrab
            ImageGrab.grab(all_screens=True).save(path)
    except Exception as exc:  # a headless session may not allow it
        step(f"desktop screenshot not taken: {exc}")
    ok = path.is_file()
    if not ok:
        step(f"desktop screenshot {path.name} was not written")
    return ok


# ---------------------------------------------------------------- the steps

def machine() -> None:
    info = {"platform": platform.platform(), "machine": platform.machine(), "runner_image": os.environ.get("ImageOS", ""),
            "runner_image_version": os.environ.get("ImageVersion", "")}
    if MAC:
        info["sw_vers"] = sh(["sw_vers"])
        info["gatekeeper_status"] = sh(["spctl", "--status"])
    if WIN:
        info["os"] = sh(["powershell", "-NoProfile", "-Command",
                         "(Get-CimInstance Win32_OperatingSystem | Select Caption,Version,BuildNumber,OSArchitecture | Format-List | Out-String)"])
        info["smartscreen"] = sh(["powershell", "-NoProfile", "-Command",
                                  "Get-ItemProperty 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Explorer' -Name SmartScreenEnabled -ErrorAction SilentlyContinue | Out-String;"
                                  "Get-ItemProperty 'HKLM:\\SOFTWARE\\Policies\\Microsoft\\Windows\\System' -ErrorAction SilentlyContinue | Out-String;"
                                  "Get-MpComputerStatus -ErrorAction SilentlyContinue | Select AMServiceEnabled,RealTimeProtectionEnabled | Out-String"])
    (OUT / "machine.json").write_text(scrub(json.dumps(info, indent=2)))
    step("machine: " + json.dumps(info))
    SUMMARY["machine"] = info


def fetch(url: str, dest: Path) -> None:
    """Download with a socket timeout on every read and a cap on the whole download."""
    end = time.time() + DOWNLOAD_TIMEOUT
    with urllib.request.urlopen(url, timeout=STEP_TIMEOUT) as resp, open(dest, "wb") as fh:
        while True:
            chunk = resp.read(1 << 20)
            if not chunk:
                return
            fh.write(chunk)
            if time.time() > end:
                raise TimeoutError(f"download longer than {DOWNLOAD_TIMEOUT:.0f}s")


def _choose_artifact(artifacts: list, asset: str) -> dict | None:
    live = [item for item in artifacts if not item.get("expired")]
    by_name = {item.get("name"): item for item in live}
    stem = asset[:-4] if asset.endswith(".zip") else asset
    if stem in by_name:
        return by_name[stem]
    if "Mac" in asset and "WhiteCliff-Mac" in by_name:
        return by_name["WhiteCliff-Mac"]
    if "Windows" in asset and "WhiteCliff-Windows" in by_name:
        return by_name["WhiteCliff-Windows"]
    return None


class _DropAuthOnOtherHost(urllib.request.HTTPRedirectHandler):
    """Follow the artifact redirect, but do not send the API token to the blob host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is None:
            return None
        old = urllib.parse.urlparse(req.full_url).hostname
        host = urllib.parse.urlparse(new.full_url).hostname
        if old != host:
            for key in list(new.headers):
                if key.lower() == "authorization":
                    del new.headers[key]
            for key in list(getattr(new, "unredirected_hdrs", {})):
                if key.lower() == "authorization":
                    del new.unredirected_hdrs[key]
        return new


def _http_note(exc: urllib.error.HTTPError, url: str) -> str:
    failed = getattr(exc, "url", None) or url
    host = urllib.parse.urlparse(str(failed)).hostname or "unknown"
    return f"HTTP {exc.code} from {host}"


def _safe_detail(exc: BaseException) -> str:
    text = str(exc)
    if isinstance(exc, RuntimeError) and text.startswith("HTTP ") and "://" not in text and "Bearer" not in text:
        return text
    return type(exc).__name__


def _github(url: str) -> bytes:
    token = os.environ.get("GITHUB_TOKEN", "")
    if not token:
        raise RuntimeError("GITHUB_TOKEN is not set")
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": "Bearer " + token,
            "User-Agent": "white-cliff-real-machine",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    opener = urllib.request.build_opener(_DropAuthOnOtherHost)
    try:
        with opener.open(request, timeout=STEP_TIMEOUT) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        raise RuntimeError(_http_note(exc, url)) from None


def download_ci() -> Path | None:
    """Download the zip a ci.yml run built, and check the sum stored beside it."""
    WORK.mkdir(parents=True, exist_ok=True)
    api = f"https://api.github.com/repos/{REPO}/actions/runs/{CI_RUN}/artifacts?per_page=100"
    try:
        payload = json.loads(_github(api).decode("utf-8"))
    except Exception as exc:
        record("download CI artifacts", "FAIL", _safe_detail(exc))
        return None
    artifacts = payload.get("artifacts") or []
    chosen = _choose_artifact(artifacts, ASSET)
    if not chosen:
        names = ", ".join(str(item.get("name", "")) for item in artifacts)
        record("download CI artifacts", "FAIL", "no matching artifact among " + names[:300])
        return None
    step(f"CI run {CI_RUN} artifact {chosen.get('name')}")
    try:
        blob = _github(str(chosen.get("archive_download_url", "")))
    except Exception as exc:
        record("download CI artifacts", "FAIL", _safe_detail(exc))
        return None
    archive = WORK / "ci-artifact.zip"
    archive.write_bytes(blob)
    unpacked = WORK / "ci-unpacked"
    if unpacked.exists():
        shutil.rmtree(unpacked)
    unpacked.mkdir()
    with zipfile.ZipFile(archive) as packed:
        packed.extractall(unpacked)
    zips = [path for path in unpacked.glob("*.zip") if path.is_file()]
    sums = unpacked / "SHA256SUMS"
    if len(zips) != 1 or not sums.is_file():
        record("download CI artifacts", "FAIL", "artifact did not contain one zip and SHA256SUMS")
        return None
    inner = zips[0]
    want = {}
    for line in sums.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) >= 2:
            want[parts[1].lstrip("*")] = parts[0]
    got = hashlib.sha256(inner.read_bytes()).hexdigest()
    expected = want.get(inner.name)
    ok = expected is not None and got == expected
    record(
        "sha256 matches the CI artifact",
        "PASS" if ok else "FAIL",
        f"{inner.name} {got} expected {expected}",
    )
    if not ok:
        return None
    dest = WORK / ASSET
    dest.write_bytes(inner.read_bytes())
    step(f"downloaded CI artifact {chosen.get('name')} as {ASSET}")
    return dest


def download() -> Path | None:
    if CI_RUN:
        return download_ci()
    WORK.mkdir(parents=True, exist_ok=True)
    base = f"https://github.com/{REPO}/releases/download/{TAG}/"
    for name in (ASSET, "SHA256SUMS.txt"):
        try:
            fetch(base + name, WORK / name)
        except Exception as exc:
            record(f"download {name}", "FAIL", f"{type(exc).__name__}: {exc}")
            return None
        step(f"downloaded {base + name}")
    want = {l.split()[1].lstrip("*"): l.split()[0] for l in (WORK / "SHA256SUMS.txt").read_text().splitlines() if len(l.split()) >= 2}
    got = hashlib.sha256((WORK / ASSET).read_bytes()).hexdigest()
    ok = got == want.get(ASSET)
    record("sha256 matches SHA256SUMS.txt", "PASS" if ok else "FAIL", f"{ASSET} {got} expected {want.get(ASSET)}")
    return WORK / ASSET if ok else None


def mark_downloaded(path: Path) -> None:
    if MAC:
        value = f"0083;{int(time.time()):x};Safari;{str(uuid.uuid4()).upper()}"
        run(["xattr", "-w", "com.apple.quarantine", value, str(path)], check=True)
        step(f"quarantine set on the zip like Safari: {sh(['xattr', '-p', 'com.apple.quarantine', str(path)])}")
    if WIN:
        if CI_RUN:
            host = f"https://github.com/{REPO}/actions/runs/{CI_RUN}"
        else:
            host = f"https://github.com/{REPO}/releases/download/{TAG}/{ASSET}"
        with open(str(path) + ":Zone.Identifier", "w", encoding="ascii") as ads:
            ads.write(f"[ZoneTransfer]\r\nZoneId=3\r\nHostUrl={host}\r\n")
        step("Mark-of-the-Web (ZoneId=3) set on the zip like Edge")


def unzip(zip_path: Path, dest: Path) -> tuple[Path, dict]:
    """Returns the thing to double-click and what the OS said about it (spctl verdict, Authenticode)."""
    if dest.exists():
        shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True)
    facts: dict = {}
    if MAC:
        # Archive Utility (a double-click on the zip) copies the zip's quarantine to every file.
        run(["ditto", "-x", "-k", str(zip_path), str(dest)], check=True)
        q = sh(["xattr", "-p", "com.apple.quarantine", str(zip_path)])
        run(["xattr", "-r", "-w", "com.apple.quarantine", q, str(dest)], check=True)
        app = next(dest.rglob("White Cliff.app"))
        facts["quarantine"] = sh(["xattr", "-p", "com.apple.quarantine", str(app)])
        step(f"unzipped; app quarantine: {facts['quarantine']}")
        step("codesign: " + sh(["codesign", "-dv", "--verbose=2", str(app)]).replace("\n", " | "))
        facts["spctl"] = sh(["spctl", "--assess", "--type", "execute", "-vv", str(app)]).replace("\n", " | ")
        step("spctl assess: " + facts["spctl"])
        return app, facts
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(dest)
    zone = (Path(str(zip_path) + ":Zone.Identifier")).read_text(encoding="ascii")
    for f in dest.rglob("*"):
        if f.is_file():  # Explorer's Extract All copies the zip's Mark-of-the-Web to every file.
            with open(str(f) + ":Zone.Identifier", "w", encoding="ascii") as ads:
                ads.write(zone)
    exe = next(dest.rglob("White Cliff.exe"))
    step(f"unzipped; exe Mark-of-the-Web: {Path(str(exe) + ':Zone.Identifier').read_text(encoding='ascii')!r}")
    facts["root"] = str(dest)
    facts["authenticode"] = sh(["powershell", "-NoProfile", "-Command", f"(Get-AuthenticodeSignature '{exe}').Status"])
    step("Authenticode: " + facts["authenticode"])
    return exe, facts


def app_dirs() -> list[Path]:
    if MAC:
        return [Path.home() / "Library/Application Support/White Cliff", Path.home() / "Library/Caches/White Cliff"]
    return [Path(os.environ["APPDATA"]) / "White Cliff", Path(os.environ["LOCALAPPDATA"]) / "White Cliff"]


def wait_port(limit: float) -> int | None:
    end = time.time() + limit
    while time.time() < end:
        for p in app_procs():
            try:
                for c in p.net_connections(kind="tcp"):
                    if c.status == psutil.CONN_LISTEN and c.laddr.ip == "127.0.0.1":
                        return c.laddr.port
            except (psutil.AccessDenied, psutil.NoSuchProcess):
                continue
        time.sleep(0.5)
    return None


def windows_window_titles() -> list[str]:
    """Titles of visible windows, so the block can be named from the one that is open."""
    script = WORK / "window-titles.ps1"
    script.write_text(
        "Add-Type -TypeDefinition @'\n"
        "using System;\n"
        "using System.Text;\n"
        "using System.Collections.Generic;\n"
        "using System.Runtime.InteropServices;\n"
        "public class WcTitles {\n"
        "  public delegate bool EnumProc(IntPtr hWnd, IntPtr lParam);\n"
        '  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc cb, IntPtr lParam);\n'
        '  [DllImport("user32.dll")] public static extern int GetWindowText(IntPtr hWnd, StringBuilder s, int n);\n'
        '  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);\n'
        "  public static string All() {\n"
        "    var list = new List<string>();\n"
        "    EnumWindows((h, l) => {\n"
        "      if (!IsWindowVisible(h)) return true;\n"
        "      var sb = new StringBuilder(512);\n"
        "      GetWindowText(h, sb, sb.Capacity);\n"
        "      var t = sb.ToString();\n"
        "      if (t.Length > 0) list.Add(t);\n"
        "      return true;\n"
        "    }, IntPtr.Zero);\n"
        '    return string.Join("\\n", list);\n'
        "  }\n"
        "}\n"
        "'@\n"
        "[WcTitles]::All()\n",
        encoding="utf-8",
    )
    text = sh(["powershell", "-NoProfile", "-File", str(script)], 20)
    return [line.strip() for line in text.splitlines() if line.strip()]


def windows_block_reason(facts: dict) -> str:
    titles = windows_window_titles()
    step("windows window titles: " + " | ".join(titles)[:500])
    blob = "\n".join(titles)
    if "Open File - Security Warning" in blob:
        return "Open File security warning (publisher could not be verified)"
    if "Windows protected your PC" in blob or "Windows Security" in blob:
        return "SmartScreen"
    return (
        f"no security window title in {STEP_TIMEOUT:.0f} s "
        f"(Authenticode {facts.get('authenticode', '?')})"
    )


def seal_is_broken(spctl: str, dialog: str) -> bool:
    """A person cannot get past a bundle whose seal was modified. Open Anyway does not apply."""
    text = f"{spctl}\n{dialog}".lower()
    return any(word in text for word in ("invalid", "modified", "damaged"))


def mac_dialog_text() -> str:
    _rc, out = run(
        ["osascript", "-e", 'tell application "System Events" to get value of static text of every window of every process'],
        15,
    )
    return out or ""


def double_click(target: Path) -> str:
    """What a double-click does. Returns at once; whether the app really started is wait_port's job."""
    if MAC:
        p = spawn(["open", str(target)])  # what Finder does; it can sit behind a Gatekeeper dialog
        return f"open pid {p.pid}"
    # ShellExecute, what Explorer does; run it off-thread so a SmartScreen prompt cannot hold us
    ok, info = call_with_timeout(os.startfile, 30, str(target))
    return "ShellExecute returned" if ok else f"ShellExecute: {info}"


def stand_in(target: Path, tag: str, root: str | None = None) -> str:
    """The headless stand-in for the human's way past the block. A person does this with clicks."""
    if MAC:
        rc, out = run(["xattr", "-dr", "com.apple.quarantine", str(target)])
        what = "xattr -dr com.apple.quarantine (stands in for Privacy & Security > Open Anyway)"
    else:
        rc, out = run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                       f"Get-ChildItem -LiteralPath '{root or target.parent}' -Recurse -File -Force | Unblock-File; Unblock-File -LiteralPath '{target}'"])
        what = "Unblock-File on the extracted folder (stands in for More info > Run anyway)"
    return f"{what}; exit {rc}" + (f"; {out[-200:]}" if out else "")


def open_like_a_person(target: Path, tag: str, facts: dict, run_info: dict) -> int | None:
    """Double-click with the download mark on. If nothing opens within the timeout: screenshot,
    record BLOCKED, stand in for the human, double-click again."""
    t_open = time.time()
    how = double_click(target)
    step(f"{tag}: double-clicked ({how}) with the download mark still on")
    port = wait_port(STEP_TIMEOUT)
    shot = OUT / f"{tag}-blocked-desktop.png"
    if port:
        run_info.update(first_run_blocked=False, first_page_seconds=round(time.time() - t_open, 1))
        record(f"{tag}: open with download mark", "PASS", f"app started on its own (port {port}); no Gatekeeper/SmartScreen stop on this runner")
        return port
    took = screenshot(shot)  # at the moment of the block, before anything is killed or changed
    dialog = mac_dialog_text() if MAC else ""
    if MAC:
        reason = f"Gatekeeper: spctl {facts.get('spctl', '?')[:300]!r}, app did not open in {STEP_TIMEOUT:.0f} s"
    else:
        reason = windows_block_reason(facts)
    run_info.update(first_run_blocked=True, block_reason=reason, block_screenshot=shot.name if took else None)
    if seal_is_broken(str(facts.get("spctl", "")), dialog or reason):
        run_info["damaged"] = True
        run_info["result"] = "FAIL"
        record(
            f"{tag}: open with download mark",
            "FAIL",
            reason + (f"; dialog {dialog[:200]}" if dialog else "") + (f"; screenshot {shot.name}" if took else ""),
        )
        cleanup_processes(f"{tag} after a damaged bundle")
        return None
    record(f"{tag}: open with download mark", "BLOCKED", reason + (f"; screenshot {shot.name}" if took else "; no screenshot could be taken"))
    if MAC:
        step(sh(["log", "show", "--last", "3m", "--predicate", "subsystem == 'com.apple.syspolicy' OR process == 'syspolicyd'", "--style", "compact"], 60)[-3000:])
    cleanup_processes(f"{tag} after block")
    note = stand_in(target, tag, facts.get("root"))
    run_info["stand_in"] = note
    record(f"{tag}: stand-in for the human's way past the block", "INFO", note)
    t_relaunch = time.time()
    step(f"{tag}: double-clicked again ({double_click(target)})")
    port = wait_port(STEP_TIMEOUT)
    if not port:
        shot2 = OUT / f"{tag}-after-stand-in-desktop.png"
        took2 = screenshot(shot2)
        run_info["after_stand_in_screenshot"] = shot2.name if took2 else None
        record(f"{tag}: open after the stand-in", "FAIL", f"still no app page in {STEP_TIMEOUT:.0f} s" + (f"; screenshot {shot2.name}" if took2 else ""))
        return None
    run_info["first_page_seconds"] = round(time.time() - t_relaunch, 1)
    run_info["first_page_seconds_since_first_double_click"] = round(time.time() - t_open, 1)
    record(f"{tag}: open after the stand-in", "PASS", f"port {port}, {run_info['first_page_seconds']} s after the second double-click")
    return port


def explain_in_browser(tag: str, port: int, out: Path, run_info: dict) -> dict | None:
    from playwright.sync_api import sync_playwright  # tools for the run, not part of the app

    result: dict = {"port": port}
    step_ms = int(STEP_TIMEOUT * 1000)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True, timeout=step_ms)
        try:
            page = browser.new_context(viewport={"width": 1280, "height": 900}).new_page()
            page.set_default_timeout(step_ms)
            page.set_default_navigation_timeout(step_ms)
            served = {}
            page.on("response", lambda r: served.__setitem__("explain", r) if r.request.method == "POST" and r.url.endswith("/explain") else None)
            try:
                page.goto(f"http://127.0.0.1:{port}/")
                page.wait_for_selector("#name")
            except Exception as exc:
                page.screenshot(path=str(out / "1-first-page-missing.png"))
                record(f"{tag}: first page shown", "FAIL", f"{type(exc).__name__}")
                return None
            page.screenshot(path=str(out / "1-first-run.png"), full_page=True)
            record(f"{tag}: first page shown", "PASS")
            page.fill("#name", NAME)
            page.fill("#email", EMAIL)
            page.click("form[action='/identity'] [type=submit]")
            page.wait_for_selector("#query")
            page.screenshot(path=str(out / "2-search.png"), full_page=True)
            step(f"{tag}: typed name and email, saved; typing AAPL")
            page.fill("#query", "AAPL")
            t1 = time.time()
            page.click("form[action='/explain'] [type=submit]")
            try:
                page.wait_for_selector("a.figure", timeout=int(EXPLAIN_TIMEOUT * 1000))
            except Exception as exc:
                page.screenshot(path=str(out / "3-no-result.png"), full_page=True)
                record(f"{tag}: AAPL explained", "FAIL", f"no headline numbers within {EXPLAIN_TIMEOUT:.0f} s ({type(exc).__name__}); see {out.name}/3-no-result.png")
                return None
            page.wait_for_timeout(1000)
            result["explain_seconds"] = round(time.time() - t1, 1)
            step(f"{tag}: result shown {result['explain_seconds']}s after Explain")
            page.screenshot(path=str(out / "3-result.png"), full_page=True)
            (out / "result-dom.html").write_text(scrub(page.evaluate("document.documentElement.outerHTML")), encoding="utf-8")
            if "explain" in served:
                (out / "explanation-as-served.html").write_text(scrub(served["explain"].text()), encoding="utf-8")
            result["figures"] = page.eval_on_selector_all("a.figure", "els => els.map(e => [e.innerText.trim(), e.href])")
            result["sec_links"] = page.eval_on_selector_all("a[href^='https://www.sec.gov']", "els => els.map(e => [e.innerText.trim(), e.href])")
            tq = time.time()
            page.locator("button:has-text('Quit'), a:has-text('Quit'), input[value*='Quit']").first.click()
            result["_tq"] = tq
        finally:
            ok, info = call_with_timeout(browser.close, 30)
            if not ok:
                step(f"{tag}: browser.close: {info}")
    return result


def one_run(zip_path: Path, tag: str) -> dict:
    out = OUT / tag
    out.mkdir(exist_ok=True)
    run_info: dict = {"first_run_blocked": None, "result": "FAIL"}
    SUMMARY["runs"][tag] = run_info
    try:
        for d in app_dirs():
            shutil.rmtree(d, ignore_errors=True)
        step(f"{tag}: app data and cache folders empty")
        target, facts = unzip(zip_path, WORK / f"unzipped-{tag}")
        port = open_like_a_person(target, tag, facts, run_info)
        if not port:
            if run_info.get("damaged"):
                run_info["result"] = "FAIL"
            else:
                run_info["result"] = "BLOCKED" if run_info.get("first_run_blocked") else "FAIL"
            return run_info
        result = explain_in_browser(tag, port, out, run_info)
        if result is None:
            return run_info
        tq = result.pop("_tq")
        end = time.time() + STEP_TIMEOUT
        while app_procs() and time.time() < end:
            time.sleep(0.2)
        result["quit_seconds"] = None if app_procs() else round(time.time() - tq, 1)
        record(f"{tag}: Quit closes the app", "PASS" if result["quit_seconds"] is not None else "FAIL",
               f"app gone after {result['quit_seconds']} s")
        ident = app_dirs()[0] / "identity.json"
        if ident.is_file():
            j = json.loads(ident.read_text())
            result["user_agent_is_test_identity"] = f"{j.get('name', '')} {j.get('email', '')}" == UA
        (out / "numbers-and-links.json").write_text(scrub(json.dumps(result, indent=2)))
        step(f"{tag}: {len(result['figures'])} headline numbers, {len(result['sec_links'])} sec.gov anchors, User-Agent is the test identity: {result.get('user_agent_is_test_identity')}")
        run_info.update(figures=len(result["figures"]), sec_anchors=len(result["sec_links"]),
                        user_agent_is_test_identity=result.get("user_agent_is_test_identity"),
                        explain_seconds=result.get("explain_seconds"), quit_seconds=result["quit_seconds"])
        run_info["result"] = "PASS" if result["figures"] and result["quit_seconds"] is not None else "FAIL"
        return {**run_info, "_data": result}
    except Exception as exc:
        record(f"{tag}: unexpected error", "FAIL", f"{type(exc).__name__}: {exc}")
        return run_info
    finally:
        cleanup_processes(f"end of {tag}")


def check_links(links: list) -> dict:
    status: dict = {}
    for href in sorted({h.split('#')[0] for _, h in links}):
        req = urllib.request.Request(href, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=STEP_TIMEOUT) as resp:
                status[href] = [resp.status, len(resp.read())]
        except urllib.error.HTTPError as exc:
            status[href] = [exc.code, 0]
        except Exception as exc:
            status[href] = [type(exc).__name__, 0]
    return status


def finish(result: str, reason: str) -> int:
    with _LOCK:
        SUMMARY["result"], SUMMARY["reason"] = result, reason
        SUMMARY["first_run_blocked"] = {t: r.get("first_run_blocked") for t, r in SUMMARY["runs"].items()}
    write_summary()
    step(f"RESULT {result}: {reason}")
    return 0 if result == "PASS" else (2 if result == "BLOCKED" else 1)


def watchdog() -> None:
    time.sleep(BUDGET)
    record("overall time budget", "FAIL", f"run still going after {BUDGET:.0f} s; stopping it")
    cleanup_processes("watchdog")
    finish("FAIL", f"overall budget of {BUDGET:.0f} s exceeded (something hung); see steps.txt for the last step")
    os._exit(1)


def main() -> int:
    init(sys.argv)
    threading.Thread(target=watchdog, daemon=True).start()
    if not NAME or not EMAIL:
        record("test identity", "BLOCKED", "WC_TEST_NAME / WC_TEST_EMAIL are not set; no other name or email is used")
        return finish("BLOCKED", "test identity not set")
    try:
        machine()
        zip_path = download()
        if not zip_path:
            return finish("FAIL", "download or checksum failed")
        mark_downloaded(zip_path)
        runs = [one_run(zip_path, "run-1"), one_run(zip_path, "run-2")]
        datas = [r.pop("_data", None) for r in runs]
        if not all(datas):
            blocked = [t for t, r in SUMMARY["runs"].items() if r.get("result") == "BLOCKED"]
            return finish("BLOCKED" if blocked else "FAIL", "the app did not run to the end in " + ", ".join(
                t for t, r in SUMMARY["runs"].items() if r.get("result") != "PASS"))
        same = datas[0]["figures"] == datas[1]["figures"] and datas[0]["sec_links"] == datas[1]["sec_links"]
        record("run-1 vs run-2 numbers and links identical", "PASS" if same else "FAIL")
        status = check_links(datas[0]["sec_links"])
        (OUT / "link-check.json").write_text(json.dumps(status, indent=2))
        step(f"sec.gov link check with the test User-Agent: {status}")
        rejected = [u for u, v in status.items() if v[0] in (403, 429)]
        links_ok = bool(status) and all(v[0] == 200 for v in status.values())
        record("every sec.gov link opens", "PASS" if links_ok else ("BLOCKED" if rejected else "FAIL"),
               "sec.gov rejected the test identity; no other details are tried" if rejected else "")
        SUMMARY["link_check"] = status
        for d in app_dirs():
            shutil.rmtree(d, ignore_errors=True)
        ok = same and links_ok and all(r["result"] == "PASS" for r in SUMMARY["runs"].values())
        if ok:
            return finish("PASS", "everything after the stand-in passed" if any(r.get("first_run_blocked") for r in SUMMARY["runs"].values()) else "everything passed without a block")
        return finish("BLOCKED" if rejected else "FAIL", "a check failed; see steps")
    finally:
        cleanup_processes("end")
        shutil.rmtree(WORK, ignore_errors=True)
        step("scratch and app data deleted")
        write_summary()


if __name__ == "__main__":
    raise SystemExit(main())
