"""Start the White Cliff download app."""

import os
import sys
import time


def mark(label: str) -> None:
    """Record seconds since the first mark. The smoke reads the timing file."""
    now = time.perf_counter()
    started = os.environ.get("WHITE_CLIFF_T0")
    if not started:
        started = f"{now:.6f}"
        os.environ["WHITE_CLIFF_T0"] = started
    try:
        elapsed = now - float(started)
    except ValueError:
        elapsed = 0.0
    line = f"timing {label} {elapsed:.3f}\n"
    path = os.environ.get("URL_FILE", "")
    if path:
        try:
            with open(path + ".timing", "a", encoding="utf-8") as handle:
                handle.write(line)
                handle.flush()
        except OSError:
            pass
    stream = sys.stderr
    if stream is None:
        return
    try:
        stream.write(line)
        stream.flush()
    except OSError:
        return


mark("python")
from white_cliff.desktop_main import main

mark("imported")

if __name__ == "__main__":
    mark("calling-main")
    raise SystemExit(main())
