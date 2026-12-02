"""Local return links for media playback and catalog title pages."""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import xml.etree.ElementTree as ET
from urllib.parse import parse_qsl, unquote, urlsplit, urlunsplit

from fmhy_refresh import atomic_write

SECOND = 1_000_000
LIMIT = 24
MEDIA = {".mkv", ".mp4", ".m4v", ".webm", ".avi", ".mov", ".mpg", ".mpeg", ".ts", ".ogv",
         ".wmv", ".m2ts", ".mp3", ".m4a", ".ogg", ".opus", ".flac", ".wav", ".aac"}
TITLE_ROUTE = re.compile(r"/(?:watch(?:-movie|-tv)?|movies?|films?|tv|series|shows?|episodes?|titles?|videos?|shorts|anime|details?|play)/[^/?#]+", re.I)
# Without a catalog match, use media-specific routes. Shared routes such as
# /details/ and /play/ can refer to ordinary websites or games.
MEDIA_ROUTE = re.compile(r"/(?:movies?|watch(?:-movie|-tv)?|episodes?|shorts|films?|anime)/[^/?#]+", re.I)
GENERIC = re.compile(r"^/(?:browse|home|profiles?|discover|catalog)(?:/|$)", re.I)
SECRET = re.compile(r"token|password|signature|credential|secret|^sig$|^auth$|^code$|^api[_-]?key$|^x-amz-", re.I)


def display_title(title, source):
    if not isinstance(title, str):
        return ""
    title = " ".join(title.split())
    title = re.sub(r"\s+[|–—-]\s+(?:Watch on )?" + re.escape(source) + r"$", "", title, flags=re.I)
    if title.casefold() in {source.casefold(), "loading", "loading...", "just a moment...", "sign in"}:
        return ""
    return title[:240]


def target_url(raw):
    if not isinstance(raw, str) or len(raw) > 4096 or any(ord(c) < 32 for c in raw) or "\\" in raw:
        return ""
    try:
        url = urlsplit(raw)
        if url.scheme == "file" and url.netloc in ("", "localhost"):
            path = Path(unquote(url.path))
            return path.as_uri() if path.is_absolute() and path.suffix.lower() in MEDIA else ""
        if url.scheme not in ("http", "https") or not url.hostname or url.username is not None:
            return ""
        if url.port == 0:
            return ""
        # Hash routers carry real episode IDs. OAuth redirects can carry secrets there too.
        params = re.split(r"[?&#;]", url.query + "#" + url.fragment)
        if any(SECRET.search(unquote(part.split("=", 1)[0])) for part in params if "=" in part):
            return ""
        query = "&".join(pair for pair in url.query.split("&")
                         if not unquote(pair.split("=", 1)[0]).lower().startswith(("utm_", "fbclid", "gclid")))
        if re.search(r"(?:^|/)(?:search|login|signin|account|oauth)(?:/|$)", url.path, re.I):
            return ""
        if GENERIC.match(url.path) or re.fullmatch(r"/?(?:[a-z]{2}(?:-[A-Za-z]{2})?/?)?", url.path):
            # A home-page preview has no return address. Some single-page apps
            # do publish an item ID in the query or route in the fragment.
            ids = {"v", "id", "itemid", "videoid", "episode", "tmdb", "imdb", "jbv"}
            if not (TITLE_ROUTE.search(url.fragment) or
                    any(k.lower() in ids and v for k, v in parse_qsl(query))):
                return ""
        return urlunsplit((url.scheme, url.netloc.lower(), url.path, query, url.fragment))
    except ValueError:
        return ""


def hostname(url):
    return (urlsplit(url).hostname or "").removeprefix("www.")


def services(paths):
    src = Path(__file__).resolve().parents[1]
    manual = json.loads((src / "services.json").read_text())
    try:
        dynamic = json.loads(paths.manifest.read_text())["services"]
    except (OSError, ValueError, KeyError):
        dynamic = json.loads((src / "seed/manifest.json").read_text())["services"]
    return {hostname(link): row["name"] for row in manual + dynamic
            for link in [row["url"], *row.get("mirrors", [])]}


def title_page(url, known_provider):
    parts = urlsplit(url)
    route = parts.path + "#" + parts.fragment
    pattern = TITLE_ROUTE if known_provider else MEDIA_ROUTE
    if pattern.search(route):
        return True
    return parts.path.rstrip("/") == "/watch" and bool(dict(parse_qsl(parts.query)).get("v"))


def recent_visits(profile, providers):
    db = profile / "places.sqlite"
    if not db.is_file():
        return []
    rows = []
    with sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=0.1) as connection:
        for raw, title, seen in connection.execute(
            "SELECT url, title, last_visit_date FROM moz_places WHERE last_visit_date IS NOT NULL "
            "ORDER BY last_visit_date DESC LIMIT 160"
        ):
            url = target_url(raw)
            if not url or not title:
                continue
            host = hostname(url)
            if host and title_page(url, host in providers):
                rows.append((url, title, providers.get(host, host), seen))
    return rows


