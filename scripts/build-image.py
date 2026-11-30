#!/usr/bin/env python3
"""Build a Cinephage image and provision Wi-Fi outside the Nix store."""

import argparse
from getpass import GetPassWarning
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from wifi_profiles import install_profiles, read_wifi_profiles


ROOT = Path(__file__).resolve().parents[1]
HOST = Path("hosts/cinephage")
AUTHORIZED_KEYS = HOST / "authorized-keys"
IMAGE_TARGET = "nixosConfigurations.cinephage-image.config.system.build.image"


def confirm_ssh_keys():
    answer = input("You did paste in your SSH public key, right? [Y/n] ").strip().lower()
    if answer not in ("", "y", "yes"):
        raise ValueError(f"Add your public key to {AUTHORIZED_KEYS}, then run this again.")

    path = ROOT / AUTHORIZED_KEYS
    if not path.is_file():
        raise ValueError(f"I checked. {AUTHORIZED_KEYS} is missing. Copy your .pub file there.")
    if b"PRIVATE KEY-----" in path.read_bytes():
        raise ValueError(f"{AUTHORIZED_KEYS} contains a private key. Replace it with public keys.")
    result = subprocess.run(
        ["ssh-keygen", "-l", "-f", path],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if result.returncode:
        raise ValueError(f"{AUTHORIZED_KEYS} needs at least one valid OpenSSH public key.")


def build_image(output, profiles, include_keys=False):
    print("Building the base image. This is the part where Nix makes you wait.", flush=True)
    with TemporaryDirectory(prefix="cinephage-build-") as scratch:
        source = Path(scratch) / "source"
        result = Path(scratch) / "result"
        host_files = ["default.nix", "image.nix"]
        for relative in ("flake.nix", "flake.lock", *(HOST / name for name in host_files)):
            target = source / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / relative, target)
        for name in ("files", "modules", "tests"):
            shutil.copytree(ROOT / name, source / name, ignore=shutil.ignore_patterns("*.img", "__pycache__"))
        if shutil.which("git"):
            status = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"],
                                    cwd=ROOT, capture_output=True)
            if (status.returncode == 0 and not status.stdout.strip()
                    and not subprocess.check_output(["git", "rev-parse", "--show-prefix"], cwd=ROOT).strip()):
                commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
                if re.fullmatch(r"[0-9a-f]{40}", commit):
                    (source / ".cinephage-revision").write_text(commit)
        subprocess.run(
            ["nix", "--extra-experimental-features", "nix-command flakes", "build",
             "--out-link", result, f"path:{source}#{IMAGE_TARGET}"],
            check=True,
        )
        personalize_image(result / "cinephage.img", output, profiles, include_keys)

def personalize_image(base, output, profiles, include_keys=False):
    with TemporaryDirectory(prefix=".cinephage-", dir=output.parent) as scratch:
        image = Path(scratch) / "cinephage.img"
        image.touch(mode=0o600)
        subprocess.run(["cp", "--reflink=auto", "--sparse=always", "--", base, image], check=True)

        if include_keys:
            subprocess.run(
                ["guestfish", "--rw", "--format=raw", "-a", image, "-m", "/dev/sda2",
                 "mkdir-p", "/var/lib/cinephage-keys", ":", "upload", ROOT / AUTHORIZED_KEYS,
                 "/var/lib/cinephage-keys/cinephage", ":", "chmod", "0644",
                 "/var/lib/cinephage-keys/cinephage", ":", "sync"], check=True)
        if profiles:
            install_profiles(image, profiles)
        subprocess.run(["mv", "--no-clobber", "--no-target-directory", "--", image, output], check=True)
        if image.exists():
            raise FileExistsError(f"{output} already exists.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path, default=Path("cinephage.img"),
                        help="output .img file (default: ./cinephage.img)")
    parser.add_argument("--personalize", action="store_true",
                        help="include your authorized SSH keys and optionally provision Wi-Fi")
    args = parser.parse_args()
    output = args.output.expanduser().absolute()
    if not sys.platform.startswith("linux") or (args.personalize and not sys.stdin.isatty()):
        parser.error("Run this from an interactive terminal on a Linux Nix builder.")
    if output.suffix != ".img" or not output.parent.is_dir():
        parser.error("Choose an output filename ending in .img in an existing directory.")
    if os.path.lexists(output):
        parser.error(f"{output} already exists. Pick a fresh filename.")
    for command in (["nix", "cp", "mv"] + (["ssh-keygen"] if args.personalize else [])):
        if not shutil.which(command):
            parser.error(f"Missing {command} on the build machine.")

    os.umask(0o077)
    try:
        profiles = {}
        if args.personalize:
            confirm_ssh_keys()
            profiles = read_wifi_profiles()
        if args.personalize and not shutil.which("guestfish"):
            parser.error("Personalizing this image requires guestfish on the build machine.")
        build_image(output, profiles, args.personalize)
    except (EOFError, KeyboardInterrupt, GetPassWarning):
        print("\nBuild cancelled. Use a terminal with hidden password input.", file=sys.stderr)
        return 1
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        print(f"Build stopped. {error}", file=sys.stderr)
        return 1

    print(f"Image ready at {output}")
    if args.personalize:
        print("Use the IP on the home screen to connect over SSH.")
    else:
        print("The buyer can choose Wi-Fi and services on first boot.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
