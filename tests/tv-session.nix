{ pkgs, modules, readmeScreenshots ? false }:

let
  services = builtins.fromJSON (builtins.readFile ../files/watch/services.json);
  seed = builtins.fromJSON (builtins.readFile ../files/watch/seed/manifest.json);
  initialCount = builtins.length seed.services
    + builtins.length (builtins.filter (app: app.watch && (app.defaultVisible or true)) services);
in pkgs.testers.runNixOSTest {
  name = if readmeScreenshots then "cinephage-readme-screenshots" else "cinephage-tv-session";
  enableOCR = true;
  nodes.tv = { lib, ... }: {
    imports = modules;
    virtualisation.memorySize = if readmeScreenshots then 4096 else 3072;
    virtualisation.cores = 4;
    # Give the Wayland compositor a widescreen DRM output in headless QEMU.
    virtualisation.qemu.options = [ "-device virtio-vga,xres=1600,yres=900" ];
    environment.sessionVariables.QT_QUICK_BACKEND = "software";
    # The clean-home check exercises the shipped menu without contacting a live feed.
    systemd.user.timers.cinephage-fmhy-refresh.wantedBy = lib.mkForce [ ];
  };

  testScript = ''
    from datetime import timedelta
    import json
    import os
    from shlex import quote

    # The OCR driver already compares several frames in parallel.
    os.environ["OMP_THREAD_LIMIT"] = "1"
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
    ${pkgs.lib.optionalString readmeScreenshots ''
      history = "/home/cinephage/.local/share/cinephage/recent-titles.json"
      example = [{"url": "file:///home/cinephage/The%20Night%20Train.mkv",
                  "title": "The Night Train", "source": "Local media", "seen": 1, "played": 1,
                  "progress": {"position": 1394000000, "duration": 5400000000}}]
      tv.succeed(desktop(f"printf %s {quote(json.dumps(example))} > {history} && "
                         "systemctl --user restart cinephage-recent-titles.service"))
    ''}
    tv.wait_for_text("Connect your TV", timeout=timedelta(seconds=90))
    tv.send_key("down")
    tv.send_key("ret")
    tv.wait_for_text("Choose your services", timeout=timedelta(seconds=30))
    tv.screenshot("services")
    tv.send_key("right")
    tv.send_key("ret")
    tv.wait_for_text("Ready to watch", timeout=timedelta(seconds=30))
    tv.send_key("ret")
    tv.wait_until_succeeds("test -s /home/cinephage/.config/cinephage/setup-complete")
    tv.send_key("meta_l-h")
    tv.wait_for_text("${if readmeScreenshots then "The Night Train" else "Your space"}",
                     timeout=timedelta(seconds=90))
    home_text = tv.get_screen_text()
    assert "Live Captions" not in home_text and "Audio Modes" not in home_text
    tv.screenshot("homescreen")
    ${pkgs.lib.optionalString readmeScreenshots ''
      tv.send_key("down")
      tv.wait_for_text("Your space", timeout=timedelta(seconds=60))
    ''}

    # Watch is the first saved favorite. Select it with the remote's OK key.
    tv.send_key("ret")
    tv.wait_until_succeeds("pgrep -u cinephage -f 'firefox.*--kiosk'", timeout=timedelta(seconds=60))
    tv.wait_until_succeeds("test -e /home/cinephage/.mozilla/firefox/po478ab7.bigscreen/prefs.js")
    ${if readmeScreenshots then ''
      # Render the initialized kiosk page in Firefox at the guest display size.
      # Headless capture also works with virtual GPUs without a WebRender framebuffer.
      tv.succeed(desktop("mkdir -p /tmp/readme-firefox && firefox-esr --headless --no-remote "
                         "--profile /tmp/readme-firefox --window-size 1600,900 "
                         f"--screenshot /tmp/watch.png file://{portal}"))
      tv.copy_from_machine("/tmp/watch.png")
    '' else ''
      tv.wait_for_text("Netflix", timeout=timedelta(seconds=90))
      tv.screenshot("watch")
    ''}

    tv.succeed(desktop("systemd-run --user --collect plasma-bigscreen-settings"))
    tv.wait_for_text("Audio & Captions", timeout=timedelta(seconds=90))
    # Audio Devices is first in Settings. The new panel is directly below it.
    tv.send_key("down")
    tv.send_key("ret")
    tv.wait_for_text("Caption width", timeout=timedelta(seconds=90))
    tv.send_key("right")
    tv.send_key("ret")
    tv.wait_until_succeeds(f"test $( {state} | cut -d' ' -f2 ) = true",
                           timeout=timedelta(seconds=30))
    tv.send_key("ret")
    tv.wait_until_succeeds(f"test $( {state} | cut -d' ' -f2 ) = false",
                           timeout=timedelta(seconds=30))
  '';
}
