"""A clean install must have a usable Watch menu before the first weekly download."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

SOURCE = Path(__file__).resolve().parent
sys.path.insert(0, str(SOURCE / "lib"))
from fmhy_refresh import Paths, load_manifest, owned_desktops, read_cards, refresh, render_saved
from catalog import BY_ID, FMHY_GROUP, MASK, preferences_file
from initialize import initialize
from service_icons import install_icons


class OfflineWatchTest(unittest.TestCase):
    def test_first_login_and_later_logins(self):
        with TemporaryDirectory() as temporary:
            paths = Paths(Path(temporary))
            icons = Path(temporary) / "icons"
            install_icons(SOURCE, icons)
            initialize(paths, SOURCE, icons)
            cards = read_cards(paths)
            manual = [card["name"] for card in cards if not card["managed"]]
            expected = json.loads((SOURCE / "services.json").read_text())
            self.assertEqual(manual, [app["name"] for app in expected if app["watch"] and app.get("defaultVisible", True)])
            state = load_manifest(paths)
            self.assertEqual(len(owned_desktops(paths, state)), state["count"])
            for card in cards:
                self.assertTrue(Path(card["icon"].removeprefix("file://")).is_file())
            first = paths.portal.read_bytes()
            render_saved(paths)
            self.assertEqual(paths.portal.read_bytes(), first)

            paths.config.parent.mkdir(exist_ok=True)
            paths.config.write_text("[FMHY]\nCount=1\n")
            source = "## Streaming Sites\n### Stream Aggregators\n- [Example](https://example.com) - Movies / TV\n"

            def cached_icon(service, destination, paths):
                destination.write_bytes((SOURCE / "seed/icons/7movies.png").read_bytes())

            refresh(paths, source, icon_preparer=cached_icon, update_cache=False)
            updated = paths.portal.read_bytes()
            self.assertNotEqual(first, updated)
            initialize(paths, SOURCE, icons)
            self.assertEqual(paths.portal.read_bytes(), updated)
            self.assertEqual(len(owned_desktops(paths, load_manifest(paths))), 1)

    def test_visibility_survives_refresh_and_empty_library(self):
        with TemporaryDirectory() as temporary:
            paths = Paths(Path(temporary))
            icons = Path(temporary) / "icons"
            install_icons(SOURCE, icons)
            initialize(paths, SOURCE, icons)
            chosen = {key: False for key in BY_ID}
            chosen[FMHY_GROUP] = False
            initialize(paths, SOURCE, icons, chosen)
            self.assertEqual(read_cards(paths), [])
            self.assertEqual((paths.applications / "netflix.desktop").read_bytes(), MASK)
            self.assertIn(b"Hidden=true", (paths.applications / "cinephage-fmhy-7movies.desktop").read_bytes())
            render_saved(paths)
            self.assertEqual(read_cards(paths), [])
            paths.config.write_text("[FMHY]\nCount=2\n")

            def icon(service, destination, paths):
                destination.write_bytes((SOURCE / "seed/icons/7movies.png").read_bytes())

            feed = ("## Streaming Sites\n### Stream Aggregators\n"
                    "- [Example](https://example.com) - Movies / TV\n"
                    "- [Another](https://another.example) - Movies / TV\n")
            refresh(paths, feed, icon_preparer=icon, update_cache=False)
            launchers = [paths.applications / f"cinephage-fmhy-{key}.desktop" for key in ("example", "another")]
            self.assertEqual(read_cards(paths), [])
            for launcher in launchers:
                self.assertIn(b"Hidden=true", launcher.read_bytes())

            # Old individual overrides cannot hide part of the collection.
            preferences_file(paths).write_text(json.dumps({**chosen, "weekly/example": False}))
            initialize(paths, SOURCE, icons, {"netflix": True, FMHY_GROUP: True})
            self.assertEqual([card["name"] for card in read_cards(paths)], ["Example", "Another", "Netflix"])
            self.assertFalse((paths.applications / "netflix.desktop").exists())
            for launcher in launchers:
                self.assertIn(b"Hidden=false", launcher.read_bytes())

            refresh(paths, feed.replace("Another", "Rotated").replace("another.example", "rotated.example"),
                    icon_preparer=icon, update_cache=False)
            self.assertEqual([card["name"] for card in read_cards(paths)], ["Example", "Rotated", "Netflix"])
            self.assertIn(b"Hidden=false", launchers[0].read_bytes())
            self.assertIn(b"Hidden=false", (paths.applications / "cinephage-fmhy-rotated.desktop").read_bytes())


if __name__ == "__main__":
    unittest.main()
