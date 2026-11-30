"""Find an address on an active local network without sending traffic."""

import json
import subprocess
import sys


def ip_json(command, family, *args):
    result = subprocess.run(
        [command, "-j", family, *args], check=True, capture_output=True, text=True
    )
    return json.loads(result.stdout)


def local_address(command):
    for family in ("-4", "-6"):
        interfaces = ip_json(command, family, "address", "show", "up", "scope", "global")
        addresses = {
            interface["ifname"]: [
                address["local"] for address in interface.get("addr_info", [])
                if not (address.get("tentative") or address.get("dadfailed"))
            ]
            for interface in interfaces if interface["ifname"] != "lo"
        }
        if not any(addresses.values()):
            continue
        routes = ip_json(command, family, "route", "show", "default")
        for route in sorted(routes, key=lambda route: route.get("metric", 0)):
            candidates = addresses.get(route.get("dev"), [])
            if candidates:
                preferred = route.get("prefsrc")
                return preferred if preferred in candidates else candidates[0]
        return next(addr[0] for addr in addresses.values() if addr)
    return ""


if __name__ == "__main__":
    print(local_address(sys.argv[1]))
