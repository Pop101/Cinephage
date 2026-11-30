#!/usr/bin/env python3
"""Headless local-caption control service. The entire UI lives in Bigscreen QML.

There are no GTK windows, file-subtitle parsers, playback clocks or HTTP APIs.
Speech is read from the installed worker into an ephemeral D-Bus Text property.
Only caption-window size is saved. Recognition always starts OFF after login.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time

from gi.repository import Gio, GLib

HOME = Path.home()
NAME = "org.cinephage.Controls"
PATH = "/org/cinephage/Controls"
CONFIG = HOME / ".config/cinephage/captions.json"
WORKER = Path(__file__).with_name("worker.py")
MODEL = Path(os.environ["CINEPHAGE_VOSK_MODEL"])
AUDIO = "cinephage-night-audio"
TYPES = {"Enabled": "b", "WindowSize": "i", "Text": "s", "Status": "s", "AudioMode": "s", "Busy": "b"}
XML = f"""<node><interface name="{NAME}">
  <method name="SetEnabled"><arg name="enabled" type="b" direction="in"/></method>
  <method name="SetWindowSize"><arg name="percent" type="i" direction="in"/></method>
  <method name="SetAudioMode"><arg name="mode" type="s" direction="in"/></method>
  <method name="RefreshAudio"/>
  <method name="FindSrt"/>
  <method name="GetState"><arg name="state" type="a{{sv}}" direction="out"/></method>
  <property name="Enabled" type="b" access="read"/>
  <property name="WindowSize" type="i" access="read"/>
  <property name="Text" type="s" access="read"/>
  <property name="Status" type="s" access="read"/>
  <property name="AudioMode" type="s" access="read"/>
  <property name="Busy" type="b" access="read"/>
