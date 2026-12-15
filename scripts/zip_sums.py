"""Write SHA256SUMS.txt into a download folder, or check it inside the finished zip.

    python scripts/zip_sums.py write FOLDER
    python scripts/zip_sums.py zip FOLDER ZIP
    python scripts/zip_sums.py check ZIP

The list is more/SHA256SUMS.txt. It names every regular file in the folder
except itself, by its path inside the folder, with forward slashes. Links
inside a Mac app are not files and are not listed.
"""

from __future__ import annotations

import hashlib
import stat
import sys
import zipfile
from pathlib import Path

NAME = "SHA256SUMS.txt"


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_sums(folder: Path) -> Path:
    folder = Path(folder)
    more = folder / "more"
    more.mkdir(exist_ok=True)
    listed = f"more/{NAME}"
    entries = []
    for path in folder.rglob("*"):
        if path.is_symlink() or not path.is_file():
            continue
        relative = path.relative_to(folder).as_posix()
        if relative == listed:
            continue
        entries.append((relative, _digest(path.read_bytes())))
    entries.sort()
    target = more / NAME
    with open(target, "w", encoding="ascii", newline="\n") as out:
        for relative, digest in entries:
            out.write(f"{digest}  {relative}\n")
    return target


def write_zip(stage: Path, dest: Path) -> None:
    """Zip the folder contents, with no extra folder around them."""
    stage = Path(stage)
    dest = Path(dest)
    if dest.exists():
        dest.unlink()
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(stage.rglob("*")):
            relative = path.relative_to(stage).as_posix()
            if path.is_symlink():
                info = zipfile.ZipInfo(relative)
                info.external_attr = (stat.S_IFLNK | 0o755) << 16
                archive.writestr(info, str(path.readlink()))
            elif path.is_dir():
                archive.writestr(relative + "/", b"")
            elif path.is_file():
                archive.write(path, relative)


def _is_link(info: zipfile.ZipInfo) -> bool:
    return stat.S_ISLNK(info.external_attr >> 16)


def check_zip(archive: Path) -> list[str]:
    problems: list[str] = []
    with zipfile.ZipFile(archive) as bundle:
        files: dict[str, zipfile.ZipInfo] = {}
        for info in bundle.infolist():
            name = info.filename.replace("\\", "/")
            if name.endswith("/") or _is_link(info):
                continue
            files[name] = info
        lists = [name for name in files if name.rsplit("/", 1)[-1] == NAME]
        if len(lists) != 1:
            return [f"expected one {NAME} in {Path(archive).name}, found {len(lists)}"]
        listed_at = lists[0]
        marker = f"more/{NAME}"
        if not listed_at.endswith(marker):
            return [f"{NAME} must be in the more folder, found {listed_at}"]
        prefix = listed_at[: -len(marker)]
        text = bundle.read(files[listed_at]).decode("ascii")
        listed: dict[str, str] = {}
        for line in text.splitlines():
            digest, _, relative = line.partition("  ")
            if len(digest) != 64 or not relative:
                problems.append(f"unreadable line in {NAME}: {line!r}")
                continue
            listed[relative] = digest
        for name, info in sorted(files.items()):
            if name == listed_at:
                continue
            if not name.startswith(prefix):
                problems.append(f"{name} is outside the folder of {NAME}")
                continue
            relative = name[len(prefix) :]
            expected = listed.pop(relative, None)
            if expected is None:
                problems.append(f"{relative} is not listed in {NAME}")
            elif _digest(bundle.read(info)) != expected:
                problems.append(f"{relative} does not match {NAME}")
        for relative in sorted(listed):
            problems.append(f"{relative} is listed in {NAME} but missing")
    return problems


def main(argv: list[str]) -> int:
    if len(argv) == 3 and argv[0] == "zip":
        write_zip(Path(argv[1]), Path(argv[2]))
        print(argv[2])
        return 0
    if len(argv) != 2 or argv[0] not in {"write", "check"}:
        print(__doc__, file=sys.stderr)
        return 2
    if argv[0] == "write":
        target = write_sums(Path(argv[1]))
        count = len(target.read_text(encoding="ascii").splitlines())
        print(f"{target}: {count} files")
        return 0
    problems = check_zip(Path(argv[1]))
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        return 1
    print(f"{argv[1]}: {NAME} matches every file")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
