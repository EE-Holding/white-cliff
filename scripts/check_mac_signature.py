#!/usr/bin/env python3
"""Check the Mac app inside a shipped zip.

Unzips with ditto, then requires the bundle seal to verify. An ad-hoc
signature that is only rejected is fine. A seal that says the app was
modified is not.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

BROKEN = ("invalid", "modified", "damaged")


def broken_words(text: str) -> list[str]:
    lowered = text.lower()
    return [word for word in BROKEN if word in lowered]


def assess(app: Path) -> list[str]:
    verified = subprocess.run(
        ["codesign", "--verify", "--deep", "--strict", str(app)],
        capture_output=True,
        text=True,
    )
    problems = []
    if verified.returncode != 0:
        detail = (verified.stderr or verified.stdout).strip()
        problems.append("verify failed: " + detail[-400:])
    assessed = subprocess.run(
        ["spctl", "-a", "-vv", str(app)],
        capture_output=True,
        text=True,
    )
    text = (assessed.stdout + "\n" + assessed.stderr).strip()
    print(text)
    words = broken_words(text)
    if words:
        problems.append("spctl mentioned " + ", ".join(words))
    return problems


def app_from_zip(archive: Path, dest: Path) -> Path:
    dest.mkdir(parents=True)
    subprocess.run(["ditto", "-x", "-k", str(archive), str(dest)], check=True)
    apps = [path for path in dest.rglob("*.app") if path.is_dir()]
    if len(apps) != 1:
        raise SystemExit(f"expected one app in {archive.name}, found {len(apps)}")
    return apps[0]


def main(argv: list[str]) -> int:
    if sys.platform != "darwin":
        print("signature check skipped: not a Mac")
        return 0
    if len(argv) != 1:
        print("usage: check_mac_signature.py ZIP_OR_APP", file=sys.stderr)
        return 2
    source = Path(argv[0])
    if source.suffix == ".zip":
        with tempfile.TemporaryDirectory() as scratch:
            app = app_from_zip(source, Path(scratch) / "unzipped")
            problems = assess(app)
    else:
        problems = assess(source)
    if problems:
        for item in problems:
            print(item, file=sys.stderr)
        return 1
    print("signature seal holds")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
