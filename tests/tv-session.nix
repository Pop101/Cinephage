{ pkgs, modules }:

let
  services = builtins.fromJSON (builtins.readFile ../files/watch/services.json);
  seed = builtins.fromJSON (builtins.readFile ../files/watch/seed/manifest.json);
  initialCount = builtins.length seed.services
    + builtins.length (builtins.filter (app: app.watch && (app.defaultVisible or true)) services);
in pkgs.testers.runNixOSTest {
  name = "cinephage-tv-session";
  enableOCR = true;
  nodes.tv = { lib, ... }: {
    imports = modules;
    virtualisation.memorySize = 3072;
    virtualisation.cores = 2;
    # The clean-home check exercises the shipped menu without contacting a live feed.
    systemd.user.timers.cinephage-fmhy-refresh.wantedBy = lib.mkForce [ ];
  };

  testScript = ''
    from datetime import timedelta
    from shlex import quote

    start_all()
    tv.wait_for_unit("multi-user.target")

    def desktop(command):
        return "su -s /bin/sh cinephage -c " + quote(
            "export XDG_RUNTIME_DIR=/run/user/1000 "
            "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus; " + command
        )

    tv.wait_until_succeeds("test -S /run/user/1000/bus", timeout=timedelta(seconds=100))
    for unit in ["graphical-session.target", "cinephage-captions.service", "cinephage-audio.service"]:
        tv.wait_until_succeeds(desktop("systemctl --user is-active --quiet " + unit), timeout=timedelta(seconds=100))

    assert tv.succeed(desktop("systemctl --user show -p NRestarts --value cinephage-audio.service")).strip() == "0"
    assert tv.succeed(desktop("cinephage-night-audio status")).strip() == "night"

    portal = "/home/cinephage/.local/share/cinephage/watch.html"
    tv.wait_until_succeeds(f"test -s {portal}")
    assert tv.succeed(f"""grep -o 'class="card"' {portal} | wc -l""").strip() == "${toString initialCount}"
    tv.wait_until_succeeds(desktop("busctl --user status org.cinephage.Controls"))
    state = desktop("busctl --user get-property org.cinephage.Controls "
                    "/org/cinephage/Controls org.cinephage.Controls Enabled")
    assert tv.succeed(state).strip() == "b false"
    tv.wait_until_succeeds(desktop("busctl --user status org.kde.biglauncher"))
    tv.wait_until_succeeds(desktop("! systemctl --user is-active --quiet plasma-ksplash.service"))
    tv.wait_for_text("Connect your TV", timeout=timedelta(seconds=90))
    tv.send_key("down")
    tv.send_key("ret")
    tv.wait_for_text("Choose your services", timeout=timedelta(seconds=30))
    tv.send_key("right")
    tv.send_key("ret")
    tv.wait_for_text("Ready to watch", timeout=timedelta(seconds=30))
    tv.send_key("ret")
    tv.wait_until_succeeds("test -s /home/cinephage/.config/cinephage/setup-complete")
    tv.wait_for_text("Your space", timeout=timedelta(seconds=90))
    tv.screenshot("homescreen")

    # Watch is the first saved favorite. Select it with the remote's OK key.
    tv.send_key("ret")
    tv.wait_until_succeeds("pgrep -u cinephage -f 'firefox.*--kiosk'", timeout=timedelta(seconds=60))
    tv.wait_until_succeeds("test -e /home/cinephage/.mozilla/firefox/po478ab7.bigscreen/prefs.js")
    tv.wait_for_text("Netflix", timeout=timedelta(seconds=90))
    tv.screenshot("watch")
  '';
}
