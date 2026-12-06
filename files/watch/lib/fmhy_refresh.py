#!/usr/bin/env python3
"""Refresh only Cinephage's owned FMHY launchers, with rollback."""
from __future__ import annotations

import argparse
import base64
import configparser
from concurrent.futures import ThreadPoolExecutor
import datetime as dt
import fcntl
import hashlib
import html
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import quote, urljoin, urlsplit
from urllib.request import Request, urlopen

from catalog import BY_ID, FMHY_GROUP, preferences, preferences_file, visible
from fmhy_source import normalize_url, parse_services, select_services

SOURCE_URL = "https://fmhy.net/single-page.md"
MANAGER = "FMHY"
PREFIX = "cinephage-fmhy-"
DEFAULT_EXCLUDES = {"movy", "movby", "cinejoy", "cineby"}
MAX_SOURCE = 4_000_000
MAX_IMAGE = 1_500_000
ASSETS = Path(__file__).resolve().parent.parent / "assets"


class Paths:
    def __init__(self, home: Path):
        self.home = Path(home).absolute()
        self.applications = self.home / ".local/share/applications"
        self.portal = self.home / ".local/share/cinephage/watch.html"
        self.config = self.home / ".config/cinephagerc"
        self.state = self.home / ".local/share/cinephage/fmhy-state"
        self.manifest = self.state / "manifest.json"
        self.browser = self.home / ".local/bin/cinephage-browser"
        self.icons = self.state / "icons"
        self.journal = self.state / "transaction.json"


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_config(paths: Paths) -> tuple[int, set[str]]:
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str
    if paths.config.exists():
        with paths.config.open(encoding="utf-8") as handle:
            parser.read_file(handle)
    count = parser.getint("FMHY", "Count", fallback=5)
    if not 1 <= count <= 50:
        raise ValueError("FMHY Count must be an integer from 1 to 50; menu unchanged.")
    extra = parser.get("FMHY", "Excluded", fallback="")
    return count, DEFAULT_EXCLUDES | {
        value.strip().casefold() for value in re.split(r"[,;]", extra) if value.strip()
    }


