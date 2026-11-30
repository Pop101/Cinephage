"""Publish the Bigscreen title shelf on the local user's session bus."""
from pathlib import Path
import shutil
import sqlite3
import subprocess
import time
from urllib.parse import unquote, urlsplit

from gi.repository import Gio, GLib
from fmhy_refresh import Paths
from title_history import History, hostname, recent_files, recent_visits, services, target_url

NAME = "org.cinephage.RecentTitles"
PATH = "/org/cinephage/RecentTitles"
PLAYER = "org.mpris.MediaPlayer2.Player"
PLAYER_PATH = "/org/mpris/MediaPlayer2"
PREFIX = "org.mpris.MediaPlayer2."
XML = f"""<node><interface name="{NAME}">
  <property name="Cards" type="s" access="read"/>
  <method name="RememberOffer"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/></method>
  <method name="Open"><arg name="id" type="s" direction="in"/></method>
</interface></node>"""


class Shelf:
    def __init__(self, bus, home):
        self.bus = bus
        self.history = History(home)
        self.paths = Paths(home)
        self.profile = home / ".mozilla/firefox/po478ab7.bigscreen"
        self.providers = services(self.paths)
        self.bookmarks = home / ".local/share/recently-used.xbel"
        self.bookmark_time = None
        self.players = {}
        self.active = {}
        xml = Gio.DBusNodeInfo.new_for_xml(XML)
        bus.register_object(PATH, xml.interfaces[0], self.handle, self.property, None)
        # Subscribe first so a player appearing while enumerating cannot be missed.
        bus.signal_subscribe("org.freedesktop.DBus", "org.freedesktop.DBus", "NameOwnerChanged",
                             "/org/freedesktop/DBus", None, Gio.DBusSignalFlags.NONE, self.owner_changed)
        names, = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                               "ListNames", None, None, Gio.DBusCallFlags.NONE, 3000, None).unpack()
        for name in names:
            if name.startswith(PREFIX):
                self.attach(name)
        self.visits()
        GLib.timeout_add_seconds(20, self.visits)

    def property(self, connection, sender, path, interface, prop):
        return GLib.Variant("s", self.history.cards())

    def remember(self, entries):
        before = self.history.cards()
        if self.history.merge(entries) and self.history.cards() != before:
            self.bus.emit_signal(None, PATH, "org.freedesktop.DBus.Properties", "PropertiesChanged",
                                 GLib.Variant("(sa{sv}as)", (NAME, {"Cards": GLib.Variant("s", self.history.cards())}, [])))

    def visits(self):
        self.providers = services(self.paths)
        try:
            entries = recent_visits(self.profile, self.providers)
        except sqlite3.Error:
            entries = []  # Firefox may be creating or migrating Places.
        try:
            modified = self.bookmarks.stat().st_mtime_ns
        except OSError:
            modified = None
        if modified != self.bookmark_time:
            entries.extend(recent_files(self.bookmarks))
            self.bookmark_time = modified
        self.remember(entries)
        return True

    def owner_changed(self, bus, sender, path, interface, signal, args):
        name, old, new = args.unpack()
        if name.startswith(PREFIX):
            if old:
                self.players.pop(name, None)
                self.active.pop(name, None)
            if new:
                self.attach(name)

    def attach(self, name):
        # Ignore callbacks from an old owner if a player exits or gets replaced.
        token = object()
        self.players[name] = token

        def ready(source, result):
            try:
                proxy = Gio.DBusProxy.new_finish(result)
            except GLib.Error:
                return
            if self.players.get(name) is not token or not proxy.get_name_owner():
                return
            self.players[name] = proxy
            proxy.connect("g-properties-changed", lambda *_: self.playing(name, proxy))
            self.playing(name, proxy)

        Gio.DBusProxy.new(self.bus, Gio.DBusProxyFlags.DO_NOT_AUTO_START | Gio.DBusProxyFlags.GET_INVALIDATED_PROPERTIES,
                          None, name, PLAYER_PATH, PLAYER, None, ready)

    def playing(self, name, proxy):
        if self.players.get(name) is not proxy:
            return
        status = proxy.get_cached_property("PlaybackStatus")
        metadata = proxy.get_cached_property("Metadata")
        if not status or status.unpack() != "Playing" or not metadata:
            self.active.pop(name, None)
            return
        meta = metadata.unpack()
        url = target_url(meta.get("xesam:url"))
        title = meta.get("xesam:title")
        if not url:
            self.active.pop(name, None)
            return
        if url.startswith("file:"):
            file = Path(unquote(urlsplit(url).path))
            title = title or file.stem
            source = "Local media"
        else:
            source = self.providers.get(hostname(url), hostname(url))
        if not title or self.active.get(name) == (url, title):
            return
        self.active[name] = (url, title)
        self.remember([(url, title, source, time.time_ns() // 1000)])

    def handle(self, connection, sender, path, interface, method, args, invocation):
        try:
            if method == "RememberOffer":
                url, title, provider = args.unpack()
                if url.startswith("https://"):
                    self.remember([(url, title, provider, time.time_ns() // 1000)])
                invocation.return_value(GLib.Variant("()", ()))
                return
            key, = args.unpack()
            row = next((r for r in self.history.rows if r["id"] == key), None)
            if not row:
                raise ValueError("This title is no longer in history.")
            url = row["url"]
            if url.startswith("file:"):
                file = Path(unquote(urlsplit(url).path))
                if not file.is_file():
                    raise ValueError("Reconnect the drive or restore the media file.")
                command = [shutil.which("mpv") or "mpv", "--", str(file)]
            else:
                command = [shutil.which("cinephage-browser") or "cinephage-browser", url]
            # Give the player its own user unit, independent of the history service.
            subprocess.run(["systemd-run", "--user", "--collect", "--service-type=exec", "--quiet", "--", *command],
                           check=True, timeout=5)
            self.remember([(url, row["title"], row["source"], time.time_ns() // 1000)])
            invocation.return_value(GLib.Variant("()", ()))
        except (ValueError, OSError, subprocess.SubprocessError) as error:
            invocation.return_dbus_error(NAME + ".OpenFailed", str(error))


if __name__ == "__main__":
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    shelf = Shelf(bus, Path.home())
    Gio.bus_own_name_on_connection(bus, NAME, Gio.BusNameOwnerFlags.NONE, None, None)
    GLib.MainLoop().run()
