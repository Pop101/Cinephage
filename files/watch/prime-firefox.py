"""Finish kiosk extension installation before the first visible Firefox window."""
from pathlib import Path
import fcntl
import json
import os
import subprocess
import sys
import time


def registered(profile: Path, required: set[str]) -> bool:
    try:
        records = json.loads((profile / "extensions.json").read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return False
    return required <= {entry["id"] for entry in records["addons"] if entry.get("active")}


def prime(executable: str, profile: Path) -> None:
    # LocalCDN opens a foreground welcome tab on permanent installation. Let Firefox
    # install the signed extensions in the same profile before launching Watch.
    required = set(json.loads(Path(__file__).with_name("extensions.json").read_text()))
    with (profile / ".cinephage-extensions.lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if os.fstat(lock.fileno()).st_size:
            return
        if not registered(profile, required):
            command = [executable, "--headless", "--no-remote", "--profile", str(profile), "about:blank"]
            env = os.environ.copy()
            env.pop("MOZ_MARIONETTE", None)
            process = subprocess.Popen(command, env=env)
            try:
                deadline = time.monotonic() + 60
                while not registered(profile, required):
                    if process.poll() is not None or time.monotonic() >= deadline:
                        print("Opening the kiosk before all extensions finished installing.", file=sys.stderr)
                        break
                    time.sleep(0.2)
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
        # A later disabled or unavailable add-on must never block playback.
        lock.write("first launch prepared\n")


if __name__ == "__main__":
    prime(sys.argv[1], Path(sys.argv[2]))