def atomic_write(path: Path, data: bytes, mode: int = 0o644) -> None:
    if path.is_symlink():
        raise ValueError(f"Refusing to replace a symlink: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.chmod(mode)
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        temporary.unlink(missing_ok=True)


def load_manifest(paths: Paths) -> dict:
    if not paths.manifest.exists():
        for path in paths.applications.glob(PREFIX + "*.desktop"):
            if path.is_file() and b"\nX-Cinephage-ManagedBy=FMHY\n" in path.read_bytes():
                raise ValueError("FMHY ownership manifest is missing; restore it before refreshing.")
        return {"version": 1, "services": [], "desktop_hashes": {}, "legacy_migrated": False}
    if paths.manifest.is_symlink():
        raise ValueError("FMHY manifest must be a regular file.")
    value = json.loads(paths.manifest.read_text(encoding="utf-8"))
    if value.get("version") != 1 or not isinstance(value.get("services"), list):
        raise ValueError("Unsupported FMHY manifest; menu unchanged.")
    for service in value["services"]:
        if not isinstance(service, dict) or not re.fullmatch(
            r"[a-z0-9][a-z0-9-]{0,79}", service.get("id", "")
        ):
            raise ValueError("Invalid service in FMHY manifest; menu unchanged.")
    hashes = value.get("desktop_hashes")
    if not isinstance(hashes, dict) or any(
        not re.fullmatch(r"cinephage-fmhy-[a-z0-9][a-z0-9-]{0,79}\.desktop", key)
        or not re.fullmatch(r"[0-9a-f]{64}", checksum)
        for key, checksum in hashes.items()
    ):
        raise ValueError("Invalid ownership manifest; menu unchanged.")
    return value


def legacy_entries(assets: Path) -> list[dict]:
    value = json.loads((assets / "legacy-managed.json").read_text(encoding="utf-8"))
    for item in value:
        if (
            not re.fullmatch(r"[a-z0-9][a-z0-9-]*\.desktop", item["desktop"])
            or not re.fullmatch(r"[0-9a-f]{64}", item["sha256"])
        ):
            raise ValueError("Invalid legacy migration inventory.")
    return value


def owned_desktops(paths: Paths, state: dict) -> set[Path]:
    result = set()
    for filename, checksum in state["desktop_hashes"].items():
        path = paths.applications / filename
        if path.is_file() and not path.is_symlink():
            data = path.read_bytes()
            if digest(data) == checksum and b"\nX-Cinephage-ManagedBy=FMHY\n" in data:
                result.add(path)
    return result


class CardParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.cards = []
        self.card = None
        self.in_span = False

    def handle_starttag(self, tag, pairs):
        attrs = dict(pairs)
        if tag == "a" and "card" in attrs.get("class", "").split():
            if self.card is not None:
                raise ValueError("Nested Watch cards; menu unchanged.")
            self.card = {
                "name": "", "url": attrs.get("href", ""),
                "description": attrs.get("title", ""), "icon": "",
                "managed": attrs.get("data-cinephage-managed", ""),
                "id": attrs.get("data-fmhy-id", ""),
            }
        elif self.card is not None and tag == "img":
            self.card["icon"] = attrs.get("src", "")
        elif self.card is not None and tag == "span":
            self.in_span = True

    def handle_data(self, text):
        if self.card is not None and self.in_span:
            self.card["name"] += text

    def handle_endtag(self, tag):
        if tag == "span":
            self.in_span = False
        if tag == "a" and self.card is not None:
            if not self.card["name"] or not self.card["url"]:
                raise ValueError("Invalid Watch card; menu unchanged.")
            self.cards.append(self.card)
            self.card = None


def read_cards(paths: Paths) -> list[dict]:
    if not paths.portal.is_file() or paths.portal.is_symlink():
        raise ValueError("Existing Watch portal is required for a safe migration.")
    return parse_cards(paths.portal.read_text(encoding="utf-8"))


def parse_cards(page: str) -> list[dict]:
    parser = CardParser()
    parser.feed(page)
    parser.close()
    if parser.card is not None or (not parser.cards and 'id="empty-library"' not in page):
        raise ValueError("Watch portal has no valid cards; menu unchanged.")
    return parser.cards


def desktop_details(path: Path, paths: Paths) -> dict | None:
    """Read URL launchers as data; never execute a desktop entry."""
    try:
        parser = configparser.ConfigParser(interpolation=None, strict=False)
        parser.optionxform = str
        parser.read_string(path.read_text(encoding="utf-8"))
        entry = parser["Desktop Entry"]
        args = shlex.split(entry.get("Exec", ""))
        if len(args) != 2 or args[0] != str(paths.browser):
            return None
        url = args[1].replace("%%", "%")
        if urlsplit(url).scheme not in {"http", "https"}:
            return None
        return {"name": entry.get("Name", ""), "url": url, "icon": entry.get("Icon", "")}
    except (OSError, UnicodeError, ValueError, configparser.Error, KeyError):
        return None


def manual_url_key(url: str) -> str | None:
    try:
        return normalize_url(url)
    except ValueError:
        # A saved local page or application is valid manual menu content.
        return None


def manual_content(paths: Paths, state: dict, owned: set[Path], migrating: list[dict]):
    old_urls = {normalize_url(item["url"]) for item in migrating}
    manual = []
    previous_ids = {item["id"] for item in state["services"]}
    for card in read_cards(paths):
        if card["managed"] == MANAGER and card["id"] not in previous_ids:
            raise ValueError("Watch contains FMHY picks absent from its manifest; restore ownership state.")
        if card["managed"] == MANAGER and card["id"] in previous_ids:
            launcher = paths.applications / f'{PREFIX}{card["id"]}.desktop'
            if launcher in owned or not launcher.exists():
                continue
            # A user-edited managed launcher is now manual and must survive.
            details = desktop_details(launcher, paths)
            if details:
                card.update({key: details[key] for key in ("name", "url")})
            card["managed"] = ""
            card["id"] = ""
        elif manual_url_key(card["url"]) in old_urls:
            continue
        manual.append(card)
    manual_urls = {key for card in manual if (key := manual_url_key(card["url"])) is not None}
    removing = {paths.applications / item["desktop"] for item in migrating}
    for path in paths.applications.glob("*.desktop"):
        if path in owned or path in removing:
            continue
        details = desktop_details(path, paths)
        if details:
            if (key := manual_url_key(details["url"])) is not None:
                manual_urls.add(key)
    manual_urls.update(normalize_url(item["url"]) for item in BY_ID.values())
    return manual, manual_urls


def fetch_bytes(url: str, maximum: int, timeout: int = 20) -> bytes:
    request = Request(url, headers={"User-Agent": "Cinephage/1.0 (FMHY weekly refresh)"})
    with urlopen(request, timeout=timeout) as response:
        if urlsplit(response.geturl()).scheme != "https":
            raise ValueError("Refusing a non-HTTPS redirect.")
        data = response.read(maximum + 1)
    if len(data) > maximum:
        raise ValueError("Remote response is too large.")
    return data


class IconParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []

    def handle_starttag(self, tag, pairs):
        attrs = dict(pairs)
        if tag == "link" and any("icon" in rel for rel in attrs.get("rel", "").lower().split()):
            if attrs.get("href"):
                self.urls.append(attrs["href"])


def image_dimensions(path: Path) -> tuple[int, int]:
    result = subprocess.run(
        ["identify", "-ping", "-format", "%w %h", str(path) + "[0]"],
        capture_output=True, text=True, timeout=10, check=True,
    )
    width, height = map(int, result.stdout.strip().split()[:2])
    if not (16 <= min(width, height) <= max(width, height) <= 2048):
        raise ValueError("Favicon dimensions are outside supported limits.")
    return width, height


def prepare_icon(service: dict, destination: Path, paths: Paths) -> None:
    """Use real cached/site favicons; a failure aborts the menu replacement."""
    candidates = [paths.icons / f'{service["id"]}.png']
    names = {service["id"], re.sub(r"[^a-z0-9]", "", service["name"].casefold())}
    for name in names:
        candidates.append(paths.home / f".local/share/icons/hicolor/256x256/apps/cinephage-favicon-{name}.png")
    for existing in candidates:
        if existing.is_file() and not existing.is_symlink():
            try:
                image_dimensions(existing)
                shutil.copyfile(existing, destination)
                return
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
    site = service["url"]
    urls = []
    try:
        parser = IconParser()
        parser.feed(fetch_bytes(site, 750_000, timeout=8).decode("utf-8", errors="replace"))
        urls.extend(urljoin(site, link) for link in parser.urls[:5])
    except Exception:
        pass  # Browser-only anti-bot pages do not disqualify a listed service.
    urls.extend(urljoin(site, name) for name in ("/apple-touch-icon.png", "/favicon.ico"))
    hostname = urlsplit(site).hostname
    urls.append("https://www.google.com/s2/favicons?domain=" + quote(hostname or "") + "&sz=256")
    errors = []
    with tempfile.TemporaryDirectory(prefix="icon-", dir=destination.parent) as temp:
        source = Path(temp) / "source.image"
        for url in dict.fromkeys(urls):
            if urlsplit(url).scheme != "https":
                continue
            try:
                source.write_bytes(fetch_bytes(url, MAX_IMAGE, timeout=8))
                image_dimensions(source)
                subprocess.run(
                    ["magick", "-limit", "memory", "128MiB", "-limit", "map", "256MiB",
                     str(source) + "[0]", "-auto-orient", "-background", "none", "-alpha", "on",
                     "-resize", "220x220", "-gravity", "center", "-extent", "256x256",
                     "-strip", "-depth", "8", "PNG32:" + str(destination)],
                    capture_output=True, text=True, timeout=20, check=True,
                )
                if image_dimensions(destination) != (256, 256):
                    raise ValueError("Favicon conversion produced an unexpected size.")
                return
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                errors.append(type(error).__name__)
                destination.unlink(missing_ok=True)
    raise ValueError(f'No usable favicon for {service["name"]}; keeping existing menu ({", ".join(errors)}).')


def desktop_quote(value: str) -> str:
    # Desktop Exec uses its own quoting rules, not shell quoting.
    if any(ord(character) < 32 for character in value):
        raise ValueError("Control character in desktop argument.")
    value = value.replace("%", "%%").replace("\\", "\\\\\\\\")
    for character in ('"', chr(96), "$"):
        value = value.replace(character, "\\\\" + character)
    return '"' + value + '"'


def desktop_text(service: dict, paths: Paths, shown: bool = True) -> bytes:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,79}", service["id"]):
        raise ValueError("Invalid FMHY service identifier.")
    name = service["name"].replace("\\", "\\\\")
    if any(ord(character) < 32 for character in name):
        raise ValueError("Control character in service name.")
    return (
        "[Desktop Entry]\nVersion=1.0\nType=Application\n"
        f"Name={name}\nComment=Weekly FMHY recommendation\n"
        f"Exec={desktop_quote(str(paths.browser))} {desktop_quote(service['url'])}\n"
        f"Hidden={str(not shown).lower()}\n"
        f"Icon={paths.icons / (service['id'] + '.png')}\n"
        "Terminal=false\nCategories=AudioVideo;Video;Player;TV;\n"
        "Keywords=tv;stream;video;media;fmhy;\nStartupNotify=false\n"
        "X-Cinephage-ManagedBy=FMHY\n"
        f"X-Cinephage-ServiceId={service['id']}\n"
    ).encode("utf-8")


