{ config, lib, pkgs, ... }:
let
  src = ../files/watch;
  services = builtins.fromJSON (builtins.readFile (src + "/services.json"));
  extensions = builtins.fromJSON (builtins.readFile (src + "/extensions.json"));
  home = config.users.users.cinephage.home;
  systemBin = "/run/current-system/sw/bin";
  systemShare = "/run/current-system/sw/share";
  iconDir = "icons/hicolor/256x256/apps";

  # Declarative launchers keep the desktop IDs referenced by Bigscreen's favorites and shortcuts.
  launchers = map (app: pkgs.makeDesktopItem {
    name = app.id;
    desktopName = app.name;
    comment = app.description;
    exec = "${home}/.local/bin/cinephage-browser ${app.url}";
    icon = "cinephage-favicon-${app.id}";
    categories = [ "AudioVideo" "Player" ] ++ (app.categories or [ "Video" "TV" ]);
    keywords = [ "stream" "media" ] ++ map lib.toLower (app.categories or [ "Video" "TV" ]);
    startupNotify = false;
  }) services;
  assets = pkgs.runCommand "cinephage-watch-assets" { } ''
    ${pkgs.python3}/bin/python3 -B ${src}/test_initialize.py
    mkdir -p "$out/share/${iconDir}" "$out/share/applications"
    ${pkgs.python3}/bin/python3 -B ${src}/service_icons.py "$out/share/${iconDir}"
    ln -s cinephage-favicon-ytmusic.png "$out/share/${iconDir}/streambox-ytmusic.png"
    cp ${src}/desktop/*.desktop "$out/share/applications/"
  '';

  kcm = pkgs.stdenv.mkDerivation {
    pname = "cinephage-bigscreen-settings";
    version = "1.0";
    src = src + "/settings";
    nativeBuildInputs = with pkgs; [ cmake kdePackages.extra-cmake-modules kdePackages.wrapQtAppsHook ];
    buildInputs = with pkgs.kdePackages; [ qtbase qtdeclarative kcoreaddons kcmutils ];
    dontWrapQtApps = true;
    postInstall = ''
      for panel in fmhy media; do
        test -f "$out/${pkgs.qt6.qtbase.qtPluginPrefix}/plasma/kcms/systemsettings/kcm_mediacenter_cinephage_$panel.so"
      done
    '';
  };
  settings = pkgs.writeShellScriptBin "cinephage-settings" ''
    export QT_PLUGIN_PATH="${kcm}/${pkgs.qt6.qtbase.qtPluginPrefix}''${QT_PLUGIN_PATH:+:$QT_PLUGIN_PATH}"
    exec ${systemBin}/plasma-bigscreen-settings "$@"
  '';
  initialize = pkgs.writeShellScript "cinephage-initialize-watch" ''
    exec ${pkgs.python3}/bin/python3 -B ${src}/lib/initialize.py ${src} ${systemShare}/${iconDir}
  '';
  browser = pkgs.writeShellScriptBin "cinephage-browser" ''
    set -eu
    [ "$#" -eq 1 ] || { echo "Usage: cinephage-browser URL" >&2; exit 2; }
    target="$1"
    portal="$HOME/.local/share/cinephage/watch.html"
    case "$target" in
      "file://$portal")
        [ -e "$portal" ] || ${initialize}
        ;;
      http://*|https://*)
        # A shortcut can open before the first-login service has prepared Watch.
        if { [ -e "$portal" ] || ${initialize}; } &&
           link=$(${pkgs.python3}/bin/python3 -B ${src}/lib/watch_launch.py "$target"); then
          target="$link"
        fi
        ;;
    esac
    profile="$HOME/.mozilla/firefox/po478ab7.bigscreen"
    mkdir -p -m 0700 "$profile"
    ${pkgs.python3}/bin/python3 -B ${src}/prime-firefox.py ${lib.getExe config.programs.firefox.finalPackage} "$profile"
    export MOZ_ENABLE_WAYLAND=1
    export MOZ_GMP_PATH="${pkgs.widevine-cdm}/gmp-widevinecdm/system-installed"
    exec ${lib.getExe config.programs.firefox.finalPackage} --profile "$profile" --kiosk --new-window "$target"
  '';
  refresh = pkgs.writeShellScriptBin "cinephage-refresh-fmhy" ''
    export PATH=${lib.makeBinPath [ pkgs.imagemagick pkgs.desktop-file-utils pkgs.kdePackages.kservice ]}:$PATH
    exec ${pkgs.python3}/bin/python3 -B ${src}/lib/fmhy_refresh.py "$@"
  '';
  render = pkgs.writeShellScriptBin "cinephage-update-watch" ''
    exec ${refresh}/bin/cinephage-refresh-fmhy --render-only "$@"
  '';
  historyPython = pkgs.python3.withPackages (ps: [ ps.pygobject3 ]);
  roomPython = pkgs.python3.withPackages (ps: [ ps.pyside6 ]);
  room = pkgs.writeShellScriptBin "cinephage-room" ''
    export PATH="${lib.makeBinPath [ pkgs.flatpak pkgs.kdePackages.discover pkgs.kdePackages.kservice config.nix.package ]}:$PATH"
    export QT_PLUGIN_PATH="${pkgs.qt6.qtwayland}/${pkgs.qt6.qtbase.qtPluginPrefix}''${QT_PLUGIN_PATH:+:$QT_PLUGIN_PATH}"
    exec ${roomPython}/bin/python3 -B ${src}/living-room.py "$@"
  '';
  desktopIds = [ "cinephage-watch" "cinephage-settings" ];
in
{
  # The kiosk uses the pinned, Nix-patched Google CDM shipped for this architecture.
  programs.firefox = {
    enable = true;
    package = pkgs.firefox-esr;
    autoConfigFiles = [ (src + "/firefox.js") ];
    policies.ExtensionSettings = lib.mapAttrs (_: artifact: {
      installation_mode = "force_installed";
      install_url = "file://${pkgs.fetchurl artifact}";
      updates_disabled = true;
    }) extensions;
  };
  environment.sessionVariables.QT_PLUGIN_PATH = [ "${kcm}/${pkgs.qt6.qtbase.qtPluginPrefix}" ];
  environment.systemPackages = launchers ++ [ assets kcm browser settings refresh render room pkgs.kdePackages.discover ];

  services.flatpak.enable = true;
  environment.etc."xdg/autostart/cinephage-setup.desktop".text = ''
    [Desktop Entry]
    Type=Application
    Name=Cinephage Setup
    Exec=${room}/bin/cinephage-room first-run
  '';

  systemd.tmpfiles.rules = [
    "d ${home}/Downloads 0755 cinephage users -"
    "d ${home}/.local 0755 cinephage users -"
    "d ${home}/.local/bin 0755 cinephage users -"
    "d ${home}/.local/share 0755 cinephage users -"
    "d ${home}/.local/share/applications 0755 cinephage users -"
    "d ${home}/.local/share/cinephage 0755 cinephage users -"
    "L+ ${home}/.local/share/cinephage/tv.css - - - - ${src}/tv.css"
  ] ++ map (name: "L+ ${home}/.local/bin/${name} - - - - ${systemBin}/${name}")
    [ "cinephage-browser" "cinephage-settings" "cinephage-refresh-fmhy" "cinephage-update-watch" ]
    ++ map (id: "L ${home}/.local/share/applications/${id}.desktop - - - - ${systemShare}/applications/${id}.desktop") desktopIds;

  systemd.user.services.cinephage-recent-titles = {
    description = "Remember recently viewed titles on this box";
    wantedBy = [ "graphical-session.target" ];
    partOf = [ "graphical-session.target" ];
    unitConfig.ConditionUser = "cinephage";
    path = [ pkgs.systemd (pkgs.mpv.override { scripts = [ pkgs.mpvScripts.mpris ]; }) browser ];
    serviceConfig = {
      Type = "dbus";
      BusName = "org.cinephage.RecentTitles";
      ExecStart = "${historyPython}/bin/python3 -B ${src}/lib/recent_titles_service.py";
      Restart = "on-failure";
      RestartSec = 3;
    };
  };

  systemd.user.services.cinephage-initialize-watch = {
    description = "Prepare the offline Watch library";
    wantedBy = [ "default.target" ];
    unitConfig.ConditionUser = "cinephage";
    serviceConfig = { Type = "oneshot"; ExecStart = initialize; RemainAfterExit = true; };
  };
  systemd.user.services.cinephage-fmhy-refresh = {
    description = "Update weekly FMHY recommendations";
    requires = [ "cinephage-initialize-watch.service" ];
    after = [ "cinephage-initialize-watch.service" ];
    unitConfig.ConditionUser = "cinephage";
    serviceConfig = {
      Type = "oneshot";
      ExecStart = "${refresh}/bin/cinephage-refresh-fmhy";
      TimeoutStartSec = "15min";
      Nice = 10;
      NoNewPrivileges = true;
    };
  };
  systemd.user.timers.cinephage-fmhy-refresh = {
    description = "Refresh FMHY on Sunday mornings";
    wantedBy = [ "timers.target" ];
    unitConfig.ConditionUser = "cinephage";
    timerConfig = {
      OnCalendar = "Sun *-*-* 04:00:00 Etc/UTC";
      RandomizedDelaySec = "15min";
      AccuracySec = "1min";
      Persistent = true;
    };
  };
  systemd.user.services.cinephage-downloads-prune = {
    description = "Prune Downloads files last accessed over 30 days ago";
    unitConfig.ConditionUser = "cinephage";
    serviceConfig = {
      Type = "oneshot";
      ExecStart = "${pkgs.python3}/bin/python3 -B ${src}/clean-downloads.py";
    };
  };
  systemd.user.timers.cinephage-downloads-prune = {
    description = "Prune old downloads daily";
    wantedBy = [ "timers.target" ];
    unitConfig.ConditionUser = "cinephage";
    timerConfig = { OnCalendar = "daily"; Persistent = true; };
  };
}
