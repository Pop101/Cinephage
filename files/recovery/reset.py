"""Clear the appliance user's local data during early boot, before login."""
import json
from pathlib import Path
import os
import re
import shutil
import subprocess

MARKER = Path("/var/lib/cinephage-maintenance/reset-requested")
DIRECTORIES = (
    "/home/cinephage", "/etc/NetworkManager/system-connections", "/var/lib/NetworkManager",
    "/var/lib/bluetooth", "/var/lib/cinephage-keys", "/nix/var/nix/profiles/per-user/cinephage",
    "/nix/var/nix/gcroots/per-user/cinephage",
)


def erase(directories, host_keys, mounts):
    # Refuse redirected roots and bind mounts (including same-device mounts).
    for path in directories:
        if path.resolve() != path or any(m == path or path in m.parents for m in mounts):
            raise ValueError(f"Unmount or restore {path} before resetting.")
    for path in directories:
        if path.exists():
            for child in path.iterdir():
                if child.is_symlink() or not child.is_dir():
                    child.unlink()
                else:
                    shutil.rmtree(child)
    for key in host_keys:
        key.unlink()


def main():
    if not MARKER.is_file():
        return
    if json.loads(MARKER.read_text()) == Path("/proc/sys/kernel/random/boot_id").read_text().strip():
        return
    mounts = {Path(re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), line.split()[4]))
              for line in Path("/proc/self/mountinfo").read_text().splitlines()}
    erase([Path(p) for p in DIRECTORIES], Path("/etc/ssh").glob("ssh_host_*_key*"), mounts)
    subprocess.run(["usermod", "--password", "!", "cinephage"], check=True)
    os.sync()
    MARKER.unlink()
    os.sync()


if __name__ == "__main__":
    main()
