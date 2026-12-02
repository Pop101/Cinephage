{ config, lib, pkgs, ... }:

let
  kde = pkgs.kdePackages;
  bigscreen = kde.plasma-bigscreen.overrideAttrs (old: {
    patches = (old.patches or [ ]) ++ [ ../files/desktop/favorite-order.patch ../files/desktop/open-watch-offer.patch ];
  });
  src = ../files/desktop;
  home = config.users.users.cinephage.home;

  # Reuse the packaged Bigscreen session and plugins. Only its QML and first-run layout differ.
  serviceIds = map (app: app.id + ".desktop")
    (builtins.fromJSON (builtins.readFile ../files/watch/services.json));
  categoryScript = pkgs.writeText "AppCategories.js" (
    builtins.readFile (src + "/AppCategories.js")
    + "\nvar serviceIds = new Set(${builtins.toJSON serviceIds});\n"
  );
  shellData = pkgs.runCommand "cinephage-bigscreen-layout" { nativeBuildInputs = [ pkgs.patch ]; } ''
    cd "$TMPDIR"
    for item in plasmoids/org.kde.bigscreen.homescreen look-and-feel/org.kde.plasma.bigscreen; do
      mkdir -p "$out/$(dirname "$item")"
      cp -rL "${bigscreen}/share/plasma/$item" "$out/$item"
    done
    chmod -R u+w "$out"
    patch --fuzz=0 --directory="$out" -p1 < ${src}/bigscreen.patch
    patch --fuzz=0 --directory="$out" -p1 < ${src}/service-visibility.patch
    patch --fuzz=0 --directory="$out" -p1 < ${src}/global-search.patch
    patch --fuzz=0 --directory="$out" -p1 < ${src}/recent-titles.patch
    patch --fuzz=0 --directory="$out" -p1 < ${src}/last-played.patch
    cp ${src}/{JustWatch.js,JustWatchResults.qml} "$out/plasmoids/org.kde.bigscreen.homescreen/contents/ui/search/"
    cp ${categoryScript} "$out/plasmoids/org.kde.bigscreen.homescreen/contents/ui/launcher/AppCategories.js"
    cp ${src}/{LastPlayed,LocalAddress,RecentTitles}.qml "$out/plasmoids/org.kde.bigscreen.homescreen/contents/ui/launcher/"
    cp ${src}/{HomeCard,ShortcutArt}.qml \
      "$out/plasmoids/org.kde.bigscreen.homescreen/contents/ui/launcher/delegates/"
    cp ${src}/Splash.qml "$out/look-and-feel/org.kde.plasma.bigscreen/contents/splash/Splash.qml"
    cp ${src}/CaptionWindow.qml \
      "$out/plasmoids/org.kde.bigscreen.homescreen/contents/ui/homeoverlay/"
  '';

  mediaLaunchers = pkgs.runCommand "cinephage-media-launchers" { } ''
    mkdir -p "$out/share/applications"
    cp ${src}/applications/*.desktop "$out/share/applications/"
  '';
  localAddress = pkgs.writeShellScriptBin "cinephage-local-address" ''
    exec ${pkgs.python3}/bin/python3 -B ${src}/local-address.py ${pkgs.iproute2}/bin/ip
  '';
  # Upstream's envmanager writes an FHS-only virtual keyboard path into a lower-priority config.
  kwinDefaults = pkgs.writeText "cinephage-kwinrc" ''
    [Wayland]
    InputMethod=/run/current-system/sw/share/applications/org.kde.plasma.keyboard.desktop
  '';
  shortcuts = pkgs.writeText "cinephage-kglobalshortcutsrc" ''
    [plasmashell]
    Toggle Bigscreen Home Screen=Home Page\tMeta+H,Home Page,Toggle Bigscreen Home Screen
    activate application launcher=Meta\tAlt+F1,Meta\tAlt+F1,Activate Application Launcher

    [services][cinephage-night-audio.desktop]
    _launch=Meta+N

    [services][cinephage-watch.desktop]
    _launch=Meta+W

    [services][ytmusic.desktop]
    _launch=Meta+M
  '';
in
{
  fonts.packages = [ pkgs.inter ];
  services.desktopManager.plasma6.enable = true;
  services.displayManager = {
    sddm.enable = true;
    autoLogin = { enable = true; user = "cinephage"; };
    defaultSession = "plasma-bigscreen-wayland";
    sessionPackages = [ bigscreen ];
  };
  environment.systemPackages = [
    bigscreen kde.plasma-keyboard kde.plasma-nano kde.layer-shell-qt kde.plasma5support
    mediaLaunchers localAddress
  ];
  services.udev.packages = [ bigscreen ];
  boot.kernelModules = [ "uinput" ];
  programs.kdeconnect.enable = true;

  # The shell and palette follow the booted generation. Favorites are editable first-login defaults.
  environment.etc."cinephage/bigscreen".source = shellData;
  systemd.user.services.plasma-plasmashell = {
    overrideStrategy = "asDropin";
    serviceConfig.ExecStartPre =
      "-${pkgs.python3}/bin/python3 -B ${src}/remove-old-media-pins.py %h/.config/bigscreen-favs";
  };
  environment.etc."xdg/kdeglobals".source = "${src}/kdeglobals";
  systemd.tmpfiles.rules = [
    "d ${home}/.config 0700 cinephage users -"
    "C ${home}/.config/kwinrc 0600 cinephage users - ${kwinDefaults}"
    "C ${home}/.config/kglobalshortcutsrc 0600 cinephage users - ${shortcuts}"
    "C ${home}/.config/bigscreen-favs 0600 cinephage users - ${src}/bigscreen-favs"
    "d ${home}/.local/share/plasma 0755 cinephage users -"
    "d ${home}/.local/share/plasma/plasmoids 0755 cinephage users -"
    "d ${home}/.local/share/plasma/look-and-feel 0755 cinephage users -"
    "L ${home}/.local/share/plasma/plasmoids/org.kde.bigscreen.homescreen - - - - /etc/cinephage/bigscreen/plasmoids/org.kde.bigscreen.homescreen"
    "L ${home}/.local/share/plasma/look-and-feel/org.kde.plasma.bigscreen - - - - /etc/cinephage/bigscreen/look-and-feel/org.kde.plasma.bigscreen"
  ];

  environment.etc."xdg/plasmarc".text = ''
    [Theme]
    name=breeze-dark
  '';
  environment.etc."xdg/kscreenlockerrc".text = ''
    [Daemon]
    Autolock=false
    LockOnResume=false
    Timeout=0
  '';
  environment.etc."xdg/powerdevilrc".text = lib.concatMapStringsSep "\n" (profile: ''
    [${profile}][Display]
    DimDisplayWhenIdle=false
    TurnOffDisplayWhenIdle=false

    [${profile}][SuspendAndShutdown]
    AutoSuspendAction=0
    LidAction=0
    PowerButtonAction=0
    PowerDownAction=0
  '') [ "AC" "Battery" "LowBattery" ];
  services.logind.settings.Login = {
    IdleAction = "ignore";
    HandleLidSwitch = "ignore";
    HandleLidSwitchExternalPower = "ignore";
    HandleLidSwitchDocked = "ignore";
  };
  systemd.sleep.settings.Sleep = {
    AllowSuspend = false;
    AllowHibernation = false;
    AllowHybridSleep = false;
    AllowSuspendThenHibernate = false;
  };
}
