import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "files/watch/lib"))
from fmhy_refresh import Paths
from title_history import History, LIMIT, recent_files, recent_visits, services, target_url


class TitleHistoryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)

    def test_exact_episode_links_and_unusable_targets(self):
        episode = "https://new.example/#/watch/77?season=1&episode=2"
        self.assertEqual(target_url(episode), episode)
        self.assertEqual(target_url("https://new.example/watch?v=7&utm_source=ref"), "https://new.example/watch?v=7")
        for url in ("data:text/plain,title", "https://user:pw@tv.test/1", "file:///tmp/run.desktop",
                    "https://tv.test/", "https://tv.test/search?q=show",
                    "https://tv.test/title/5#access_token=secret", "https://tv.test/stream?X-Amz-Signature=x",
                    "https://tv.test/#/watch/7?sig=secret"):
            self.assertFalse(target_url(url), url)
        self.assertEqual(target_url("file:///media/TV/Episode%202.mkv"), "file:///media/TV/Episode%202.mkv")

    def test_catalog_and_refreshed_mirror_history(self):
        paths = Paths(self.home)
        paths.manifest.parent.mkdir(parents=True)
        paths.manifest.write_text(json.dumps({"services": [
            {"name": "New FMHY", "url": "https://new.example", "mirrors": ["https://mirror.example"]}
        ]}))
        with sqlite3.connect(self.home / "places.sqlite") as db:
            db.execute("CREATE TABLE moz_places(url,title,last_visit_date)")
            db.executemany("INSERT INTO moz_places VALUES(?,?,?)", [
                ("https://mirror.example/watch-tv/show-7?ep=2", "Episode Two", 100),
                ("https://www.netflix.com/watch/123", "Another Show", 200),
                ("https://mirror.example/search?q=2", "Search", 300),
                ("https://elsewhere.example/news/page", "Unrelated browsing", 400),
                ("https://elsewhere.example/watch/7", "Independent Film", 500),
            ])
        entries = recent_visits(self.home, services(paths))
        self.assertEqual([(e[1], e[2]) for e in entries], [("Independent Film", "elsewhere.example"), ("Another Show", "Netflix"), ("Episode Two", "New FMHY")])

    def test_player_switches_episode_without_restarting(self):
        from unittest.mock import Mock
        from gi.repository import GLib
        from recent_titles_service import Shelf

        shelf = Shelf.__new__(Shelf)
        player = Mock()
        shelf.players = {"fixture": player}
        shelf.active = {}
        shelf.providers = {}
        shelf.history = History(self.home)
        shelf.remember = shelf.history.merge
        def report(state, episode):
            props = {"PlaybackStatus": GLib.Variant("s", state), "Metadata": GLib.Variant("a{sv}", {
                "xesam:title": GLib.Variant("s", f"Episode {episode}"),
                "xesam:url": GLib.Variant("s", f"https://unlisted.example/screens/{episode}")})}
            player.get_cached_property.side_effect = props.get
            shelf.playing("fixture", player)
        report("Paused", 1)
        self.assertFalse(shelf.history.rows)
        report("Playing", 1)
        report("Playing", 2)
        self.assertEqual([r["title"] for r in shelf.history.rows], ["Episode 2", "Episode 1"])

    def test_a_generic_provider_label_does_not_become_a_title(self):
        history = History(self.home)
        url = "https://7movies.ac/tv/5920"
        history.merge([(url, "7Movies", "7Movies", 1)])
        self.assertFalse(history.rows)
        history.merge([(url, "The Mentalist (2008) — Watch on 7Movies", "7Movies", 1)])
        self.assertEqual(history.rows[0]["title"], "The Mentalist (2008)")

    def test_desktop_file_history_is_limited_to_public_media_entries(self):
        xbel = self.home / "recently-used.xbel"
        xbel.write_text("""<xbel xmlns:b="http://www.freedesktop.org/standards/desktop-bookmarks">
        <bookmark href="file:///media/A%20Movie.mkv" modified="2026-11-30T12:00:00Z"/>
        <bookmark href="file:///media/personal.mp4" modified="2026-11-30T12:00:00Z"><info><metadata><b:private/></metadata></info></bookmark>
        <bookmark href="file:///media/notes.pdf" modified="2026-11-30T12:00:00Z"/>
        </xbel>""")
        entries = recent_files(xbel)
        self.assertEqual([e[:3] for e in entries], [("file:///media/A%20Movie.mkv", "A Movie", "Local media")])

    def test_rewatch_reorders_without_merging_episodes_or_providers(self):
        history = History(self.home)
        items = [(f"https://tv.test/watch/{i}", f"Episode {i}", "TV", i + 1) for i in range(LIMIT + 2)]
        history.merge(items)
        url = items[2][0]
        history.merge([(url, "Updated title", "TV", 90), ("https://other.test/watch/2", "Updated title", "Other", 80)])
        self.assertFalse(history.merge(items))
        reload = History(self.home)
        self.assertEqual(reload.rows, history.rows)
        self.assertEqual(len(reload.rows), LIMIT)
        self.assertEqual([r["source"] for r in reload.rows[:2]], ["TV", "Other"])
        self.assertEqual(json.loads(reload.cards())[0]["title"], "Updated title")
        self.assertEqual(reload.file.stat().st_mode & 0o777, 0o600)


if __name__ == "__main__":
    unittest.main()
