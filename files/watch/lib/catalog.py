"""User choices survive image upgrades and weekly source rotations."""
import json
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1]
CATALOG = json.loads((SOURCE / "services.json").read_text(encoding="utf-8"))
BY_ID = {item["id"]: item for item in CATALOG}
SYSTEM_APPS = Path("/run/current-system/sw/share/applications")
MASK = b"[Desktop Entry]\nType=Application\nName=Hidden service\nHidden=true\nX-Cinephage-Visibility=true\n"


def preferences_file(paths):
    return paths.config.parent / "cinephage" / "services.json"


def preferences(paths):
    path = preferences_file(paths)
    if not path.exists():
        return {}
    choices = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(choices, dict) or any(type(value) is not bool for value in choices.values()):
        raise ValueError("Invalid service visibility settings.")
    return choices


def visible(service_id, choices):
    return choices.get(service_id, BY_ID.get(service_id, {}).get("defaultVisible", True))


def weekly_visible(service_id, choices):
    return visible("weekly", choices) and visible("weekly/" + service_id, choices)


def catalog_cards(previous, choices, icon_root):
    # URLs also identify catalog entries in portals produced before service preferences.
    known = {item["url"] for item in CATALOG}
    personal = [card for card in previous if card["url"] not in known]
    cards = []
    for item in CATALOG:
        if item["watch"] and visible(item["id"], choices):
            icon = icon_root / f'cinephage-favicon-{item["id"]}.png'
            if not icon.exists():
                icon = icon.with_suffix(".svg")
            cards.append({**item, "icon": icon.as_uri()})
    return cards + personal
