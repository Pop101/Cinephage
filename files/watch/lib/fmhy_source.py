"""Parse FMHY's movie/TV catalogue into deterministic service families.

This module does no I/O. A family gets one menu tile even when FMHY lists
several mirrors or alternate names. Both official recommendation markers have
equal weight; the original document order breaks ties.
"""

from __future__ import annotations

import hashlib
import html
import ipaddress
import re
import unicodedata
from urllib.parse import unquote, urlsplit, urlunsplit


ELIGIBLE_SECTIONS = frozenset(
    {"stream aggregators", "p-stream forks", "dedicated-server", "multi-server"}
)
_LINK = re.compile(r"(?<!!)\[([^\]\r\n]+)\]\(([^)\r\n]+)\)")
_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_BULLET = re.compile(r"^ {0,3}[*+-]\s+(.+)$")
_CATALOG_START = re.compile(
    r"^(?:(?:🌟|⭐|:star:|:glowing-star:)\ufe0f?\s*)?(?:\*\*)?\["
)
_RECOMMENDED = re.compile(r"^(?:🌟|⭐|:star:|:glowing-star:)")
_SUPPORT = re.compile(
    r"\b(?:discord|telegram|github|status|mirrors?|guide|note|invite|"
    r"clones?|downloader|extension|subreddit)\b", re.I
)
_NON_SERVICE_NAMES = frozenset(
    {"p-stream forks", "streaming cse", "multi-site search", "note", "guide",
     "status", "mirrors", "discord", "telegram", "github", "search"}
)
_NON_SERVICE_HOSTS = frozenset(
    {"fmhy.net", "fmhy.pages.dev", "github.com", "raw.githubusercontent.com",
     "reddit.com", "discord.gg", "discord.com", "t.me", "telegram.me",
     "rentry.co", "rentry.org"}
)


def _has_controls(value: str) -> bool:
    return any(unicodedata.category(char).startswith("C") for char in value)


def _plain(value: str) -> str:
    value = _LINK.sub(lambda match: match.group(1), value)
    value = re.sub(r"<[^>]*>", "", value)
    value = html.unescape(value)
    return re.sub(r"[*_`]", "", value).strip()


def _slug(name: str) -> str:
    folded = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", folded.lower()).strip("-")
    if not slug:
        return "service-" + hashlib.sha256(name.encode()).hexdigest()[:12]
    if len(slug) > 64:
        slug = slug[:51].rstrip("-") + "-" + hashlib.sha256(name.encode()).hexdigest()[:12]
    return slug


def _url_parts(value: str):
    """Validate an ordinary public HTTP(S) URL; never interpret it as code."""
    if not isinstance(value, str) or not value or len(value) > 4096:
        raise ValueError("Invalid service URL")
    if _has_controls(value) or _has_controls(unquote(value)):
        raise ValueError("Control character in service URL")
    if any(char.isspace() or char in "\\<>\"'`" for char in value):
        raise ValueError("Invalid character in service URL")
    try:
        parts = urlsplit(value)
        host = parts.hostname or ""
        port = parts.port
    except ValueError as error:
        raise ValueError("Malformed service URL") from error
    if parts.scheme.lower() not in {"http", "https"} or not host:
        raise ValueError("Service URL must use HTTP(S)")
    if parts.username is not None or parts.password is not None:
        raise ValueError("Credentials are not allowed in service URLs")
    try:
        host = host.encode("idna").decode("ascii").lower().rstrip(".")
    except UnicodeError as error:
        raise ValueError("Invalid service hostname") from error
    if len(host) > 253 or "." not in host:
        raise ValueError("Service URL must have a public hostname")
    if any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
           for label in host.split(".")):
        raise ValueError("Invalid service hostname")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise ValueError("IP addresses are not service hostnames")
    if host.endswith((".local", ".localhost", ".internal", ".test", ".invalid")):
        raise ValueError("Service URL must have a public hostname")
    return parts, host, port


def normalize_url(value: str) -> str:
    """Return a comparison key, treating HTTP/HTTPS and www as equivalent.

    URL paths and queries remain case sensitive. Fragments and trailing slashes
    do not distinguish menu entries. The original validated HTTPS URL is used
    for launching; this key is only for duplicate detection.
    """
    parts, host, port = _url_parts(value)
    if host.startswith("www."):
        host = host[4:]
    netloc = host if port in {None, 80, 443} else f"{host}:{port}"
    return urlunsplit(("https", netloc, parts.path.rstrip("/"), parts.query, ""))


def _service_url(value: str) -> str:
    parts, host, port = _url_parts(html.unescape(value))
    if parts.scheme.lower() != "https":
        raise ValueError("FMHY menu imports require HTTPS")
    if any(host == blocked or host.endswith("." + blocked) for blocked in _NON_SERVICE_HOSTS):
        raise ValueError("Index or support link is not a service")
    netloc = host if port in {None, 443} else f"{host}:{port}"
    return urlunsplit(("https", netloc, parts.path or "/", parts.query, parts.fragment))


