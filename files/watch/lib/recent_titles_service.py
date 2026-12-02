"""Publish the Bigscreen title shelf on the local user's session bus."""
from dataclasses import dataclass
import json
from threading import Thread
from pathlib import Path
import shutil
import sqlite3
import subprocess
import time
from urllib.parse import unquote, urlsplit

from gi.repository import Gio, GLib
from fmhy_refresh import Paths
from poster_art import lookup_poster, poster_key
from title_history import (SECOND, History, hostname, outlasts_clip, player_art, recent_files, recent_visits,
                           same_duration, services, target_url)

NAME = "org.cinephage.RecentTitles"
PATH = "/org/cinephage/RecentTitles"
PLAYER = "org.mpris.MediaPlayer2.Player"
PLAYER_PATH = "/org/mpris/MediaPlayer2"
PREFIX = "org.mpris.MediaPlayer2."
XML = f"""<node><interface name="{NAME}">
  <property name="Cards" type="s" access="read"/>
  <property name="Hero" type="s" access="read"/>
  <method name="RememberOffer"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/></method>
  <method name="Open"><arg name="id" type="s" direction="in"/></method>
</interface></node>"""


@dataclass
class ResumeRequest:
    url: str
    position: int
    duration: int
    expires: float
    next_seek: float = 0
    attempts: int = 0


