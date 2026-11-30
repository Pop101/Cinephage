{ config, lib, pkgs, ... }:
let
  jobs = [ "check" "install" "rollback" "reset" "cancel-reset" "repair" ];
  units = map (job: "cinephage-${job}.service") jobs;
  service = job: {
    description = "Cinephage maintenance (${job})";
    wantedBy = lib.optional (job == "repair") "multi-user.target";
    after = lib.optionals (job == "repair") [ "local-fs.target" "nix-daemon.socket" ];
    unitConfig = lib.optionalAttrs (job == "repair") {
      ConditionPathExists = "/var/lib/cinephage-maintenance/transaction";
      RequiresMountsFor = "/boot";
    };
    path = [ config.nix.package pkgs.git config.system.build.nixos-rebuild pkgs.systemd ];
    environment = { HOME = "/root"; GIT_TERMINAL_PROMPT = "0"; };
    serviceConfig = {
      Type = "oneshot";
      StateDirectory = "cinephage-maintenance";
      TimeoutStartSec = "infinity";
      ExecStart = "${pkgs.python3}/bin/python3 -I ${../files/watch/lib/maintenance.py} ${job}";
    };
  };
in {
  environment.systemPackages = [ (pkgs.makeDesktopItem {
    name = "cinephage-recovery";
    desktopName = "Updates & Recovery";
    exec = "cinephage-room recovery";
    icon = "system-software-update";
    categories = [ "System" "Settings" ];
  }) ];
  boot.loader.timeout = 5;
  environment.etc."cinephage/boot-history-limit".text = toString config.boot.loader.systemd-boot.configurationLimit;
  services.openssh.authorizedKeysFiles = [ "/var/lib/cinephage-keys/%u" ];
  security.polkit.extraConfig = ''
    polkit.addRule(function(action, subject) {
      if (action.id === "org.freedesktop.systemd1.manage-units" &&
          subject.user === "cinephage" && subject.local && subject.active &&
          action.lookup("verb") === "start" &&
          ${builtins.toJSON units}.indexOf(action.lookup("unit")) >= 0)
        return polkit.Result.YES;
    });
  '';
  systemd.services = lib.listToAttrs (map (job: lib.nameValuePair "cinephage-${job}" (service job)) jobs) // {
    cinephage-clear-user = {
      description = "Clear saved Cinephage user data before first-run setup";
      requiredBy = [ "sysinit.target" "systemd-tmpfiles-setup.service" ];
      after = [ "local-fs.target" ];
      before = [ "sysinit.target" "systemd-tmpfiles-setup.service" ];
      unitConfig = {
        DefaultDependencies = false;
        ConditionPathExists = "/var/lib/cinephage-maintenance/reset-requested";
        OnFailure = "emergency.target";
        OnFailureJobMode = "replace-irreversibly";
        RequiresMountsFor = [ "/home" "/var/lib" "/nix/var" ];
      };
      path = [ pkgs.shadow ];
      serviceConfig = {
        Type = "oneshot";
        ExecStart = "${pkgs.python3}/bin/python3 -I ${../files/recovery/reset.py}";
      };
    };
  };
}
