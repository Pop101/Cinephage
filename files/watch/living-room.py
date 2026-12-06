"""First-run setup, service selection and TV software for a Bigscreen session."""
from pathlib import Path
import re
import shutil
import subprocess
import sys

from PySide6.QtCore import QEvent, QProcess, QSize, Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QPushButton, QHBoxLayout, QVBoxLayout, QWidget,
)

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from catalog import CATALOG, SOURCE, preferences, visible
from fmhy_refresh import Paths, atomic_write, load_manifest
from initialize import initialize
import maintenance

ICON_ROOT = Path("/run/current-system/sw/share/icons/hicolor/256x256/apps")
NETFLIX_GAMES = "https://www.netflix.com/games"
FEATURED = [
    ("Kodi", "Organize a local movie and TV library", "tv.kodi.Kodi"),
    ("VLC", "Play files and network streams", "org.videolan.VLC"),
    ("Jellyfin Desktop", "Watch from your Jellyfin server", "org.jellyfin.JellyfinDesktop"),
    ("Moonlight", "Stream games from your PC", "com.moonlight_stream.Moonlight"),
]
K = Qt.Key
OK = {K.Key_Return, K.Key_Enter, K.Key_Select}
BACK = {K.Key_Escape, K.Key_Back}


def open_netflix_games():
    chrome = shutil.which("google-chrome-stable") or shutil.which("google-chrome")
    flags = ["--no-first-run", "--new-window", "--start-fullscreen", NETFLIX_GAMES]
    if chrome:
        started, _ = QProcess.startDetached(chrome, flags)
        return started

    # Reuse Chrome installed through Discover as well as from a Nix profile.
    try:
        info = subprocess.run(
            ["flatpak", "info", "com.google.Chrome"], capture_output=True, timeout=3,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    if info.returncode != 0:
        return False
    started, _ = QProcess.startDetached("flatpak", ["run", "com.google.Chrome", *flags])
    return started


class Room(QWidget):
    def __init__(self, mode, paths):
        super().__init__()
        self.mode = mode
        self.paths = paths
        self.marker = paths.config.parent / "cinephage" / "setup-complete"
        self.page = ""
        self.jobs = None
        self.address_timer = QTimer(self)
        self.address_timer.setInterval(3000)
        self.address_timer.timeout.connect(self.update_address)
        self.setWindowTitle({"store": "TV Store", "services": "Manage Services", "recovery": "Updates & Recovery",
                             "netflix-games": "Netflix Games"}.get(mode, "Cinephage Setup"))
        outer = QVBoxLayout(self)
        outer.setContentsMargins(64, 38, 64, 36)
        self.body = QWidget()
        outer.addWidget(self.body)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        outer.addWidget(self.status)
        self.setStyleSheet("""
            QWidget { background: #111010; color: #f5f6f2; font: 22px Inter, sans-serif; }
            QLabel#heading { font-size: 56px; font-weight: bold; }
            QPushButton, QLineEdit { background: #1f1d1c; padding: 12px 18px; border: 2px solid transparent; border-radius: 8px; }
            QListWidget { background: #111010; border: 0; outline: none; }
            QPushButton:focus, QLineEdit:focus { background: #3a2e24; border-color: #f6c177; }
            QListWidget::item { background: #1f1d1c; padding: 10px 15px; border: 2px solid transparent; border-radius: 8px; }
            QListWidget::item:hover { background: #2d2825; }
            QListWidget::item:selected { background: #3a2e24; border-color: #f6c177; color: #f5f6f2; }
        """)
        if mode == "recovery":
            self.maintenance_timer = QTimer(self)
            self.maintenance_timer.timeout.connect(self.update_recovery)
            self.recovery()
            self.maintenance_timer.start(1500)
        elif mode == "store":
            self.store()
        elif mode == "services":
            self.services()
        elif mode == "netflix-games":
            self.netflix_games()
        else:
            self.network()

    def screen(self, page, title, hint):
        self.address_timer.stop()
        self.page = page
        old = self.body
        self.body = QWidget()
        self.layout().replaceWidget(old, self.body)
        old.hide()
        old.deleteLater()
        self.column = QVBoxLayout(self.body)
        self.column.setSpacing(12)
        title_label = QLabel(title)
        title_label.setObjectName("heading")
        self.column.addWidget(title_label)
        caption = QLabel(hint)
        caption.setWordWrap(True)
        caption.setStyleSheet("color: #c1b6ac; font-size: 18px;")
        self.column.addWidget(caption)
        self.status.clear()
        self.listing = None

    def button(self, name, action, layout=None):
        button = QPushButton(name)
        button.clicked.connect(action)
        (layout or self.column).addWidget(button)
        return button

    def listing_widget(self):
        listing = QListWidget()
        listing.setUniformItemSizes(True)
        self.column.addWidget(listing, 1)
        self.listing = listing
        return listing

    def launch(self, program, args):
        started, _ = QProcess.startDetached(program, args)
        if not started:
            self.status.setText(f"Could not open {program}. Try again.")

    def network(self):
        self.screen("network", "Connect your TV", "Plug in Ethernet or choose Wi-Fi. Your router assigns the address. You can finish setup offline.")
        self.address = QLabel("Waiting for a network address")
        self.column.addWidget(self.address)
        self.update_address()
        self.address_timer.start()
        self.column.addStretch()
        self.button("Choose Wi-Fi", lambda: self.launch("plasma-bigscreen-settings", ["-m", "kcm_mediacenter_wifi"])).setFocus()
        self.button("Continue", self.services)

    def update_address(self):
        if self.page != "network" or not self.isEnabled():
            return
        job = QProcess(self)
        def done():
            if self.page == "network":
                address = bytes(job.readAllStandardOutput()).decode().strip()
                self.address.setText(address or "Waiting for a network address")
            job.deleteLater()
        job.finished.connect(done)
        job.errorOccurred.connect(lambda error: job.deleteLater() if error == QProcess.ProcessError.FailedToStart else None)
        job.start("cinephage-local-address", [])

    def services(self):
        self.screen("services", "Choose your services", "OK shows or hides a service. Press Right to reach Save. You can change these choices later in Manage Services.")
        self.choices = preferences(self.paths)
        self.edits = {}
        search = QLineEdit()
        search.setPlaceholderText("Find a service")
        search.setAccessibleName("Find a service")
        self.column.addWidget(search)
        listing = self.listing_widget()
        listing.setSpacing(3)
        listing.setIconSize(QSize(32, 32))

        def filter_services(query):
            for index in range(listing.count()):
                item = listing.item(index)
                item.setHidden(query.casefold() not in item.text().casefold())
            listing.setCurrentItem(next((listing.item(i) for i in range(listing.count())
                                         if not listing.item(i).isHidden()), None))
        search.textChanged.connect(filter_services)
        def option(key, label, icon=None):
            item = QListWidgetItem(listing)
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setText(label)
            if icon:
                item.setIcon(QIcon(str(icon)))
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if visible(key, self.choices) else Qt.CheckState.Unchecked)
        option("weekly", "Weekly picks  ·  Show the rotating collection")
        for pick in load_manifest(self.paths)["services"]:
            option("weekly/" + pick["id"], pick["name"] + "  ·  Weekly picks",
                   self.paths.icons / (pick["id"] + ".png"))
        for app in sorted(CATALOG, key=lambda a: (a["group"], a["name"].casefold())):
            label = app["name"] + "  ·  " + app["group"]
            if app.get("playbackNote"):
                label += "  (" + app["playbackNote"] + ")"
            icon = ICON_ROOT / ("cinephage-favicon-" + app["id"] + ".png")
            option(app["id"], label, icon if icon.is_file() else icon.with_suffix(".svg"))
        listing.itemChanged.connect(lambda item: self.edits.update({
            item.data(Qt.ItemDataRole.UserRole): item.checkState() == Qt.CheckState.Checked}))
        listing.setCurrentRow(0)
        listing.setFocus()
        footer = QHBoxLayout()
        footer.addStretch()
        self.column.addLayout(footer)
        back = self.button("Back", self.back, footer)
        self.save_button = self.button("Save and continue" if self.mode != "services" else "Save",
                                       self.save_services, footer)
        self.setTabOrder(listing, self.save_button)
        self.setTabOrder(self.save_button, back)

    def save_services(self):
        try:
            initialize(self.paths, SOURCE, ICON_ROOT, self.edits)
        except BlockingIOError:
            self.status.setText("The weekly refresh is running. Try Save again in a moment.")
            return
        except (ValueError, OSError) as error:
            self.status.setText(f"Could not save your services. {error}")
            return
        QProcess.startDetached("kbuildsycoca6", [])
        if self.mode == "services":
            self.close()
        else:
            self.screen("finish", "Ready to watch", "Open Watch from Home. Sign in directly with each provider. Open TV Store for more apps, or Manage Services to change your lineup.")
            self.column.addStretch()
            self.button("Finish setup", self.finish).setFocus()
            self.button("Back", self.services)

    def finish(self):
        try:
            atomic_write(self.marker, b"1\n", 0o600)
        except OSError as error:
            self.status.setText(f"Could not finish setup. {error}")
            return
        self.close()

    def store(self):
        self.screen("store", "TV Store", "Choose an app to see its details and install it in Discover.")
        listing = self.listing_widget()
        for name, description, _ in FEATURED:
            listing.addItem(name + "  ·  " + description)
        listing.itemActivated.connect(lambda item: self.discover(FEATURED[listing.row(item)][2]))
        listing.setCurrentRow(0)
        listing.setFocus()
        self.button("Browse all apps in Discover", lambda: self.discover(None))
        self.button("Install a Nix package", self.packages)
        self.button("Back", self.close)

    def run(self, program, args, message, success):
        if self.jobs is not None:
            return
        job = QProcess(self)
        self.jobs = job
        self.body.setEnabled(False)
        self.status.setText(message)
        def done(ok):
            if self.jobs is not job:
                return
            self.jobs = None
            self.body.setEnabled(True)
            if ok:
                self.status.clear()
                success()
            else:
                detail = bytes(job.readAllStandardError()).decode(errors="replace").strip()
                self.status.setText((detail or job.errorString())[-500:])
            job.deleteLater()
        job.errorOccurred.connect(lambda reason: done(False) if reason == QProcess.ProcessError.FailedToStart else None)
        job.finished.connect(lambda code, status: done(code == 0 and status == QProcess.ExitStatus.NormalExit))
        job.start(program, args)

    def recovery(self):
        self.screen("recovery", "Updates & Recovery", "Updates take effect when you restart. Your accounts and Wi-Fi carry over.")
        self.version = QLabel()
        self.column.addWidget(self.version)
        self.check_button = self.button("Check for updates", lambda: self.maintenance_job("check"))
        self.install_button = self.button("Install update", lambda: self.maintenance_job("install"))
        self.rollback_button = self.button("Restore previous version", lambda: self.maintenance_job("rollback"))
        self.repair_button = self.button("Repair interrupted update", lambda: self.maintenance_job("repair"))
        self.restart_button = self.button("Restart now", self.restart)
        self.reset_button = self.button("Factory reset…", self.confirm_reset)
        self.cancel_button = self.button("Cancel scheduled reset", lambda: self.maintenance_job("cancel-reset"))
        self.button("Close", self.close)
        self.column.addStretch()
        self.last_result = None
        self.update_recovery()
        self.check_button.setFocus()

    def update_recovery(self):
        if self.page != "recovery" or self.jobs is not None:
            return
        profile = maintenance.PROFILE
        if not profile.is_symlink():
            self.status.setText("The NixOS system profile is unavailable.")
            return
        selected = maintenance.selected()
        booted = maintenance.BOOTED
        pending = profile.resolve() != booted.resolve()
        target = maintenance.rollback_target()
        offer = maintenance.read("offer")
        reset = maintenance.RESET.exists()
        interrupted = (maintenance.STATE / "transaction").exists()
        busy = maintenance.busy()
        blocked = busy or interrupted
        self.version.setText(f"Running {maintenance.revision(booted)[:10]}  ·  Next boot: generation {selected}")
        self.repair_button.setVisible(interrupted and not busy)
        self.check_button.setEnabled(not (blocked or pending or reset))
        self.install_button.setVisible(bool(offer) and not (pending or reset))
        self.install_button.setText(f"Install {(offer or '')[:10]}")
        self.install_button.setEnabled(not blocked)
        restore = "Restore running" if pending else "Restore previous"
        self.rollback_button.setText(f"{restore} generation {target}" if target else "No previous generation")
        self.rollback_button.setEnabled(bool(target) and not (blocked or reset))
        self.restart_button.setVisible(pending or reset)
        self.restart_button.setEnabled(not blocked)
        self.reset_button.setVisible(not reset)
        self.reset_button.setEnabled(not (blocked or pending))
        self.cancel_button.setVisible(reset)
        self.cancel_button.setEnabled(not busy)
        result = maintenance.last_result()
        if busy:
            self.last_result = None
            self.status.setText("Maintenance is running. You can close this screen.")
        elif self.last_result != result:
            self.last_result = result
            self.status.setText(result)

    def maintenance_job(self, action):
        if self.page != "recovery":
            self.recovery()
        self.last_result = None
        self.run("systemctl", ["start", "cinephage-" + action + ".service"],
                 "Working… You can close this window and come back.", self.update_recovery)

    def restart(self):
        self.run("systemctl", ["reboot"], "Restarting…", self.close)

    def confirm_reset(self):
        self.screen("confirm-reset", "Erase this box’s user data?",
                    "The next restart clears streaming logins, downloads, user apps, Wi-Fi, SSH keys and paired devices. First-time setup will open again.")
        self.button("Keep my data", self.recovery).setFocus()
        self.button("Schedule factory reset", lambda: self.maintenance_job("reset"))
        self.column.addStretch()

    def discover(self, app_id):
        args = ["--application", "appstream://" + app_id] if app_id else []
        self.run("flatpak", ["remote-add", "--user", "--if-not-exists", "flathub",
                             "https://flathub.org/repo/flathub.flatpakrepo"],
                 "Opening the app catalog…", lambda: self.launch("plasma-discover", args))

    def netflix_games(self):
        self.screen("netflix-games", "Netflix Games",
                    "Install Google Chrome to play Netflix Games on this box. You’ll sign in to Netflix in Chrome.")
        self.column.addStretch()
        self.button("Install Chrome", self.install_netflix_browser).setFocus()
        self.button("Back", self.close)

    def install_netflix_browser(self):
        if open_netflix_games():
            self.close()
            return

        def open_games():
            if open_netflix_games():
                self.close()
            else:
                self.status.setText("Chrome was installed but could not open. Sign out and back in, then try again.")

        self.run("env", ["NIXPKGS_ALLOW_UNFREE=1", "nix", "profile", "add", "--impure", "nixpkgs#google-chrome"],
                 "Installing Chrome…", open_games)

    def packages(self):
        self.screen("packages", "Install a Nix package", "Enter a package name from nixpkgs, such as mpv or kdePackages.kdenlive. It installs for this user.")
        self.package = QLineEdit()
        self.package.setAccessibleName("Nix package name")
        self.column.addWidget(self.package)
        self.package.setFocus()
        self.package.returnPressed.connect(self.install_package)
        self.button("Install", self.install_package)
        self.button("Back to store", self.store)
        self.column.addStretch()

    def install_package(self):
        name = self.package.text().strip()
        if not re.fullmatch(r"[A-Za-z0-9_+-]+(?:\.[A-Za-z0-9_+-]+)*", name):
            self.status.setText("Enter a nixpkgs package name.")
            return
        self.run("nix", ["profile", "add", "nixpkgs#" + name], "Installing " + name + "…",
                 lambda: self.status.setText("Installed " + name))

    def back(self):
        if self.jobs is not None:
            return
        if self.page == "confirm-reset":
            self.recovery()
        elif self.page == "packages":
            self.store()
        elif self.page == "services" and self.mode != "services":
            self.network()
        elif self.page == "finish":
            self.services()
        else:
            self.close()

    def eventFilter(self, obj, event):
        if event.type() != QEvent.Type.KeyPress or not self.isActiveWindow():
            return False
        key = event.key()
        if key in BACK:
            self.back()
            return True
        if obj is self.listing and key in OK and self.page == "services":
            item = obj.currentItem()
            if item:
                state = Qt.CheckState
                item.setCheckState(state.Unchecked if item.checkState() == state.Checked else state.Checked)
            return True
        if obj is self.listing and self.page == "store" and key in OK:
            if obj.currentItem():
                self.discover(FEATURED[obj.currentRow()][2])
            return True
        if isinstance(obj, QPushButton) and key in OK:
            obj.click()
            return True
        if key in (K.Key_Left, K.Key_Right) and not isinstance(obj, QLineEdit):
            self.focusNextPrevChild(key == K.Key_Right)
            return True
        if isinstance(obj, (QLineEdit, QPushButton)) and key in (K.Key_Up, K.Key_Down):
            self.focusNextPrevChild(key == K.Key_Down)
            return True
        return False


def main():
    mode = sys.argv[1]
    paths = Paths(Path.home())
    if mode == "first-run" and (paths.config.parent / "cinephage/setup-complete").exists():
        return 0
    app = QApplication(sys.argv[:1])
    if mode == "netflix-games" and open_netflix_games():
        return 0
    if mode in ("first-run", "services") and not paths.portal.is_file():
        initialize(paths, SOURCE, ICON_ROOT)
    window = Room(mode, paths)
    app.installEventFilter(window)
    window.showFullScreen()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
