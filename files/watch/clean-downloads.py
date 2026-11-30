#!/usr/bin/env python3
"""Delete regular downloaded files that have not been accessed for over 30 days.

Uses filesystem access time (st_atime_ns). Does not traverse directory symlinks,
follow file symlinks, or delete directories. The filesystem's relatime can delay atime
updates by roughly 24h; atime is the requested retention basis.
"""
from pathlib import Path
import os
import stat
import time

ROOT = Path.home() / "Downloads"
THRESHOLD = 30 * 24 * 60 * 60 * 1_000_000_000

def prune(root: Path, now_ns: int | None = None) -> tuple[int, int]:
    now_ns = time.time_ns() if now_ns is None else now_ns
    cutoff = now_ns - THRESHOLD
    if not root.is_dir() or root.is_symlink():
        raise SystemExit(f"Refusing missing or symlinked Downloads directory: {root}")
    deleted, skipped = 0, 0
    # Keep operations relative to opened directories if a download moves during cleanup.
    for directory, _, filenames, directory_fd in os.fwalk(root, follow_symlinks=False):
        for name in filenames:
            try:
                info = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
                if stat.S_ISREG(info.st_mode) and info.st_atime_ns < cutoff:
                    os.unlink(name, dir_fd=directory_fd)
                    print(f"Deleted: {Path(directory) / name}", flush=True)
                    deleted += 1
                else:
                    skipped += 1
            except FileNotFoundError:
                pass
    print(f"Pruned {deleted} old downloads; retained {skipped} items.", flush=True)
    return deleted, skipped

if __name__ == "__main__":
    prune(ROOT)