def _description(value: str) -> str:
    plain = _plain(value)
    if _has_controls(plain):
        raise ValueError("Control character in description")
    pieces = []
    for piece in re.split(r"\s+/\s+", plain):
        if _SUPPORT.search(piece):
            break
        pieces.append(piece.strip())
    return " / ".join(pieces).strip(" /")[:240]


def parse_services(markdown: str) -> list[dict]:
    """Parse and rank eligible FMHY services; fail closed on a changed source.

    Missing Streaming Sites structure or an empty valid catalogue raises
    ValueError so callers can keep the previous menu rather than clear it.
    """
    if not isinstance(markdown, str):
        raise ValueError("FMHY source must be text")
    root_level = None
    saw_streaming = False
    section = ""
    candidates = []
    in_fence = False

    for line in markdown.split("\n"):
        line = line.removesuffix("\r")
        if re.match(r"^\s*(```|~~~)", line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        heading = _HEADING.match(line)
        if heading:
            level = len(heading.group(1))
            title = re.sub(r"^[^\w]+", "", _plain(heading.group(2))).strip()
            if title.casefold() == "streaming sites":
                root_level = level
                saw_streaming = True
                section = ""
            elif root_level is not None:
                if level <= root_level:
                    root_level = None
                    section = ""
                else:
                    section = title if title.casefold() in ELIGIBLE_SECTIONS else ""
            continue
        if root_level is None or not section:
            continue
        bullet = _BULLET.match(line)
        if not bullet:
            continue
        item = bullet.group(1)
        if not _CATALOG_START.match(item):
            continue
        prefix, separator, suffix = item.partition(" - ")
        # FMHY now lists features without repeating the media type in these sections.
        if not separator:
            continue
        links = list(_LINK.finditer(prefix))
        if not links:
            continue
        name = _plain(links[0].group(1))
        if (not name or len(name) > 160 or _has_controls(name)
                or name.casefold() in _NON_SERVICE_NAMES or name.isdecimal()):
            continue
        try:
            primary = _service_url(links[0].group(2))
            description = _description(suffix)
        except ValueError:
            continue
        mirrors, aliases = [], []
        urls_seen = {normalize_url(primary)}
        for link in links[1:]:
            try:
                mirror = _service_url(link.group(2))
            except ValueError:
                continue
            key = normalize_url(mirror)
            if key not in urls_seen:
                mirrors.append(mirror)
                urls_seen.add(key)
            alias = _plain(link.group(1))
            if (alias and len(alias) <= 160 and not _has_controls(alias)
                    and not alias.isdecimal() and alias.casefold() != "beta"
                    and alias.casefold() not in _NON_SERVICE_NAMES
                    and alias.casefold() != name.casefold() and alias not in aliases):
                aliases.append(alias)
        candidates.append({
            "id": _slug(name), "name": name, "url": primary, "mirrors": mirrors,
            "recommended": bool(_RECOMMENDED.match(item)), "section": section,
            "description": description, "aliases": aliases,
        })

    if not saw_streaming:
        raise ValueError("FMHY source is missing the Streaming Sites section")
    candidates.sort(key=lambda candidate: not candidate["recommended"])
    services, seen_ids, seen_urls = [], set(), set()
    for candidate in candidates:
        keys = {normalize_url(url) for url in [candidate["url"], *candidate["mirrors"]]}
        if candidate["id"] in seen_ids or keys & seen_urls:
            continue
        services.append(candidate)
        seen_ids.add(candidate["id"])
        seen_urls.update(keys)
    if not services:
        raise ValueError("FMHY source contains no valid movie/TV streaming services")
    return services


def select_services(services: list[dict], count: int, excluded: set[str],
                    manual_urls: set[str]) -> list[dict]:
    """Return exactly count ranked families after exclusions and duplicates.

    Exclusions match either primary or alternative names, case insensitively,
    and accept the corresponding slug. A manual tile for any family mirror
    protects that entire family from being duplicated by the importer.
    """
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        raise ValueError("Service count must be a non-negative integer")
    if count == 0:
        return []
    excluded_keys = {_slug(value.strip()) for value in excluded if value.strip()}
    occupied_urls = set()
    for url in manual_urls:
        try:
            occupied_urls.add(normalize_url(url))
        except ValueError:
            # Existing menu items may legitimately use a non-web launcher.
            continue
    selected, selected_ids = [], set()
    for service in services:
        names = [service["id"], service["name"], *service.get("aliases", [])]
        if any(_slug(name) in excluded_keys for name in names):
            continue
        keys = {normalize_url(url) for url in [service["url"], *service.get("mirrors", [])]}
        if service["id"] in selected_ids or keys & occupied_urls:
            continue
        selected.append(service)
        selected_ids.add(service["id"])
        occupied_urls.update(keys)
        if len(selected) == count:
            return selected
    raise ValueError(f"Only {len(selected)} eligible FMHY services remain; {count} requested")