def recent_files(bookmarks):
    # KIO and GTK also report local media opened by apps without MPRIS.
    try:
        document = ET.parse(bookmarks)
    except (OSError, ET.ParseError):
        return []
    entries = []
    for item in document.iterfind("bookmark"):
        url = target_url(item.get("href"))
        if not url.startswith("file:") or item.find(".//{*}private") is not None:
            continue
        date = max(item.get("visited", ""), item.get("modified", ""))
        try:
            seen = int(datetime.fromisoformat(date.replace("Z", "+00:00")).timestamp() * 1_000_000)
        except (ValueError, OverflowError, OSError):
            continue
        title = item.findtext("title") or Path(unquote(urlsplit(url).path)).stem
        entries.append((url, title, "Local media", seen))
    return entries


def valid_progress(position, duration):
    return type(position) is int and type(duration) is int and 0 < position < duration < 2**63


def same_duration(first, second):
    # Media backends can round differently on reopen. A trailer or preroll
    # at the same page URL must not replace or receive the episode bookmark.
    return (type(second) is int and 0 < second < 2**63 and
            abs(first - second) <= min(10 * SECOND, max(SECOND, first // 100)))


def outlasts_clip(position, duration, previous_duration):
    # A preroll can be the first checkpoint on an episode page. Once a
    # longer track plays beyond that entire clip it can take its place.
    return duration > previous_duration and position > previous_duration


def player_art(raw):
    if not isinstance(raw, str) or len(raw) > 2048:
        return ""
    try:
        url = urlsplit(raw)
        host = url.hostname or ""
        trusted = host == "image.tmdb.org" or host.endswith((".ytimg.com", ".nflximg.net", ".nflximg.com"))
        if url.scheme == "https" and trusted and url.username is None and url.port in (443, None):
            return urlunsplit(("https", host, url.path, "", ""))
    except ValueError:
        pass
    return ""


def timestamp(position):
    minutes, seconds = divmod(position // SECOND, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"


class History:
    def __init__(self, home):
        self.file = home / ".local/share/cinephage/recent-titles.json"
        self.rows = []
        try:
            rows = json.loads(self.file.read_text())
            if isinstance(rows, list):
                self.merge([(r["url"], r["title"], r["source"], r["seen"])
                            for r in rows if isinstance(r, dict) and r.keys() >= {"url", "title", "source", "seen"}],
                           persist=False)
                saved = {r["url"]: r for r in rows if isinstance(r, dict) and isinstance(r.get("url"), str)}
                for row in self.rows:
                    previous = saved.get(row["url"], {})
                    if type(previous.get("played")) is int and previous["played"] > 0:
                        row["played"] = previous["played"]
                        row["art"] = player_art(previous.get("art"))
                    progress = previous.get("progress")
                    if isinstance(progress, dict) and valid_progress(progress.get("position"), progress.get("duration")):
                        row["progress"] = {"position": progress["position"], "duration": progress["duration"]}
                        # Older versions only proved playback by saving a position.
                        row.setdefault("played", row["seen"])
        except (OSError, ValueError):
            pass

    def merge(self, entries, persist=True, *, played=False, art=""):
        by_url = {r["url"]: r for r in self.rows}
        for raw, title, source, seen in entries:
            url = target_url(raw)
            source = str(source)[:100]
            title = display_title(title, source)
            if not url or not title or not isinstance(seen, int):
                continue
            old = by_url.get(url, {})
            if old.get("seen", 0) > seen and not played:
                continue
            patch = {"played": seen, "art": art or old.get("art", "")} if played else {}
            if old.get("played"):
                title = old["title"] if not played else title
            by_url[url] = dict(old, url=url, title=title, source=source, **patch,
                               seen=max(seen, old.get("seen", 0)), id=hashlib.sha256(url.encode()).hexdigest())
        rows = sorted(by_url.values(), key=lambda row: row["seen"], reverse=True)
        latest = max(rows, key=lambda row: row.get("played", 0), default={})
        keep = rows[:LIMIT]
        if latest.get("played") and latest not in keep:
            keep[-1] = latest
        return self.replace(keep, persist)

    def replace(self, rows, persist=True):
        if rows == self.rows:
            return False
        if persist:
            atomic_write(self.file, json.dumps(rows, ensure_ascii=False).encode(), mode=0o600)
        self.rows = rows
        return True

    def checkpoint(self, url, position, duration, *, exact=False):
        row = next((r for r in self.rows if r["url"] == url), None)
        if row is None or not (type(duration) is int and type(position) is int and 0 < position <= duration < 2**63):
            return False
        old = row.get("progress")
        if old and not same_duration(old["duration"], duration) and not outlasts_clip(position, duration, old["duration"]):
            return False
        updated = row.copy()
        if duration - position <= min(duration // 20, 5 * SECOND):
            updated.pop("progress", None)
        elif not exact and old and abs(position - old["position"]) < 4 * SECOND:
            return False
        else:
            updated["progress"] = {"position": position, "duration": duration}
        return self.replace([updated if item is row else item for item in self.rows])

    def hero(self):
        row = max(self.rows, key=lambda item: item.get("played", 0), default={})
        if not row.get("played"):
            return {}
        return dict(id=row["id"], title=row["title"], source=row["source"], art=row.get("art", ""),
                    resume=timestamp(row["progress"]["position"]) if "progress" in row else "")

    def cards(self):
        return json.dumps([dict(id=r["id"], title=r["title"], source=r["source"],
                                resume=timestamp(r["progress"]["position"]) if "progress" in r else "")
                           for r in self.rows])
