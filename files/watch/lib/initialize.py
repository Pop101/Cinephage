"""Install the inspected Watch lineup once for a fresh kiosk, without network access."""
import fcntl
import json
from pathlib import Path

from fmhy_refresh import (
    ASSETS, PREFIX, Paths, atomic_write, commit_changes, desktop_text, digest, legacy_entries,
    load_manifest, read_cards, recover_transaction, render_cards, render_portal,
)


def initialize(paths: Paths, source: Path, icon_root: Path) -> None:
    paths.state.mkdir(parents=True, exist_ok=True)
    legacy = legacy_entries(ASSETS)
    with (paths.state / "refresh.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        recover_transaction(paths, legacy)
        if paths.manifest.exists() or paths.portal.exists():
            load_manifest(paths)
            if not paths.manifest.is_file() or not paths.portal.is_file():
                raise ValueError("Incomplete Watch data. Restore watch.html and fmhy-state together.")
            # Keep saved picks and personal links when the installed template changes.
            current = paths.portal.read_bytes()
            if b'<main class="grid">' in current or b'<main class="screen">' in current:
                updated = render_cards(read_cards(paths), ASSETS)
                if updated != current:
                    atomic_write(paths.portal, updated)
            return

        state = json.loads((source / "seed/manifest.json").read_text())
        writes = {}
        hashes = {}
        for service in state["services"]:
            launcher = paths.applications / f'{PREFIX}{service["id"]}.desktop'
            icon = paths.icons / (service["id"] + ".png")
            if launcher.exists() or icon.exists():
                raise ValueError(f"Existing FMHY files found without a manifest: {launcher.name}")
            writes[launcher] = desktop_text(service, paths)
            hashes[launcher.name] = digest(writes[launcher])
            writes[icon] = (source / "seed/icons" / icon.name).read_bytes()

        state["desktop_hashes"] = hashes
        manual = []
        for item in json.loads((source / "services.json").read_text()):
            if item["watch"]:
                icon = icon_root / f'cinephage-favicon-{item["id"]}.png'
                manual.append({**item, "icon": icon.as_uri()})
        writes[paths.portal] = render_portal(state["services"], manual, paths, ASSETS)
        writes[paths.manifest] = (json.dumps(state, ensure_ascii=False, indent=2) + "\n").encode()
        commit_changes(paths, writes, set(), legacy)


if __name__ == "__main__":
    import sys

    initialize(Paths(Path.home()), Path(sys.argv[1]), Path(sys.argv[2]))
