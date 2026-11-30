"""Route a catalog service through Watch so direct KDE launches count in Recents."""
from pathlib import Path
import sys
from urllib.parse import quote

from fmhy_refresh import Paths, parse_cards


def watch_link(paths: Paths, url: str) -> str | None:
    if not paths.portal.is_file() or paths.portal.is_symlink():
        return None
    page = paths.portal.read_text(encoding="utf-8")
    if '<meta name="cinephage-launch" content="fragment">' not in page:
        return None
    if any(card["url"] == url for card in parse_cards(page)):
        return f"{paths.portal.as_uri()}#open={quote(url, safe='')}"
    return None


if __name__ == "__main__":
    try:
        link = watch_link(Paths(Path.home()), sys.argv[1])
    except (OSError, ValueError):
        link = None
    if link is None:
        sys.exit(1)
    print(link)