def render_portal(services: list[dict], manual: list[dict], paths: Paths, assets: Path, choices=None) -> bytes:
    if choices is None:
        choices = preferences(paths)
    if not visible(FMHY_GROUP, choices):
        return render_cards(manual, assets)
    weekly = [{
        **entry, "managed": MANAGER, "icon": (paths.icons / (entry["id"] + ".png")).as_uri(),
    } for entry in services]
    return render_cards(weekly + manual, assets)


def render_cards(cards: list[dict], assets: Path) -> bytes:
    markup = []
    for card in cards:
        attributes = ""
        if card.get("managed") == MANAGER:
            attributes = f' data-cinephage-managed="FMHY" data-fmhy-id="{html.escape(card["id"])}"'
        markup.append(
            f'<a class="card" href="{html.escape(card["url"])}" title="{html.escape(card["description"])}"{attributes}>'
            f'<div class="artwork"><img alt="" src="{html.escape(card["icon"])}"></div>'
            f'<span class="name">{html.escape(card["name"])}</span></a>'
        )

    template = (assets / "watch-template.html").read_text(encoding="utf-8")
    if template.count("<!--APP_CARDS-->") != 1:
        raise ValueError("Invalid Watch template.")
    return template.replace("<!--APP_CARDS-->", "\n".join(markup) or '<p id="empty-library">Choose services in Manage Services.</p>').encode("utf-8")


