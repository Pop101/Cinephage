"""Root-owned update jobs for the flashed Cinephage appliance."""
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys

STATE = Path("/var/lib/cinephage-maintenance")
PROFILE = Path("/nix/var/nix/profiles/system")
BOOTED = Path("/run/booted-system")
REMOTE = "https://github.com/Pop101/Cinephage.git"
RESET = STATE / "reset-requested"
BOOT_ID = Path("/proc/sys/kernel/random/boot_id")
REVISION = re.compile(r"[0-9a-f]{40}")


def save(name, value):
    temporary = STATE / (name + ".tmp")
    with temporary.open("w") as stream:
        json.dump(value, stream)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(STATE / name)
    directory = os.open(STATE, os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def read(name, default=None):
    try:
        return json.loads((STATE / name).read_text())
    except FileNotFoundError:
        return default


def generations():
    return {int(p.name.split("-")[1]): p for p in PROFILE.parent.glob("system-*-link")
            if re.fullmatch(r"system-[0-9]+-link", p.name) and p.is_dir()}


def selected():
    return int(re.fullmatch(r"system-([0-9]+)-link", PROFILE.readlink().name)[1])


def menu_generations(entries):
    limit = BOOTED / "etc/cinephage/boot-history-limit"
    count = int(limit.read_text()) if limit.is_file() else 5
    return sorted(entries)[-count:]


def rollback_target():
    entries = generations()
    current = selected()
    if PROFILE.resolve() != BOOTED.resolve():
        return max((n for n, p in entries.items() if p.resolve() == BOOTED.resolve()), default=None)
    for number in reversed(menu_generations(entries)):
        if number < current and entries[number].resolve() != BOOTED.resolve():
            return number
    return None


def revision(system):
    path = system / "etc/cinephage/revision"
    return path.read_text().strip() if path.is_file() else "local"


def run(*args):
    subprocess.run(args, check=True)


def switch_generation(number):
    entries = generations()
    if number in menu_generations(entries):
        run("nix-env", "--profile", str(PROFILE), "--switch-generation", str(number))
    else:
        # A staged update can push the booted closure past systemd-boot's menu limit.
        run("nix-env", "--profile", str(PROFILE), "--set", str(entries[number].resolve(strict=True)))
    run(str(PROFILE / "bin/switch-to-configuration"), "boot")


def repair():
    previous = read("transaction")
    if previous is not None:
        switch_generation(previous)
        (STATE / "transaction").unlink()


def stage(action):
    # Also recovers an interrupted bootloader write on the next maintenance job.
    save("transaction", selected())
    try:
        action()
    except Exception:
        if selected() != read("transaction"):
            repair()
        else:
            (STATE / "transaction").unlink()
        raise
    (STATE / "transaction").unlink()


def perform(action):
    repair()
    if action == "repair":
        return "Boot selection restored."
    if action == "cancel-reset":
        RESET.unlink(missing_ok=True)
        return "Reset cancelled."
    if RESET.exists():
        raise ValueError("A reset is scheduled. Restart or cancel the reset first.")
    if action == "rollback":
        target = rollback_target()
        if target is None:
            raise ValueError("No earlier generation is available on this drive.")
        stage(lambda: switch_generation(target))
        return f"Generation {selected()} selected for the next boot."
    if PROFILE.resolve() != BOOTED.resolve():
        raise ValueError("Restart into the selected generation or restore the running one first.")
    if action == "reset":
        if any((p / "etc/ssh/authorized_keys.d/cinephage").is_file() for p in generations().values()):
            raise ValueError("This drive has a generation with built-in SSH access. Reflash a clean public image to reset it.")
        save("reset-requested", BOOT_ID.read_text().strip())
        return "Reset scheduled. Restart to erase this box’s local user data."
    if action == "check":
        (STATE / "offer").unlink(missing_ok=True)
        output = subprocess.check_output(
            ["git", "ls-remote", "--exit-code", REMOTE, "refs/heads/main"], text=True, timeout=40)
        commit, ref = output.strip().split()
        if not REVISION.fullmatch(commit) or ref != "refs/heads/main":
            raise ValueError("GitHub returned an invalid main revision.")
        if revision(BOOTED) == commit:
            return f"Up to date at {commit[:10]}."
        save("offer", commit)
        return f"Public version {commit[:10]} is available."
    if action == "install":
        commit = read("offer")
        if not isinstance(commit, str) or not REVISION.fullmatch(commit):
            raise ValueError("Check for updates first.")
        if commit == revision(BOOTED):
            return "Already running this version."
        stage(lambda: run("nixos-rebuild", "boot", "--no-reexec", "--no-update-lock-file",
                          "--flake", f"github:Pop101/Cinephage/{commit}#cinephage-image"))
        (STATE / "offer").unlink(missing_ok=True)
        return f"Version {commit[:10]} is ready. Restart when you’re done watching."
    raise ValueError("Unknown maintenance action.")


def busy():
    try:
        with (STATE / "lock").open() as lock:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except FileNotFoundError:
        pass
    except BlockingIOError:
        return True
    return False


def last_result():
    result = read("result", {})
    if result.get("boot") and result["boot"] != BOOT_ID.read_text().strip():
        return ""
    return result.get("message", "")


def job(action):
    with (STATE / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            message = perform(action)
        except Exception as error:
            save("result", {"message": f"{action.capitalize()} failed. {error}. See journalctl -u cinephage-{action}."})
            raise
        save("result", {"message": message, "boot": BOOT_ID.read_text().strip()})


if __name__ == "__main__":
    job(sys.argv[1])
