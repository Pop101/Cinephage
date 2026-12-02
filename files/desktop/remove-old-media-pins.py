"""Remove retired launcher cards from saved Bigscreen favorites before login."""
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
import sys


def migrate(path):
    retired = {"cinephage-subtitles.desktop", "cinephage-audio-modes.desktop"}
    if not path.is_file():
        return
    path = path.resolve()
    original = path.read_bytes()
    sections = re.split(rb"(?=^\[)", original, flags=re.MULTILINE)
    kept = []
    for section in sections:
        if re.match(rb"\[Favs\]\[\d+\]", section):
            key = re.search(rb"^storageId=(?:applications:)?([^\r\n]+)", section, flags=re.MULTILINE)
            if key and key[1].decode(errors="replace") in retired:
                continue
        kept.append(section)
    updated = b"".join(kept)
    if updated != original:
        with NamedTemporaryFile(dir=path.parent, delete=False) as draft:
            draft.write(updated)
        try:
            Path(draft.name).replace(path)
        finally:
            Path(draft.name).unlink(missing_ok=True)


if __name__ == "__main__":
    migrate(Path(sys.argv[1]))
