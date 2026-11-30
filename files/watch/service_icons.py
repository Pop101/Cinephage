"""Give catalog tiles without supplied artwork a readable, offline monogram."""
import hashlib
import html
import json
from pathlib import Path
import re
import sys

PALETTE = ("#1c5266", "#285245", "#4e4674", "#654052", "#504a31", "#365379")


def install_icons(source, destination):
    destination.mkdir(parents=True, exist_ok=True)
    for item in json.loads((source / "services.json").read_text(encoding="utf-8")):
        stem = "cinephage-favicon-" + item["id"]
        logo = source / "icons" / (stem + ".png")
        if logo.exists():
            (destination / logo.name).write_bytes(logo.read_bytes())
            continue
        words = re.findall(r"[^\W_]+", item["name"])
        initials = words[0][:2] if len(words) == 1 else "".join(word[0] for word in words[:3])
        color = PALETTE[hashlib.sha256(stem.encode()).digest()[0] % len(PALETTE)]
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">'
               f'<rect width="128" height="128" rx="22" fill="{color}"/>'
               f'<text x="64" y="78" fill="#fff" text-anchor="middle" '
               f'font-family="Inter,sans-serif" font-weight="700" font-size="42">'
               f'{html.escape(initials.upper())}</text></svg>')
        (destination / (stem + ".svg")).write_text(svg, encoding="utf-8")


if __name__ == "__main__":
    install_icons(Path(__file__).resolve().parent, Path(sys.argv[1]))
