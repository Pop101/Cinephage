"""MoviePosterDB artwork for the last played title, enabled by a local key."""
import http.client
import json
import re
from urllib.parse import urlsplit


def poster_key(path):
    try:
        key = path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        return ""
    return key if re.fullmatch(r"mpdb_pk_[A-Za-z0-9_-]+", key) else ""


def lookup_poster(title, key):
    # Use the series title when the player includes a season or episode suffix.
    series = re.split(r"\s*(?:[-–—:·]\s*)?(?:S\d{1,2}E\d{1,3}\b|Season \d+\b|Episode \d+\b)",
                      title, maxsplit=1, flags=re.IGNORECASE)[0].strip()
    if not series:
        return "", ""
    connection = http.client.HTTPSConnection("movieposterdb.com", timeout=5)
    try:
        payload = {"items": [{"q": series}], "defaults": {"type": "all", "size": "xl"}}
        connection.request("POST", "/api/embed/v1/resolve?source=cinephage", json.dumps(payload),
                           {"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
        response = connection.getresponse()
        if response.status != 200:
            return "", ""
        match = json.loads(response.read(256_000))["data"][0]
        if match["status"] != "matched" or match["score"] < 0.9:
            return "", ""
        movie = match["movie"]
        art, credit = movie["primary_poster"]["url"], movie["url"]
        image_url, page_url = urlsplit(art), urlsplit(credit)
        if (image_url.scheme == page_url.scheme == "https" and
            image_url.netloc in ("posters.movieposterdb.com", "xl.movieposterdb.com") and
            page_url.netloc == "movieposterdb.com"):
            return art, credit
    except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError, IndexError, AttributeError):
        pass
    finally:
        connection.close()
    return "", ""