def allowed_transaction_path(path: Path, paths: Paths, legacy: list[dict]) -> bool:
    if path in {paths.portal, paths.manifest, preferences_file(paths)}:
        return True
    if path.parent == paths.icons and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,79}\.png", path.name):
        return True
    if path.parent != paths.applications:
        return False
    return bool(
        re.fullmatch(r"cinephage-fmhy-[a-z0-9][a-z0-9-]{0,79}\.desktop", path.name)
        or (path.suffix == ".desktop" and path.stem in BY_ID)
        or path.name in {entry["desktop"] for entry in legacy}
    )


def recover_transaction(paths: Paths, legacy: list[dict]) -> None:
    if not paths.journal.exists():
        return
    journal = json.loads(paths.journal.read_text(encoding="utf-8"))
    if journal.get("version") != 1:
        raise ValueError("Unrecognized pending FMHY transaction.")
    snapshots = journal["snapshots"]
    for snapshot in snapshots:
        path = Path(snapshot["path"])
        if not allowed_transaction_path(path, paths, legacy) or path.is_symlink():
            raise ValueError("Refusing an unsafe pending FMHY transaction.")
    for snapshot in reversed(snapshots):
        path = Path(snapshot["path"])
        if snapshot["content"] is None:
            path.unlink(missing_ok=True)
        else:
            atomic_write(path, base64.b64decode(snapshot["content"], validate=True), snapshot["mode"])
    paths.journal.unlink()
    print("Recovered interrupted FMHY menu update.", file=sys.stderr)


