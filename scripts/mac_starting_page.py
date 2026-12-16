#!/usr/bin/env python3
"""Open a one-line page, then start the Mac program.

The frozen program can sit before it has a page. This puts a short launcher
in front of it so the browser shows a line at once.
"""

from __future__ import annotations

import html
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

STARTING_LINE = "White Cliff is starting, this can take up to a minute the first time"

_LAUNCHER = """#!/bin/sh
if [ -n "${WC_PHASE_LOG-}" ]; then
  printf 'phase launcher\\n' >> "$WC_PHASE_LOG"
fi
here=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
page="$here/../Resources/starting.html"
if [ -n "${BROWSER-}" ]; then
  "$BROWSER" "$page"
else
  open "$page"
fi
exec "$here/white-cliff-bin"
"""

_STUB = r"""
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

int main(int argc, char **argv) {
    const char *phase = getenv("WC_PHASE_LOG");
    if (phase != NULL && phase[0] != '\0') {
        FILE *fh = fopen(phase, "a");
        if (fh != NULL) {
            fputs("phase stub\n", fh);
            fclose(fh);
        }
    }
    char exe[4096];
    uint32_t size = (uint32_t)sizeof(exe);
    char page[4096];
    char bin[4096];
    const char *browser;
    pid_t pid;
    if (_NSGetExecutablePath(exe, &size) != 0) {
        return 127;
    }
    {
        char *slash = strrchr(exe, '/');
        if (slash != NULL) {
            *slash = '\0';
        }
    }
    snprintf(page, sizeof(page), "%s/../Resources/starting.html", exe);
    snprintf(bin, sizeof(bin), "%s/white-cliff-bin", exe);
    browser = getenv("BROWSER");
    pid = fork();
    if (pid == 0) {
        if (browser != NULL && browser[0] != '\0') {
            execl(browser, browser, page, (char *)0);
        } else {
            execl("/usr/bin/open", "open", page, (char *)0);
        }
        _exit(0);
    }
    argv[0] = bin;
    execv(bin, argv);
    return 127;
}
"""


def page_html() -> str:
    line = html.escape(STARTING_LINE)
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        f"<title>{line}</title>\n"
        "</head>\n"
        "<body>\n"
        f"<p>{line}</p>\n"
        "</body>\n"
        "</html>\n"
    )


def _compile_stub(path: Path) -> bool:
    source_fd, source_name = tempfile.mkstemp(suffix=".c")
    os.close(source_fd)
    out_fd, out_name = tempfile.mkstemp(suffix=".bin")
    os.close(out_fd)
    source = Path(source_name)
    out = Path(out_name)
    try:
        source.write_text(_STUB, encoding="utf-8")
        result = subprocess.run(
            ["cc", "-arch", "arm64", "-arch", "x86_64", "-O2", "-o", str(out), str(source)],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0 or not out.is_file():
            return False
        data = out.read_bytes()
        if len(data) < 4 or data.startswith(b"#!"):
            return False
        path.write_bytes(data)
        path.chmod(0o755)
        return True
    except OSError:
        return False
    finally:
        source.unlink(missing_ok=True)
        out.unlink(missing_ok=True)


def sign_bundle(app: Path) -> None:
    """Ad-hoc sign the whole bundle. Call this after every file inside it is in place."""
    if sys.platform != "darwin":
        return
    tool = shutil.which("codesign")
    if tool is None:
        raise SystemExit("the signing tool is missing")
    subprocess.run([tool, "--force", "--deep", "--sign", "-", str(app)], check=True)


def install(app: Path) -> None:
    macos = app / "Contents" / "MacOS"
    resources = app / "Contents" / "Resources"
    launcher = macos / "White Cliff"
    binary = macos / "white-cliff-bin"
    if not binary.exists():
        if not launcher.is_file():
            raise SystemExit(f"missing {launcher}")
        launcher.rename(binary)
    resources.mkdir(parents=True, exist_ok=True)
    (resources / "starting.html").write_text(page_html(), encoding="utf-8")
    launcher.write_text(_LAUNCHER, encoding="utf-8")
    launcher.chmod(launcher.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    if sys.platform == "darwin":
        if not _compile_stub(launcher):
            raise SystemExit("the starting page program did not build")
    else:
        _compile_stub(launcher)
    sign_bundle(app)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) == 2 and args[0] == "--sign":
        sign_bundle(Path(args[1]))
        return 0
    if len(args) != 1:
        print("usage: mac_starting_page.py APP", file=sys.stderr)
        return 2
    install(Path(args[0]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