</interface></node>"""


class Controls:
    def __init__(self):
        size = 60
        try:
            size = max(30, min(90, int(json.loads(CONFIG.read_text()).get("window_size", 60))))
        except (OSError, ValueError, TypeError):
            pass
        self.state = dict(Enabled=False, WindowSize=size, Text="", Status="Off", AudioMode="unknown", Busy=False)
        self.proc = None
        self.generation = 0
        self.text_deadline = 0.0
        self.closed = False
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        info = Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0]
        self.registration = self.bus.register_object(PATH, info, self.call, self.get_property, None)
        self.owner = Gio.bus_own_name_on_connection(self.bus, NAME, Gio.BusNameOwnerFlags.NONE, None, None)
        self.refresh_audio()
        GLib.timeout_add(200, self.expire_text)

    def values(self):
        return {k: GLib.Variant(TYPES[k], v) for k, v in self.state.items()}

    def publish(self, **changes):
        changes = {k: v for k, v in changes.items() if self.state[k] != v}
        if not changes:
            return
        self.state.update(changes)
        self.bus.emit_signal(None, PATH, "org.freedesktop.DBus.Properties", "PropertiesChanged",
                             GLib.Variant("(sa{sv}as)", (NAME, {k: GLib.Variant(TYPES[k], v) for k, v in changes.items()}, [])))

    def get_property(self, _bus, _sender, _path, _iface, name):
        return GLib.Variant(TYPES[name], self.state[name])

    def call(self, _bus, _sender, _path, _iface, method, args, invocation):
        try:
            values = args.unpack()
            if method == "GetState":
                invocation.return_value(GLib.Variant("(a{sv})", (self.values(),)))
                return
            if method == "SetEnabled":
                self.set_enabled(values[0])
            elif method == "SetWindowSize":
                size = int(values[0])
                if not 30 <= size <= 90:
                    raise ValueError("Caption window size must be 30–90 percent")
                CONFIG.parent.mkdir(parents=True, exist_ok=True)
                tmp = CONFIG.with_suffix(".tmp")
                tmp.write_text(json.dumps({"window_size": size}) + "\n")
                os.chmod(tmp, 0o600)
                os.replace(tmp, CONFIG)
                self.publish(WindowSize=size)
            elif method == "SetAudioMode":
                mode = values[0]
                if mode not in ("off", "night", "pure"):
                    raise ValueError("Unknown audio mode")
                if self.state["Busy"]:
                    raise ValueError("Audio change already in progress")
                self.audio_job(mode)
            elif method == "RefreshAudio":
                self.refresh_audio()
            elif method == "FindSrt":
                # Launch through the user manager so Firefox does not inherit
                # the recognizer's network restriction or process lifetime.
                subprocess.run(["systemd-run", "--user", "--quiet", "--collect", "--no-block",
                                "/run/current-system/sw/bin/cinephage-browser", "https://www.opensubtitles.com/"],
                               check=True, capture_output=True, timeout=5)
            else:
                raise ValueError("Unknown method")
            invocation.return_value(GLib.Variant("()", ()))
        except Exception as exc:
            invocation.return_dbus_error(NAME + ".Error", str(exc))

    def set_enabled(self, enabled):
        if bool(enabled) == self.state["Enabled"]:
            return
        self.generation += 1
        generation = self.generation
        if not enabled:
            self.stop_worker()
            self.publish(Enabled=False, Text="", Status="Off")
            return
        if not MODEL.is_dir():
            raise RuntimeError("Local speech model is unavailable")
        # All child processes share one group so OFF also kills audio capture.
        self.proc = subprocess.Popen([sys.executable, str(WORKER)], stdin=subprocess.DEVNULL,
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     text=True, bufsize=1, start_new_session=True)
        self.publish(Enabled=True, Text="", Status="Starting local recognizer…")
        threading.Thread(target=self.read_worker, args=(self.proc, generation), daemon=True).start()

    def stop_worker(self):
        proc, self.proc = self.proc, None
        if proc is None:
            return
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        def reap():
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()
        threading.Thread(target=reap, daemon=True).start()

    def read_worker(self, proc, generation):
        try:
            for line in proc.stdout:
                try:
                    event = json.loads(line)
                    if isinstance(event, dict):
                        GLib.idle_add(self.worker_event, proc, generation, event)
                except ValueError:
                    pass
        finally:
            proc.stdout.close()
            code = proc.wait()
            GLib.idle_add(self.worker_exit, proc, generation, code)

    def worker_event(self, proc, generation, event):
        if self.closed or proc is not self.proc or generation != self.generation:
            return False
        kind, text = event.get("type"), str(event.get("text", ""))
        if kind in ("partial", "final"):
            # Bound displayed text. No transcript is persisted or printed.
            text = " ".join(text.split())
            if len(text) > 240:
                text = text[-240:].split(" ", 1)[-1]
            if text:
                self.text_deadline = time.monotonic() + (4.0 if kind == "final" else 5.0)
                self.publish(Text=text)
        elif kind in ("ready", "model"):
            self.publish(Status="Listening · English · on-device")
        elif kind == "status":
            self.publish(Status=text)
        elif kind == "error":
            self.set_enabled(False)
            self.publish(Status="Recognition error: " + text)
        return False

    def worker_exit(self, proc, generation, code):
        if not self.closed and proc is self.proc and generation == self.generation:
            self.proc = None
            self.publish(Enabled=False, Text="", Status=f"Recognizer stopped ({code}); toggle to retry")
        return False

    def expire_text(self):
        if self.state["Text"] and time.monotonic() >= self.text_deadline:
            self.publish(Text="")
        return not self.closed

    def refresh_audio(self):
        if not self.state["Busy"]:
            self.audio_job(None)

    def audio_job(self, mode):
        self.publish(Busy=True)
        def work():
            error, actual = None, "unknown"
            try:
                if mode:
                    subprocess.run([AUDIO, mode], check=True, capture_output=True, timeout=8,
                                   env=dict(os.environ, CINEPHAGE_AUDIO_QUIET="1"))
                result = subprocess.run([AUDIO, "status"], check=True, capture_output=True, text=True, timeout=5)
                actual = result.stdout.strip()
            except (OSError, subprocess.SubprocessError) as exc:
                error = str(exc)
            GLib.idle_add(self.audio_done, actual, error)
        threading.Thread(target=work, daemon=True).start()

    def audio_done(self, actual, error):
        if not self.closed:
            self.publish(AudioMode=actual, Busy=False)
            if error:
                print("Audio control failed; inspect cinephage-night-audio", flush=True)
        return False

    def close(self):
        self.closed = True
        self.stop_worker()
        Gio.bus_unown_name(self.owner)
        self.bus.unregister_object(self.registration)


def main():
    controls = Controls()
    loop = GLib.MainLoop()
    def stop():
        controls.close()
        loop.quit()
        return False
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, stop)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, stop)
    print("Cinephage controls ready (live captions off)", flush=True)
    loop.run()


if __name__ == "__main__":
    main()
