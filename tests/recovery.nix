{ pkgs }:
pkgs.testers.runNixOSTest {
  name = "cinephage-recovery";
  nodes.box = { ... }: {
    imports = [ ../modules/recovery.nix ];
    users.users.cinephage.isNormalUser = true;
    boot.loader.systemd-boot.configurationLimit = 5;
    services.openssh.enable = true;
    systemd.tmpfiles.rules = [ "d /home/cinephage/.config 0700 cinephage users -" ];
  };
  testScript = ''
    box.start()
    box.wait_for_unit("multi-user.target")
    # A direct-boot VM shares its immutable system with the host. Give the
    # disposable guest its own generation links just like the flashed box.
    box.succeed("mkdir -p /nix/var/nix/profiles; cd /nix/var/nix/profiles; "
                "ln -sfn \"$(readlink -f /run/booted-system)\" system-1-link; ln -sfn system-1-link system")
    marker = "/var/lib/cinephage-maintenance/reset-requested"
    data = "/home/cinephage/.config/test-login"
    box.succeed(f"touch {data} && systemctl start cinephage-reset && test -f {marker} && test -f {data}")
    box.succeed(f"systemctl start cinephage-cancel-reset && test ! -e {marker} && test -f {data}")
    box.succeed("mkdir -p /var/lib/cinephage-keys /etc/NetworkManager/system-connections; "
                "touch /var/lib/cinephage-keys/cinephage /etc/NetworkManager/system-connections/test-wifi")
    box.succeed("systemctl start cinephage-reset; systemctl start cinephage-clear-user")
    box.succeed(f"test -e {data} && test -e {marker}")
    original_key = box.succeed("cat /etc/ssh/ssh_host_ed25519_key.pub")
    box.shutdown()
    box.start()
    box.wait_for_unit("multi-user.target")
    box.succeed(f"test ! -e {data} && test ! -e {marker} && test -d /home/cinephage/.config")
    box.succeed("test ! -e /var/lib/cinephage-keys/cinephage && test ! -e /etc/NetworkManager/system-connections/test-wifi")
    assert original_key != box.succeed("cat /etc/ssh/ssh_host_ed25519_key.pub")
  '';
}
