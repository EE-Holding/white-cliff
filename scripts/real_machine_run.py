"""Run a downloaded White Cliff release on a real Mac or Windows runner, the way a person would.

    python scripts/real_machine_run.py TAG ASSET OUTDIR

Downloads ASSET and SHA256SUMS.txt from the public release TAG, checks the sum, marks the zip
as downloaded from the internet (com.apple.quarantine on a Mac, Mark-of-the-Web on Windows),
unzips it, opens the app the way a double-click does, and records whether Gatekeeper or
SmartScreen stops it. Then it types the name and email, explains AAPL twice, each time from a
fresh unzip with empty app data, and writes the pages, screenshots, links and a diff to OUTDIR.

No name or email is written here. They come only from WC_TEST_NAME and WC_TEST_EMAIL.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import urllib.request
import uuid
import zipfile
from pathlib import Path

import psutil
from playwright.sync_api import sync_playwright

REPO = "EE-Holding/white-cliff"
TAG, ASSET, OUT = sys.argv[1], sys.argv[2], Path(sys.argv[3]).resolve()
MAC = sys.platform == "darwin"
WIN = sys.platform == "win32"
NAME = os.environ.get("WC_TEST_NAME", "")
EMAIL = os.environ.get("WC_TEST_EMAIL", "")
UA = f"{NAME} {EMAIL}"
WORK = Path.home() / "Downloads" / "wc-real-machine"
OUT.mkdir(parents=True, exist_ok=True)
LOG = open(OUT / "steps.txt", "a", encoding="utf-8")
T0 = time.time()


def step(text: str) -> None:
    line = time.strftime("%Y-%m-%dT%H:%M:%SZ ", time.gmtime()) + f"(+{time.time() - T0:6.1f}s) {text}"
    LOG.write(line + "\n")
    LOG.flush()
    print(line, flush=True)


def sh(cmd: list[str]) -> str:
    r = subprocess.run(cmd, capture_output=True, text=True)
    return (r.stdout + r.stderr).strip()


def screenshot(path: Path) -> None:
    try:
        if MAC:
            subprocess.run(["screencapture", "-x", str(path)], timeout=20)
        else:
            from PIL import ImageGrab
            ImageGrab.grab(all_screens=True).save(path)
    except Exception as exc:  # a headless session may not allow it
        step(f"desktop screenshot not taken: {exc}")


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
    (OUT / "machine.json").write_text(json.dumps(info, indent=2))
    step("machine: " + json.dumps(info))


def download() -> Path:
    WORK.mkdir(parents=True, exist_ok=True)
    base = f"https://github.com/{REPO}/releases/download/{TAG}/"
    for name in (ASSET, "SHA256SUMS.txt"):
        urllib.request.urlretrieve(base + name, WORK / name)
        step(f"downloaded {base + name}")
    want = {l.split()[1].lstrip("*"): l.split()[0] for l in (WORK / "SHA256SUMS.txt").read_text().splitlines() if l.strip()}
    got = hashlib.sha256((WORK / ASSET).read_bytes()).hexdigest()
    step(f"sha256 {ASSET} {got} expected {want.get(ASSET)} -> {'OK' if got == want.get(ASSET) else 'MISMATCH'}")
    if got != want.get(ASSET):
        raise SystemExit("checksum mismatch")
    return WORK / ASSET


def mark_downloaded(path: Path) -> None:
    if MAC:
        value = f"0083;{int(time.time()):x};Safari;{str(uuid.uuid4()).upper()}"
        subprocess.run(["xattr", "-w", "com.apple.quarantine", value, str(path)], check=True)
        step(f"quarantine set on the zip like Safari: {sh(['xattr', '-p', 'com.apple.quarantine', str(path)])}")
    if WIN:
        with open(str(path) + ":Zone.Identifier", "w", encoding="ascii") as ads:
            ads.write(f"[ZoneTransfer]\r\nZoneId=3\r\nHostUrl=https://github.com/{REPO}/releases/download/{TAG}/{ASSET}\r\n")
        step("Mark-of-the-Web (ZoneId=3) set on the zip like Edge")


def unzip(zip_path: Path, dest: Path) -> Path:
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    if MAC:
        # Archive Utility (a double-click on the zip) copies the zip's quarantine to every file.
        subprocess.run(["ditto", "-x", "-k", str(zip_path), str(dest)], check=True)
        q = sh(["xattr", "-p", "com.apple.quarantine", str(zip_path)])
        subprocess.run(["xattr", "-r", "-w", "com.apple.quarantine", q, str(dest)], check=True)
        app = next(dest.rglob("White Cliff.app"))
        step(f"unzipped; app quarantine: {sh(['xattr', '-p', 'com.apple.quarantine', str(app)])}")
        step("codesign: " + sh(["codesign", "-dv", "--verbose=2", str(app)]).replace("\n", " | "))
        step("spctl assess: " + sh(["spctl", "--assess", "--type", "execute", "-vv", str(app)]).replace("\n", " | "))
        return app
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(dest)
    zone = (Path(str(zip_path) + ":Zone.Identifier")).read_text(encoding="ascii")
    for f in dest.rglob("*"):
        if f.is_file():  # Explorer's Extract All copies the zip's Mark-of-the-Web to every file.
            with open(str(f) + ":Zone.Identifier", "w", encoding="ascii") as ads:
                ads.write(zone)
    exe = next(dest.rglob("White Cliff.exe"))
    step(f"unzipped; exe Mark-of-the-Web: {Path(str(exe) + ':Zone.Identifier').read_text(encoding='ascii')!r}")
    step("Authenticode: " + sh(["powershell", "-NoProfile", "-Command", f"(Get-AuthenticodeSignature '{exe}').Status"]))
    return exe


def app_dirs() -> list[Path]:
    if MAC:
        return [Path.home() / "Library/Application Support/White Cliff", Path.home() / "Library/Caches/White Cliff"]
    return [Path(os.environ["APPDATA"]) / "White Cliff", Path(os.environ["LOCALAPPDATA"]) / "White Cliff"]


def wc_procs() -> list[psutil.Process]:
    out = []
    for p in psutil.process_iter(["name"]):
        if (p.info["name"] or "").startswith("White Cliff"):
            out.append(p)
    return out


def wait_port(limit: float) -> int | None:
    end = time.time() + limit
    while time.time() < end:
        for p in wc_procs():
            try:
                for c in p.net_connections(kind="tcp"):
                    if c.status == psutil.CONN_LISTEN and c.laddr.ip == "127.0.0.1":
                        return c.laddr.port
            except (psutil.AccessDenied, psutil.NoSuchProcess):
                continue
        time.sleep(0.5)
    return None


def double_click(target: Path) -> None:
    if MAC:
        subprocess.run(["open", str(target)])  # what Finder does on a double-click
    else:
        os.startfile(str(target))  # ShellExecute, what Explorer does on a double-click


def open_like_a_person(target: Path, tag: str) -> int | None:
    double_click(target)
    step(f"{tag}: double-clicked (open / ShellExecute) with the download mark still on")
    port = wait_port(90)
    screenshot(OUT / f"{tag}-desktop-after-double-click.png")
    if port:
        step(f"{tag}: the app started with the mark on (port {port}); no Gatekeeper/SmartScreen stop on this runner")
        return port
    step(f"{tag}: BLOCKER no app page within 90 s with the download mark on (Gatekeeper/SmartScreen or a crash). See {tag}-desktop-after-double-click.png")
    if MAC:
        step(sh(["log", "show", "--last", "3m", "--predicate", "subsystem == 'com.apple.syspolicy' OR process == 'syspolicyd'", "--style", "compact"])[-4000:])
        # The headless stand-in for Privacy & Security > Open Anyway. A person cannot do this.
        subprocess.run(["xattr", "-dr", "com.apple.quarantine", str(target)])
        step(f"{tag}: removed quarantine as the stand-in for Open Anyway; double-clicking again")
    else:
        subprocess.run(["powershell", "-NoProfile", "-Command", f"Unblock-File -LiteralPath '{target}'"])
        step(f"{tag}: Unblock-File as the stand-in for More info > Run anyway; double-clicking again")
    for p in wc_procs():
        p.kill()
    double_click(target)
    port = wait_port(120)
    step(f"{tag}: after the stand-in, port {port}")
    return port


def one_run(zip_path: Path, tag: str) -> dict:
    out = OUT / tag
    out.mkdir()
    for d in app_dirs():
        shutil.rmtree(d, ignore_errors=True)
    step(f"{tag}: app data and cache folders empty")
    target = unzip(zip_path, WORK / f"unzipped-{tag}")
    t_open = time.time()
    port = open_like_a_person(target, tag)
    if not port:
        step(f"{tag}: BLOCKED, the app never showed a page")
        return {"blocked": True}
    step(f"{tag}: page served {time.time() - t_open:.1f}s after the double-click")
    url = f"http://127.0.0.1:{port}/"
    result: dict = {"port": port}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_context(viewport={"width": 1280, "height": 900}).new_page()
        served = {}
        page.on("response", lambda r: served.__setitem__("explain", r) if r.request.method == "POST" and r.url.endswith("/explain") else None)
        page.goto(url)
        page.screenshot(path=str(out / "1-first-run.png"), full_page=True)
        page.fill("#name", NAME)
        page.fill("#email", EMAIL)
        page.click("form[action='/identity'] [type=submit]")
        page.wait_for_selector("#query", timeout=60000)
        page.screenshot(path=str(out / "2-search.png"), full_page=True)
        step(f"{tag}: typed name and email, saved; typing AAPL")
        page.fill("#query", "AAPL")
        t1 = time.time()
        page.click("form[action='/explain'] [type=submit]")
        page.wait_for_selector("a.figure", timeout=240000)
        page.wait_for_timeout(1000)
        step(f"{tag}: result shown {time.time() - t1:.1f}s after Explain")
        page.screenshot(path=str(out / "3-result.png"), full_page=True)
        (out / "result-dom.html").write_text(page.evaluate("document.documentElement.outerHTML"), encoding="utf-8")
        if "explain" in served:
            (out / "explanation-as-served.html").write_bytes(served["explain"].body())
        result["figures"] = page.eval_on_selector_all("a.figure", "els => els.map(e => [e.innerText.trim(), e.href])")
        result["sec_links"] = page.eval_on_selector_all("a[href^='https://www.sec.gov']", "els => els.map(e => [e.innerText.trim(), e.href])")
        quit_button = page.locator("button:has-text('Quit'), a:has-text('Quit'), input[value*='Quit']")
        tq = time.time()
        quit_button.first.click()
        browser.close()
    end = time.time() + 60
    while wc_procs() and time.time() < end:
        time.sleep(0.2)
    result["quit_seconds"] = None if wc_procs() else round(time.time() - tq, 1)
    step(f"{tag}: Quit clicked; app gone after {result['quit_seconds']} s")
    ident = app_dirs()[0] / "identity.json"
    if ident.is_file():
        j = json.loads(ident.read_text())
        result["user_agent_is_test_identity"] = f"{j.get('name', '')} {j.get('email', '')}" == UA
    (out / "numbers-and-links.json").write_text(json.dumps(result, indent=2))
    step(f"{tag}: {len(result['figures'])} headline numbers, {len(result['sec_links'])} sec.gov anchors, User-Agent is the test identity: {result.get('user_agent_is_test_identity')}")
    return result


def main() -> int:
    if not NAME or not EMAIL:
        step("BLOCKED: WC_TEST_NAME / WC_TEST_EMAIL are not set; no other name or email is used")
        return 2
    machine()
    zip_path = download()
    mark_downloaded(zip_path)
    runs = [one_run(zip_path, "run-1"), one_run(zip_path, "run-2")]
    if any(r.get("blocked") for r in runs):
        return 1
    same = runs[0]["figures"] == runs[1]["figures"] and runs[0]["sec_links"] == runs[1]["sec_links"]
    step(f"run-1 vs run-2 numbers and links identical: {same}")
    status = {}
    for href in sorted({h.split('#')[0] for _, h in runs[0]["sec_links"]}):
        req = urllib.request.Request(href, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                status[href] = [resp.status, len(resp.read())]
        except Exception as exc:
            status[href] = [str(exc), 0]
    (OUT / "link-check.json").write_text(json.dumps(status, indent=2))
    step(f"sec.gov link check with the test User-Agent: {status}")
    for d in app_dirs():
        shutil.rmtree(d, ignore_errors=True)
    shutil.rmtree(WORK, ignore_errors=True)
    step("scratch and app data deleted")
    ok = same and all(v[0] == 200 for v in status.values()) and all(r["quit_seconds"] is not None for r in runs)
    step("RESULT " + ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
