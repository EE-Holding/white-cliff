#!/usr/bin/env python3
"""Lay out one download folder.

The top holds the program and how-to-open.html. The more folder holds
SHA256SUMS.txt, the guide text, and the pictures for this computer.
"""

from __future__ import annotations

import argparse
import importlib.util
import shutil
import sys
from pathlib import Path

MAC_PICTURES = (
    "how-to-app.png",
    "how-to-mac-icon.png",
    "how-to-mac-settings.png",
    "how-to-mac-warning.png",
)
WINDOWS_PICTURES = (
    "how-to-app.png",
    "how-to-windows-more-info.png",
    "how-to-windows-run.png",
)


def pictures_for(system: str) -> tuple[str, ...]:
    if system == "mac":
        return MAC_PICTURES
    if system == "windows":
        return WINDOWS_PICTURES
    raise ValueError(f"unknown computer: {system}")


def _script(name: str):
    path = Path(__file__).resolve().with_name(name)
    spec = importlib.util.spec_from_file_location(name.removesuffix(".py"), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def pack(stage: Path, program: Path, system: str, guide: Path, docs: Path) -> None:
    if stage.exists():
        raise ValueError("the stage folder already exists")
    names = pictures_for(system)
    text = guide.read_text(encoding="utf-8")
    page = _script("render_guides.py").open_guide_html(text, set(names))
    stage.mkdir(parents=True)
    more = stage / "more"
    more.mkdir()
    destination = stage / program.name
    if program.is_dir():
        shutil.copytree(program, destination, symlinks=True)
    else:
        shutil.copy2(program, destination)
    (stage / "how-to-open.html").write_text(page, encoding="utf-8", newline="\n")
    for name in names:
        source = docs / name
        if not source.is_file():
            raise ValueError(f"missing picture: {name}")
        shutil.copy2(source, more / name)
    _script("zip_sums.py").write_sums(stage)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lay out one download folder.")
    parser.add_argument("--stage", type=Path, required=True)
    parser.add_argument("--program", type=Path, required=True)
    parser.add_argument("--system", choices=("mac", "windows"), required=True)
    parser.add_argument("--guide", type=Path, required=True)
    parser.add_argument("--docs", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        pack(args.stage, args.program, args.system, args.guide, args.docs)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