def commit_changes(paths: Paths, writes: dict[Path, bytes], deletes: set[Path], legacy: list[dict]) -> None:
    snapshots = []
    for path in dict.fromkeys([*writes, *sorted(deletes)]):
        if not allowed_transaction_path(path, paths, legacy) or path.is_symlink():
            raise ValueError(f"Refusing to change an unowned path: {path}")
        if path.exists() and not path.is_file():
            raise ValueError(f"Expected a regular file: {path}")
        snapshots.append({
            "path": str(path),
            "content": base64.b64encode(path.read_bytes()).decode() if path.exists() else None,
            "mode": (path.stat().st_mode & 0o777) if path.exists() else 0o644,
        })
    atomic_write(paths.journal, json.dumps({"version": 1, "snapshots": snapshots}).encode())
    try:
        for path, data in writes.items():
            atomic_write(path, data)
        for path in sorted(deletes):
            path.unlink(missing_ok=True)
        paths.journal.unlink()
    except BaseException:
        recover_transaction(paths, legacy)
        raise


def rebuild_cache(paths: Paths) -> None:
    for command in (["update-desktop-database", str(paths.applications)],
                    ["kbuildsycoca6", "--noincremental"]):
        if shutil.which(command[0]):
            try:
                result = subprocess.run(command, capture_output=True, text=True, timeout=45)
                if result.returncode:
                    print(f"Menu saved; {command[0]} reported a cache warning.", file=sys.stderr)
            except (OSError, subprocess.SubprocessError) as error:
                print(f"Menu saved; cache refresh warning: {error}", file=sys.stderr)


