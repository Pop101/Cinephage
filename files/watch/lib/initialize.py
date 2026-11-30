"""Reconcile the offline Watch catalog, desktop shortcuts and per-user choices."""
import fcntl
import json
from pathlib import Path

from catalog import (CATALOG, MASK, SYSTEM_APPS, catalog_cards, preferences, preferences_file,
                     visible, weekly_visible)
from fmhy_refresh import (
    ASSETS, PREFIX, Paths, commit_changes, desktop_text, digest, legacy_entries,
    load_manifest, manual_content, read_cards, owned_desktops, recover_transaction, render_portal,
)


def initialize(paths: Paths, source: Path, icon_root: Path, changes=None) -> None:
    paths.state.mkdir(parents=True, exist_ok=True)
    legacy = legacy_entries(ASSETS)
    with (paths.state / "refresh.lock").open("a") as lock:
        flags = fcntl.LOCK_EX if changes is None else fcntl.LOCK_EX | fcntl.LOCK_NB
        fcntl.flock(lock, flags)
        recover_transaction(paths, legacy)
        choices = preferences(paths)
        writes = {}
        deletes = set()
        if paths.portal.is_file() and not preferences_file(paths).exists():
            previous_urls = {card["url"] for card in read_cards(paths)}
            for item in CATALOG:
                if item["url"] in previous_urls:
                    choices[item["id"]] = True
        choices.update(changes or {})
        writes[preferences_file(paths)] = json.dumps(choices, sort_keys=True).encode()
        for item in CATALOG:
            launcher = paths.applications / (item["id"] + ".desktop")
            if launcher.is_symlink() and launcher.readlink() == SYSTEM_APPS / launcher.name:
                # Previous releases seeded these redundant links. The system entry survives.
                launcher.unlink()
            if launcher.is_symlink():
                continue
            if visible(item["id"], choices):
                if launcher.is_file() and launcher.read_bytes() == MASK:
                    deletes.add(launcher)
            elif not launcher.exists():
                writes[launcher] = MASK

        if paths.manifest.exists() or paths.portal.exists():
            if not (paths.manifest.is_file() and paths.portal.is_file()):
                raise ValueError("Incomplete Watch data. Restore watch.html and fmhy-state together.")
            state = load_manifest(paths)
            owned = owned_desktops(paths, state)
            previous, _ = manual_content(paths, state, owned, [])
            selected = [service for service in state["services"]
                        if paths.applications / f'{PREFIX}{service["id"]}.desktop' in owned]
        else:
            state = json.loads((source / "seed/manifest.json").read_text())
            selected = state["services"]
            previous = []
            for service in selected:
                launcher = paths.applications / f'{PREFIX}{service["id"]}.desktop'
                icon = paths.icons / (service["id"] + ".png")
                if launcher.exists() or icon.exists():
                    raise ValueError(f"Existing FMHY files found without a manifest: {launcher.name}")
                writes[icon] = (source / "seed/icons" / icon.name).read_bytes()
            state["desktop_hashes"] = {}

        for service in selected:
            launcher = paths.applications / f'{PREFIX}{service["id"]}.desktop'
            data = desktop_text(service, paths, weekly_visible(service["id"], choices))
            writes[launcher] = data
            state["desktop_hashes"][launcher.name] = digest(data)
        cards = catalog_cards(previous, choices, icon_root)
        writes[paths.portal] = render_portal(selected, cards, paths, ASSETS, choices)
        writes[paths.manifest] = (json.dumps(state, ensure_ascii=False, indent=2) + "\n").encode()
        writes = {path: data for path, data in writes.items()
                  if not path.is_file() or path.read_bytes() != data}
        if writes or deletes:
            commit_changes(paths, writes, deletes, legacy)


if __name__ == "__main__":
    import sys

    initialize(Paths(Path.home()), Path(sys.argv[1]), Path(sys.argv[2]))
