"""Fail when a download holds German product text.

Usage: scan_german.py ZIP_OR_FOLDER [...]

Every text file is read. Each program inside is opened, its bundled code and data are
read, and White Cliff's own modules and data are scanned. The word lists in advice.py and
redact.py, and the character table confusables.txt, match other languages and are never
shown; they are the only allowed hits. Third-party code is counted, not judged.
"""

from __future__ import annotations

import marshal
import re
import sys
import tempfile
import types
import zipfile
from pathlib import Path

LETTERS = re.compile("[\u00e4\u00f6\u00fc\u00df\u00c4\u00d6\u00dc]")
PHRASES = (
    re.compile(r"Deutsch\b"),
    re.compile("Sprache"),
    re.compile("Dieses Werkzeug"),
    re.compile("Anlageberatung"),
    re.compile("Der Wert"),
    re.compile("Prozent"),
    re.compile("Gesch\u00e4ftsjahr"),
    re.compile("/language"),
    re.compile('lang="de"'),
)
ALLOWED = (
    "white_cliff.advice",
    "white_cliff.redact",
    "white_cliff/advice.py",
    "white_cliff/redact.py",
    "white_cliff/data/confusables.txt",
)
TEXT = {".md", ".txt", ".html", ".py", ".json", ".csv", ".yml", ".yaml", ".toml", ".cfg", ".plist"}


def _strings(code: types.CodeType):
    for const in code.co_consts:
        if isinstance(const, str):
            yield const
        elif isinstance(const, (tuple, frozenset)):
            for item in const:
                if isinstance(item, str):
                    yield item
        elif isinstance(const, types.CodeType):
            yield from _strings(const)
    yield from code.co_names
    yield code.co_name


def _hits(text: str) -> list[str]:
    found = []
    for phrase in PHRASES:
        if phrase.search(text):
            found.append(phrase.pattern)
    if LETTERS.search(text):
        found.append("umlaut")
    return found


def _allowed(where: str) -> bool:
    where = where.replace("\\", "/")
    return any(item in where for item in ALLOWED)


def _scan_text(where: str, text: str, report: list, third: list) -> None:
    found = _hits(text)
    if not found:
        return
    if _allowed(where):
        third.append((where, found))
    else:
        report.append((where, found))


def _scan_program(path: Path, label: str, report: list, third: list) -> tuple[int, int]:
    """(entries scanned, White Cliff modules and data files seen)."""
    try:
        from PyInstaller.archive.readers import CArchiveReader
    except ImportError:
        return 0, 0
    try:
        archive = CArchiveReader(str(path))
    except Exception:
        return 0, 0
    scanned = 0
    own = 0
    for name, entry in archive.toc.items():
        typecode = entry[-1] if isinstance(entry[-1], str) else ""
        if name.endswith(".pyz") or typecode == "z":
            pyz = archive.open_embedded_archive(name)
            for module in pyz.toc:
                try:
                    code = pyz.extract(module)
                except Exception:
                    continue
                if code is None:
                    continue
                if isinstance(code, bytes):
                    code = marshal.loads(code)
                scanned += 1
                where = f"{label}:{module}"
                if module.startswith("white_cliff"):
                    own += 1
                if not module.startswith("white_cliff"):
                    if any(_hits(item) for item in _strings(code)):
                        third.append((where, ["third-party"]))
                    continue
                for item in _strings(code):
                    _scan_text(where, item, report, third)
        elif name.replace("\\", "/").startswith("white_cliff") or "white_cliff" in name:
            try:
                data = archive.extract(name)
            except Exception:
                continue
            scanned += 1
            own += 1
            _scan_text(f"{label}:{name}", data.decode("utf-8", errors="ignore"), report, third)
    return scanned, own


_PRINTABLE = re.compile(rb"[\t\n\r\x20-\x7e]{4,}")


def _program_text(data: bytes) -> str:
    """Readable text in a program that is not the packaged archive."""
    return "\n".join(piece.decode("ascii") for piece in _PRINTABLE.findall(data))


def scan(root: Path) -> tuple[list, list, int]:
    report: list = []
    third: list = []
    files = 0
    own_by_rel: dict[str, int] = {}
    launchers: list[tuple[str, Path]] = []
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        rel = path.relative_to(root).as_posix()
        suffix = path.suffix.lower()
        if suffix in TEXT:
            files += 1
            _scan_text(rel, path.read_text(encoding="utf-8", errors="ignore"), report, third)
            continue
        head = path.read_bytes()[:4]
        executable = head[:2] == b"MZ" or head[:4] in {b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\x7fELF"}
        if executable or path.name == "White Cliff":
            scanned, own = _scan_program(path, rel, report, third)
            files += 1 + scanned
            own_by_rel[rel] = own
            if path.name in {"White Cliff", "White Cliff.exe"} and own == 0:
                launchers.append((rel, path))
                _scan_text(rel, _program_text(path.read_bytes()), report, third)
    for rel, path in launchers:
        sibling = path.with_name("white-cliff-bin")
        sibling_rel = sibling.relative_to(root).as_posix()
        if own_by_rel.get(sibling_rel, 0) > 0:
            continue
        report.append((rel, ["the program could not be opened, so its code was not scanned"]))
    return report, third, files


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    failed = False
    for argument in sys.argv[1:]:
        source = Path(argument)
        with tempfile.TemporaryDirectory() as scratch:
            root = source
            if source.is_file() and source.suffix == ".zip":
                root = Path(scratch)
                with zipfile.ZipFile(source) as archive:
                    archive.extractall(root)
            report, third, files = scan(root)
        print(f"{argument}: scanned {files} files and modules")
        for where, found in sorted({(w, tuple(f)) for w, f in third}):
            print(f"  allowed or third-party: {where}: {', '.join(found)}")
        for where, found in sorted({(w, tuple(f)) for w, f in report}):
            print(f"  GERMAN: {where}: {', '.join(found)}")
        if report:
            failed = True
    print("german scan failed" if failed else "no German product text")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
