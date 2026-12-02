import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "files/watch/lib"))
from fmhy_refresh import Paths
from title_history import History, LIMIT, SECOND, recent_files, recent_visits, services, target_url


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
        self.assertEqual(History(self.home).hero()["title"], "Episode 2")

    def test_bookmark_survives_rewind_places_refresh_and_restart(self):
        history = History(self.home)
        episode = "https://mirror.example/#/watch/show?episode=2"
        history.merge([(episode, "Episode 2", "FMHY mirror", 1)])
        history = History(self.home)  # An existing installation with URL-only history.
        self.assertEqual(json.loads(history.cards())[0]["resume"], "")
        self.assertTrue(history.checkpoint(episode, 3930 * SECOND, 7200 * SECOND))
        self.assertEqual(json.loads(history.cards())[0]["resume"], "1:05:30")
        self.assertFalse(history.checkpoint(episode, 3931 * SECOND, 7200 * SECOND))
        self.assertTrue(history.checkpoint(episode, 3928 * SECOND, 7200 * SECOND, exact=True))
        history.merge([(episode, "Updated episode title", "FMHY mirror", 2)])
        history = History(self.home)
        self.assertEqual(history.rows[0]["progress"]["position"], 3928 * SECOND)
        self.assertFalse(history.checkpoint(episode, 10 * SECOND, 30 * SECOND))
        self.assertTrue(history.checkpoint(episode, 7199 * SECOND, 7200 * SECOND))
        self.assertNotIn("progress", History(self.home).rows[0])

    def test_episode_can_replace_a_preroll_saved_on_first_visit(self):
        history = History(self.home)
        url = "https://mirror.example/watch/7"
        history.merge([(url, "Episode 7", "FMHY mirror", 1)])
        history.checkpoint(url, 3 * SECOND, 6 * SECOND)
        self.assertTrue(history.checkpoint(url, 15 * SECOND, 3600 * SECOND))
        self.assertEqual(history.rows[0]["progress"]["duration"], 3600 * SECOND)

    def test_seek_waits_for_the_matching_episode_and_duration(self):
        from recent_titles_service import PREFIX, ResumeRequest, Shelf

        shelf = Shelf.__new__(Shelf)
        shelf.history = History(self.home)
        shelf.publish = Mock()
        url = "https://mirror.example/watch/show?ep=7"
        next_url = url.replace("ep=7", "ep=8")
        shelf.history.merge([(url, "Episode 7", "FMHY mirror", 1)])
        shelf.history.checkpoint(url, 1450 * SECOND, 3000 * SECOND)
        shelf.pending = ResumeRequest(url, 1450 * SECOND, 3000 * SECOND, float("inf"))
        player = Mock()

        def report(link=url, duration=3000, position=0, seekable=True, status="Playing"):
            meta = {"xesam:url": link, "mpris:trackid": "/track/1", "mpris:length": duration * SECOND}
            player.get_cached_property.return_value.unpack.return_value = meta
            shelf.position(PREFIX + "firefox.instance1", player, {
                "Metadata": meta, "PlaybackStatus": status, "Position": position * SECOND, "CanSeek": seekable
            }, exact=True)

        report(next_url)
        report(duration=30, position=8)
        report(duration=0)
        report(seekable=False)
        report(status="Stopped")
        player.call.assert_not_called()
        report(status="Paused")
        report()
        player.call.assert_called_once()
        method, args, *_ = player.call.call_args.args
        self.assertEqual((method, args.unpack()), ("SetPosition", ("/track/1", 1450 * SECOND)))
        self.assertEqual(History(self.home).rows[0]["progress"]["position"], 1450 * SECOND)
        report(position=1451)
        self.assertIsNone(shelf.pending)
        report(position=528, status="Paused")
        self.assertEqual(History(self.home).rows[0]["progress"]["position"], 528 * SECOND)

    def test_local_resume_passes_time_and_original_filename_to_mpv(self):
        from recent_titles_service import Shelf

        shelf = Shelf.__new__(Shelf)
        shelf.history = History(self.home)
        shelf.remember = shelf.history.merge
        shelf.launch_epoch = 0
        file = self.home / "An Episode.mkv"
        file.touch()
        url = file.as_uri()
        shelf.history.merge([(url, "An Episode", "Local media", 1)])
        shelf.history.checkpoint(url, 125 * SECOND, 2000 * SECOND)
        args, invocation = Mock(), Mock()
        args.unpack.return_value = (shelf.history.rows[0]["id"],)
        with patch("recent_titles_service.subprocess.run") as run:
            shelf.handle(None, None, None, None, "Open", args, invocation)
        self.assertEqual(run.call_args.args[0][-3:], ["--start=125.000000", "--", str(file)])
        invocation.return_value.assert_called_once()
        self.assertIsNone(shelf.pending)

    def test_hero_follows_playback_across_visits_and_restart(self):
        history = History(self.home)
        episode = "https://tv.test/watch/7"
        art = "https://image.tmdb.org/t/p/w500/cover.jpg"
        history.merge([(episode, "Night Train — Episode 7", "TV", 1)], played=True, art=art)
        history.checkpoint(episode, 13 * SECOND, 120 * SECOND)
        history.merge([(episode, "Generic player title", "TV", 2)] +
                      [(f"https://tv.test/watch/{n}", f"Other title {n}", "TV", 3 + n)
                       for n in range(10, 10 + LIMIT)])
        hero = History(self.home).hero()
        self.assertEqual(hero["title"], "Night Train — Episode 7")
        self.assertEqual(hero["resume"], "0:13")
        self.assertEqual(hero["art"], art)
        history.merge([("https://tv.test/films/2", "Next film", "TV", 1000)], played=True)
        self.assertEqual(History(self.home).hero()["title"], "Next film")

    def test_poster_lookup_uses_series_name_and_rejects_ambiguous_matches(self):
        from poster_art import lookup_poster

        art = "https://posters.movieposterdb.com/s_poster.jpg?k=mpdb_pk_fixture"
        credit = "https://movieposterdb.com/night-train-tt1234567"
        result = {"status": "matched", "score": 0.95,
                  "movie": {"url": credit, "primary_poster": {"url": art}}}
        with patch("poster_art.http.client.HTTPSConnection") as client:
            connection = client.return_value
            response = connection.getresponse.return_value
            response.status = 200
            response.read.return_value = json.dumps({"data": [result]}).encode()
            self.assertEqual(lookup_poster("Night Train — S01E07", "mpdb_pk_fixture"), (art, credit))
            _, path, payload, headers = connection.request.call_args.args
            self.assertEqual(path, "/api/embed/v1/resolve?source=cinephage")
            self.assertEqual(json.loads(payload)["items"], [{"q": "Night Train"}])
            self.assertEqual(headers["Authorization"], "Bearer mpdb_pk_fixture")
            result["status"] = "ambiguous"
            response.read.return_value = json.dumps({"data": [result]}).encode()
            self.assertEqual(lookup_poster("Night Train", "mpdb_pk_fixture"), ("", ""))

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
