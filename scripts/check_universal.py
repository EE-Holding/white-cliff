#!/usr/bin/env python3
"""Fail unless a Mac program contains both an Apple-chip and an Intel slice."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def arches_ok(lipo_text: str, file_text: str) -> bool:
    arches = set(lipo_text.split())
    return "x86_64" in arches and "arm64" in arches and "x86_64" in file_text and "arm64" in file_text


def _describe(path: Path) -> tuple[str, str]:
    lipo = subprocess.run(
        ["lipo", "-archs", str(path)],
        capture_output=True,
        text=True,
        check=False,
    )
    info = subprocess.run(
        ["file", "-b", str(path)],
        capture_output=True,
        text=True,
        check=False,
    )
    return lipo.stdout.strip(), info.stdout.strip()


def problems(root: Path) -> list[str]:
    if root.is_file():
        candidates = [root]
    else:
        candidates = [
            path
            for path in root.rglob("*")
            if path.is_file() and not path.is_symlink()
        ]
    bad: list[str] = []
    checked = 0
    for path in candidates:
        lipo_text, file_text = _describe(path)
        if "Mach-O" not in file_text:
            continue
        checked += 1
        if not arches_ok(lipo_text, file_text):
            bad.append(f"{path}: {lipo_text or file_text}")
    if checked == 0:
        bad.append(f"no program in {root}")
    return bad


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1:
        print("usage: check_universal.py PROGRAM", file=sys.stderr)
        return 2
    found = problems(Path(args[0]))
    for line in found:
        print(line, file=sys.stderr)
    if found:
        return 1
    print(f"{args[0]}: Apple chip and Intel")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
