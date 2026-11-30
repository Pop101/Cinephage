"""Build NetworkManager keyfiles without putting Wi-Fi secrets in Nix."""

from getpass import GetPassWarning, getpass
from io import BytesIO
import re
import subprocess
import tarfile
from uuid import uuid4
import warnings


CONNECTIONS = "/etc/NetworkManager/system-connections"


def keyfile_string(value):
    return value.replace("\\", "\\\\").replace(" ", "\\s").replace("\t", "\\t").replace("\n", "\\n").replace("\r", "\\r")


def make_profile(ssid, key_mgmt, password="", *, hidden=False):
    if isinstance(ssid, str):
        ssid = ssid.encode("utf-8")
    if not 1 <= len(ssid) <= 32:
        raise ValueError("The Wi-Fi name must be 1–32 bytes.")

    security = ""
    if key_mgmt == "wpa-psk":
        if not (
            (8 <= len(password) <= 63 and password.isascii() and password.isprintable())
            or re.fullmatch(r"[0-9a-fA-F]{64}", password)
        ):
            raise ValueError("WPA-Personal needs an ASCII passphrase of 8–63 characters or 64 hexadecimal digits.")
        security = f"key-mgmt=wpa-psk\npsk={keyfile_string(password)}\n"
    elif key_mgmt == "sae":
        if not password or not password.isprintable():
            raise ValueError("WPA3-Personal needs a printable passphrase.")
        security = f"key-mgmt=sae\npsk={keyfile_string(password)}\n"
    elif key_mgmt in ("wep-open", "wep-shared"):
        if len(password) not in (5, 13) and not re.fullmatch(r"(?:[0-9a-fA-F]{10}|[0-9a-fA-F]{26})", password):
            raise ValueError("The saved WEP key has an unsupported format.")
        security = (
            f"key-mgmt=none\nauth-alg={key_mgmt[4:]}\n"
            f"wep-key0={keyfile_string(password)}\nwep-key-type=1\n"
        )
    elif key_mgmt == "owe":
        security = "key-mgmt=owe\n"
    elif key_mgmt != "open":
        raise ValueError("Unsupported Wi-Fi authentication.")

    uid = uuid4()
    connection_id = keyfile_string(ssid.decode("utf-8", errors="replace"))
    ssid_value = ";".join(map(str, ssid)) + ";"
    security_block = f"\n[wifi-security]\n{security}" if security else ""
    priority = -10 if key_mgmt in ("open", "wep-open", "wep-shared") else 0
    profile = f"""[connection]
id={connection_id}
uuid={uid}
type=wifi
autoconnect=true
autoconnect-priority={priority}
autoconnect-retries=2

[wifi]
mode=infrastructure
ssid={ssid_value}
hidden={str(hidden).lower()}
powersave=2
{security_block}
[ipv4]
method=auto

[ipv6]
method=auto
"""
    return f"wifi-{uid}.nmconnection", profile.encode("utf-8")


def prompt_network():
    ssid = input("What's the Wi-Fi name? The one with internet, please. ")
    mode = input("Security [personal/sae/open/owe] (default: personal) ").strip().lower()
    mode = {"": "wpa-psk", "personal": "wpa-psk"}.get(mode, mode)
    if mode not in ("wpa-psk", "sae", "open", "owe"):
        raise ValueError("Choose personal, sae, open, or owe.")
    password = ""
    if mode in ("wpa-psk", "sae"):
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            password = getpass("What's the Wi-Fi password? I'll keep my eyes closed. ")
    hidden = input("Is this a hidden network? [y/N] ").strip().lower() in ("y", "yes")
    return ssid, mode, password, hidden


def read_wifi_profiles():
    profiles = {}
    names = set()
    while input("Add a Wi-Fi network? [y/N] ").strip().lower() in ("y", "yes"):
        ssid, mode, password, hidden = prompt_network()
        if ssid in names:
            print("That Wi-Fi network is already on the list.")
            continue
        name, profile = make_profile(ssid, mode, password, hidden=hidden)
        profiles[name] = profile
        names.add(ssid)
    return profiles


def install_profiles(image, profiles):
    archive = BytesIO()
    with tarfile.open(fileobj=archive, mode="w") as stream:
        for filename, profile in profiles.items():
            info = tarfile.TarInfo(filename)
            info.mode = 0o600
            info.size = len(profile)
            stream.addfile(info, BytesIO(profile))
    subprocess.run(
        ["guestfish", "--rw", "--format=raw", "-a", image, "-m", "/dev/sda2",
         "mkdir-p", CONNECTIONS, ":", "tar-in", "-", CONNECTIONS, ":", "sync"],
        input=archive.getvalue(),
        check=True,
    )