def refresh(paths: Paths, markdown: str, assets: Path = ASSETS,
            icon_preparer=prepare_icon, update_cache: bool = True) -> dict:
    legacy = legacy_entries(assets)
    paths.state.mkdir(parents=True, exist_ok=True)
    with (paths.state / "refresh.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ValueError("An FMHY refresh is already running.") from error
        recover_transaction(paths, legacy)
        count, excluded = read_config(paths)
        candidates = parse_services(markdown)
        state = load_manifest(paths)
        owned = owned_desktops(paths, state)
        migrating = []
        if not state.get("legacy_migrated"):
            for item in legacy:
                path = paths.applications / item["desktop"]
                if path.is_file() and not path.is_symlink() and digest(path.read_bytes()) == item["sha256"]:
                    migrating.append(item)
        manual, manual_urls = manual_content(paths, state, owned, migrating)
        expected_files = {
            path: digest(path.read_bytes())
            for path in owned | {paths.applications / item["desktop"] for item in migrating}
        }
        expected_portal = digest(paths.portal.read_bytes())
        # An edited/colliding generated launcher is not ours to overwrite.
        available = []
        for candidate in candidates:
            path = paths.applications / f'{PREFIX}{candidate["id"]}.desktop'
            if path.exists() or path.is_symlink():
                if path not in owned:
                    continue
            available.append(candidate)
        choices = preferences(paths)
        show_fmhy = visible(FMHY_GROUP, choices)
        selected = select_services(available, count, excluded, manual_urls)
        writes = {}
        hashes = {}
        with tempfile.TemporaryDirectory(prefix="staging-", dir=paths.state) as staging:
            with ThreadPoolExecutor(max_workers=4) as workers:
                futures = [
                    workers.submit(icon_preparer, service, Path(staging) / f'{service["id"]}.png', paths)
                    for service in selected
                ]
                for future in futures:
                    future.result()
            for service in selected:
                icon = Path(staging) / f'{service["id"]}.png'
                image = icon.read_bytes()
                if not image.startswith(b"\x89PNG\r\n\x1a\n") or len(image) > MAX_IMAGE:
                    raise ValueError("Icon preparer did not produce a valid-size PNG.")
                writes[paths.icons / icon.name] = image
                filename = f'{PREFIX}{service["id"]}.desktop'
                data = desktop_text(service, paths, show_fmhy)
                writes[paths.applications / filename] = data
                hashes[filename] = digest(data)
            writes[paths.portal] = render_portal(selected, manual, paths, assets)
        new_state = {
            "version": 1, "updated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "source_url": SOURCE_URL, "source_sha256": digest(markdown.encode("utf-8")),
            "count": count, "services": selected, "desktop_hashes": hashes,
            "legacy_migrated": True,
        }
        writes[paths.manifest] = (json.dumps(new_state, ensure_ascii=False, indent=2) + "\n").encode()
        deletions = (owned - set(writes)) | {paths.applications / item["desktop"] for item in migrating}
        for previous in state["services"]:
            icon = paths.icons / f'{previous["id"]}.png'
            if icon not in writes and not icon.is_symlink():
                # Preserve the icon if its edited launcher was promoted to manual.
                launcher = paths.applications / f'{PREFIX}{previous["id"]}.desktop'
                if launcher in owned or not launcher.exists():
                    deletions.add(icon)
        if digest(paths.portal.read_bytes()) != expected_portal or any(
            path.is_symlink() or not path.is_file() or digest(path.read_bytes()) != checksum
            for path, checksum in expected_files.items()
        ):
            raise ValueError("The menu changed during refresh; keeping those changes. Run refresh again.")
        for path in writes:
            if path.parent == paths.applications and path not in owned and (path.exists() or path.is_symlink()):
                raise ValueError(f"A new launcher appeared during refresh; preserving {path.name}.")
        # No files are removed until the replacement set and all icons are ready.
        commit_changes(paths, writes, deletions, legacy)
    if update_cache:
        rebuild_cache(paths)
    result = {
        "count": count, "services": [entry["name"] for entry in selected],
        "manual_cards": len(manual),
        "removed_launchers": sorted(path.name for path in deletions if path.suffix == ".desktop"),
        "source_sha256": new_state["source_sha256"],
    }
    print(json.dumps(result, ensure_ascii=False))
    return result


def render_saved(paths: Paths, assets: Path = ASSETS) -> None:
    """Rebuild the portal from saved picks without resurrecting the old list."""
    paths.state.mkdir(parents=True, exist_ok=True)
    with (paths.state / "refresh.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        recover_transaction(paths, legacy_entries(assets))
        state = load_manifest(paths)
        if not state.get("legacy_migrated"):
            raise ValueError("Run cinephage-refresh-fmhy once before rebuilding Watch.")
        owned = owned_desktops(paths, state)
        manual, _ = manual_content(paths, state, owned, [])
        selected = [item for item in state["services"]
                    if paths.applications / f'{PREFIX}{item["id"]}.desktop' in owned]
        atomic_write(paths.portal, render_portal(selected, manual, paths, assets))
    print(f"Watch rebuilt: {len(selected)} FMHY services, {len(manual)} saved services.")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Show current ranked picks without changing the menu")
    parser.add_argument("--render-only", action="store_true", help="Render already saved picks without network access")
    parser.add_argument("--source-file", type=Path, help="Read a saved official Markdown snapshot")
    args = parser.parse_args(argv)
    paths = Paths(Path.home())
    try:
        if args.render_only:
            render_saved(paths)
            return 0
        if not args.dry_run and paths.journal.exists():
            with (paths.state / "refresh.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                recover_transaction(paths, legacy_entries(ASSETS))
        markdown = (args.source_file.read_text(encoding="utf-8") if args.source_file
                    else fetch_bytes(SOURCE_URL, MAX_SOURCE, timeout=30).decode("utf-8"))
        if args.dry_run:
            count, excluded = read_config(paths)
            state = load_manifest(paths)
            owned = owned_desktops(paths, state)
            migrating = [
                item for item in legacy_entries(ASSETS)
                if not state.get("legacy_migrated")
                and (path := paths.applications / item["desktop"]).is_file()
                and not path.is_symlink() and digest(path.read_bytes()) == item["sha256"]
            ]
            _, manual_urls = manual_content(paths, state, owned, migrating)
            selected = select_services(parse_services(markdown), count, excluded, manual_urls)
            print(json.dumps({"count": count, "services": selected}, ensure_ascii=False, indent=2))
        else:
            refresh(paths, markdown)
        return 0
    except Exception as error:
        print(f"FMHY refresh failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