class Shelf:
    def __init__(self, bus, home):
        self.bus = bus
        self.history = History(home)
        self.poster_key_file = home / ".config/cinephage/movieposterdb-key"
        self.poster_results = {}
        self.poster_loading = False
        self.paths = Paths(home)
        self.profile = home / ".mozilla/firefox/po478ab7.bigscreen"
        self.providers = services(self.paths)
        self.bookmarks = home / ".local/share/recently-used.xbel"
        self.bookmark_time = None
        self.players = {}
        self.active = {}
        self.reads = {}
        self.pending = None
        self.launch_epoch = 0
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
        self.fetch_poster()
        GLib.timeout_add_seconds(20, self.visits)
        GLib.timeout_add_seconds(2, self.poll_positions)

    def property(self, connection, sender, path, interface, prop):
        return self.snapshot()[prop]

    def snapshot(self):
        hero = self.history.hero()
        if hero:
            art, credit = self.poster_results.get(hero["title"], ("", ""))
            if art:
                hero.update(art=art, credit=credit)
        return {"Cards": GLib.Variant("s", self.history.cards()),
                "Hero": GLib.Variant("s", json.dumps(hero))}

    def remember(self, entries, **metadata):
        before = self.snapshot()
        if self.history.merge(entries, **metadata):
            self.publish(before)
            self.fetch_poster()

    def publish(self, before):
        changed = {name: value for name, value in self.snapshot().items() if before[name] != value}
        if changed:
            self.bus.emit_signal(None, PATH, "org.freedesktop.DBus.Properties", "PropertiesChanged",
                                 GLib.Variant("(sa{sv}as)", (NAME, changed, [])))

    def fetch_poster(self):
        hero = self.history.hero()
        title = hero.get("title")
        if not title or title in self.poster_results or self.poster_loading:
            return
        key = poster_key(self.poster_key_file)
        if not key:
            return
        self.poster_loading = True

        def finished(result):
            before = self.snapshot()
            if len(self.poster_results) >= 24:
                self.poster_results.pop(next(iter(self.poster_results)))
            self.poster_results[title] = result
            self.poster_loading = False
            self.publish(before)
            self.fetch_poster()
            return False

        Thread(target=lambda: GLib.idle_add(finished, lookup_poster(title, key)), daemon=True).start()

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
            proxy.connect("g-properties-changed", lambda *_: self.changed(name, proxy))
            proxy.connect("g-signal", lambda _, sender, signal, args:
                          self.sample(name, proxy, exact=True) if signal == "Seeked" else None)
            self.changed(name, proxy)

        Gio.DBusProxy.new(self.bus, Gio.DBusProxyFlags.DO_NOT_AUTO_START | Gio.DBusProxyFlags.GET_INVALIDATED_PROPERTIES,
                          None, name, PLAYER_PATH, PLAYER, None, ready)

    def changed(self, name, proxy):
        was_playing = name in self.active
        self.playing(name, proxy)
        if name in self.active or was_playing or self.pending:
            self.sample(name, proxy, exact=was_playing and name not in self.active)

    def poll_positions(self):
        if self.pending and time.monotonic() >= self.pending.expires:
            self.pending = None
        for name, proxy in self.players.items():
            if isinstance(proxy, Gio.DBusProxy) and (name in self.active or self.pending):
                self.sample(name, proxy)
        return True

    def sample(self, name, proxy, *, exact=False):
        # Position does not emit PropertiesChanged as playback advances. Read the
        # live position and its track metadata together, outside the UI thread.
        owner = proxy.get_name_owner()
        if self.players.get(name) is not proxy or not owner:
            return
        if proxy in self.reads:
            self.reads[proxy] |= exact
            return
        self.reads[proxy] = False
        epoch = self.launch_epoch

        def received(bus, result):
            again = self.reads.pop(proxy)
            try:
                props, = bus.call_finish(result).unpack()
            except GLib.Error:
                return
            if self.players.get(name) is not proxy:
                return
            if epoch == self.launch_epoch:
                self.position(name, proxy, props, exact=exact)
            if again:
                self.sample(name, proxy, exact=True)

        self.bus.call(owner, PLAYER_PATH, "org.freedesktop.DBus.Properties", "GetAll",
                      GLib.Variant("(s)", (PLAYER,)), GLib.VariantType.new("(a{sv})"),
                      Gio.DBusCallFlags.NO_AUTO_START, 1500, None, received)

    def position(self, name, proxy, props, *, exact):
        meta = props.get("Metadata", {})
        url = target_url(meta.get("xesam:url"))
        cached = proxy.get_cached_property("Metadata")
        if not url or not cached or url != target_url(cached.unpack().get("xesam:url")):
            return
        duration = meta.get("mpris:length", 0)
        position = props.get("Position")
        if (not props.get("CanSeek") or props.get("PlaybackStatus") not in ("Playing", "Paused")
                or type(position) is not int or type(duration) is not int or not 0 < duration < 2**63
                or not 0 <= position <= duration):
            return
        request = self.pending
        if request and request.url == url:
            if not name.startswith(PREFIX + "firefox"):
                return
            if same_duration(request.duration, duration):
                # Allow playback to advance between the seek and the next poll.
                tolerance = 4 * SECOND if request.attempts else SECOND
                if not request.position - SECOND <= position <= request.position + tolerance:
                    now = time.monotonic()
                    track = meta.get("mpris:trackid")
                    if track and now >= request.next_seek and request.attempts < 3:
                        request.attempts += 1
                        request.next_seek = now + 4
                        proxy.call("SetPosition", GLib.Variant("(ox)", (track, request.position)),
                                   Gio.DBusCallFlags.NO_AUTO_START, 1500, None, None)
                    return  # Keep the bookmark until the player confirms the seek.
            elif not outlasts_clip(position, duration, request.duration):
                return
            self.pending = None
        before = self.snapshot()
        if self.history.checkpoint(url, position, duration, exact=exact):
            self.publish(before)

    def raise_episode(self, url, progress):
        # If the matching episode is already open, return to its tab. Opening a
        # duplicate would give Firefox two players with the same MPRIS track ID.
        for name, proxy in self.players.items():
            if not name.startswith(PREFIX + "firefox") or not isinstance(proxy, Gio.DBusProxy):
                continue
            metadata = proxy.get_cached_property("Metadata")
            status = proxy.get_cached_property("PlaybackStatus")
            meta = metadata.unpack() if metadata else {}
            if (not status or status.unpack() not in ("Playing", "Paused")
                    or target_url(meta.get("xesam:url")) != url
                    or not same_duration(progress["duration"], meta.get("mpris:length", 0))):
                continue
            try:
                self.bus.call_sync(proxy.get_name_owner(), PLAYER_PATH, "org.mpris.MediaPlayer2", "Raise",
                                   None, None, Gio.DBusCallFlags.NO_AUTO_START, 1000, None)
                if status.unpack() == "Paused":
                    proxy.call("Play", None, Gio.DBusCallFlags.NO_AUTO_START, 1500, None, None)
                return True
            except GLib.Error:
                pass
        return False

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
        art = player_art(meta.get("mpris:artUrl"))
        if not title or self.active.get(name) == (url, title, art):
            return
        self.active[name] = (url, title, art)
        self.remember([(url, title, source, time.time_ns() // 1000)], played=True, art=art)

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
            progress = row.get("progress")
            if url.startswith("file:"):
                file = Path(unquote(urlsplit(url).path))
                if not file.is_file():
                    raise ValueError("Reconnect the drive or restore the media file.")
                command = [shutil.which("mpv") or "mpv"]
                if progress:
                    command.append(f"--start={progress['position'] / SECOND:.6f}")
                command.extend(["--", str(file)])
            else:
                command = [shutil.which("cinephage-browser") or "cinephage-browser", url]
                if progress and self.raise_episode(url, progress):
                    command = []
            # Give the player its own user unit, independent of the history service.
            if command:
                subprocess.run(["systemd-run", "--user", "--collect", "--service-type=exec", "--quiet", "--", *command],
                               check=True, timeout=5)
            self.launch_epoch += 1
            self.pending = (ResumeRequest(url, progress["position"], progress["duration"], time.monotonic() + 600)
                            if command and progress and not url.startswith("file:") else None)
            self.remember([(url, row["title"], row["source"], time.time_ns() // 1000)])
            invocation.return_value(GLib.Variant("()", ()))
        except (ValueError, OSError, subprocess.SubprocessError) as error:
            invocation.return_dbus_error(NAME + ".OpenFailed", str(error))


if __name__ == "__main__":
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    shelf = Shelf(bus, Path.home())
    Gio.bus_own_name_on_connection(bus, NAME, Gio.BusNameOwnerFlags.NONE, None, None)
    GLib.MainLoop().run()
