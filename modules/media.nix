{ lib, pkgs, ... }:

let
  files = ../files/media;
  # This is the native x86_64 wheel used on the N5100. It includes libvosk.
  vosk = pkgs.python3Packages.buildPythonPackage {
    pname = "vosk";
    version = "0.3.45";
    format = "wheel";
    src = pkgs.fetchurl {
      url = "https://files.pythonhosted.org/packages/fc/ca/83398cfcd557360a3d7b2d732aee1c5f6999f68618d1645f38d53e14c9ff/vosk-0.3.45-py3-none-manylinux_2_12_x86_64.manylinux2010_x86_64.whl";
      hash = "sha256-JeAlCTxDmdcnj1Q1aO2MxUYKw6S/SMI2c6zh4l0mYZ8=";
    };
    nativeBuildInputs = [ pkgs.autoPatchelfHook ];
    buildInputs = [ pkgs.stdenv.cc.cc.lib ];
    dependencies = with pkgs.python3Packages; [ cffi requests srt tqdm websockets ];
    pythonImportsCheck = [ "vosk" ];
  };
  python = pkgs.python3.withPackages (ps: [ ps.pygobject3 vosk ]);
  archive = pkgs.fetchurl {
    url = "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip";
    hash = "sha256-MPJiQsTrRJ+UjkLLMC3XpobLKaNCOoNn+Z/0F4CUJJg=";
  };
  model = pkgs.runCommand "vosk-model-small-en-us-0.15" { nativeBuildInputs = [ pkgs.unzip ]; } ''
    unzip -q ${archive}
    mv vosk-model-small-en-us-0.15 "$out"
  '';
  audio = pkgs.writeShellScriptBin "cinephage-night-audio" ''
    export PATH="${lib.makeBinPath [ pkgs.easyeffects pkgs.systemd pkgs.coreutils pkgs.glib ]}:$PATH"
    ${builtins.readFile (files + "/cinephage-night-audio")}
  '';
  subtitles = pkgs.writeShellScriptBin "cinephage-subtitles" ''
    export PATH="${lib.makeBinPath [ pkgs.systemd ]}:$PATH"
    ${builtins.readFile (files + "/cinephage-subtitles")}
  '';
  effects = pkgs.writeShellScriptBin "cinephage-easyeffects" ''
    exec ${lib.getExe pkgs.easyeffects} "$@"
  '';
in
{
  services.pipewire = {
    enable = true;
    alsa.enable = true;
    pulse.enable = true;
  };
  security.rtkit.enable = true;
  environment.systemPackages = [ audio subtitles effects ];

  systemd.user.services.cinephage-audio = {
    description = "Living-room audio presets";
    partOf = [ "graphical-session.target" ];
    wantedBy = [ "xdg-desktop-autostart.target" ];
    wants = [ "pipewire.service" "wireplumber.service" "xdg-desktop-portal.service" ];
    # Qt needs both Wayland and the desktop portal, even in service mode.
    # The portal itself can only start once graphical-session.target is active.
    after = [ "graphical-session.target" "xdg-desktop-portal.service" "pipewire.service" "wireplumber.service" ];
    unitConfig.ConditionUser = "cinephage";
    path = [ pkgs.coreutils pkgs.easyeffects ];
    preStart = ''
      dest="''${XDG_DATA_HOME:-$HOME/.local/share}/easyeffects/output"
      mkdir -p "$dest"
      # EasyEffects permits editing these presets. Seed them for a fresh user.
      for preset in "Night Listening" "Pure Music"; do
        case "$preset" in
          "Night Listening") source=${files}/night.json ;;
          "Pure Music") source=${files}/pure.json ;;
        esac
        if [ ! -e "$dest/$preset.json" ]; then
          install -m 0644 "$source" "$dest/$preset.json"
        fi
      done
    '';
    serviceConfig = {
      ExecStart = "${lib.getExe pkgs.easyeffects} --service-mode --hide-window";
      Restart = "on-failure";
      RestartSec = 3;
    };
    postStart = ''
      # Wait until the primary instance is ready to receive preset commands.
      for attempt in $(seq 1 100); do
        [ -S "$XDG_RUNTIME_DIR/EasyEffectsServer" ] && break
        sleep 0.1
      done
      [ -S "$XDG_RUNTIME_DIR/EasyEffectsServer" ] || exit 1
      current=$(easyeffects --last-loaded-preset output)
      case "$current" in
        ""|None) easyeffects --load-preset "Night Listening" ;;
      esac
    '';
  };

  systemd.user.services.cinephage-captions = {
    description = "Bigscreen live captions and sidebar controls";
    partOf = [ "graphical-session.target" ];
    wantedBy = [ "xdg-desktop-autostart.target" ];
    after = [ "graphical-session.target" "dbus.socket" "cinephage-audio.service" ];
    unitConfig.ConditionUser = "cinephage";
    path = [ audio pkgs.pulseaudio pkgs.systemd ];
    environment = {
      CINEPHAGE_VOSK_MODEL = "${model}";
      GI_TYPELIB_PATH = "${lib.getLib pkgs.glib}/lib/girepository-1.0";
      OPENBLAS_NUM_THREADS = "1";
    };
    serviceConfig = {
      ExecStart = "${python}/bin/python ${files}/captions_service.py";
      Restart = "on-failure";
      RestartSec = 2;
      NoNewPrivileges = true;
      RestrictAddressFamilies = [ "AF_UNIX" ];
      KillMode = "control-group";
      TimeoutStopSec = 4;
    };
  };
}
