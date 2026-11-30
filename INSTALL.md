# Install and recovery

## Flash options

`python3 scripts/build-image.py /path/to/living-room.img` sets the output path. The default build excludes SSH keys and saved networks, including local provisioning files. For a personal image, add `--personalize`. This mode accepts one public key per line in `hosts/cinephage/authorized-keys`. The file is ignored by Git. Cinephage generates its own SSH host keys at boot.

Ethernet and Wi-Fi both use DHCP. Choose Wi-Fi on the TV during setup, or preconfigure it when the personalized builder asks. Credentials go into your local image after the Nix build. Personalizing an image requires `guestfish`. Keep personalized images private.

## Find the address

After authorizing your public key, use the address on the Bigscreen home screen with `ssh cinephage@<address>`. On mDNS-capable networks, use `ssh cinephage@cinephage.local`.

## Install onto existing partitions

Boot a NixOS installer. Mount the target root at `/mnt` and the EFI partition at `/mnt/boot`. Activate any swap and copy the configured checkout to `/mnt/etc/nixos`. Include `authorized-keys` only for a personal installation.

```sh
export NIX_CONFIG='experimental-features = nix-command flakes'
nixos-generate-config --root /mnt --show-hardware-config \
  > /mnt/etc/nixos/hosts/cinephage/hardware-configuration.nix
nixos-install --no-root-passwd --flake path:/mnt/etc/nixos#cinephage
nixos-enter --root /mnt -c 'passwd cinephage'
```

Remove the installer and boot. Join Wi-Fi in Plasma or with `nmcli --ask device wifi connect 'YOUR_SSID'`.

## Updates and recovery

On a flashed public box, open **Updates & Recovery** in Apps. Choose **Check for updates**, select the commit shown, then **Restart now** when you're ready. The box builds the public `main` commit you checked with its pinned `flake.lock`. Downloads, sign-ins and network settings stay on disk.

**Restore previous generation** works offline. Select it and restart. If an update is staged, **Restore running generation** makes the version you're using the default again. If the desktop won't start, hold Space as the box powers on and pick an older NixOS generation. Open Updates & Recovery there to make that generation the default. If that desktop predates the updater, run `sudo nixos-rebuild boot --store-path "$(readlink -f /run/booted-system)"`. The boot menu keeps up to five generations.

**Factory reset** clears the Cinephage home, user packages, saved Wi-Fi, Bluetooth pairings, SSH access keys and SSH host keys. You can cancel until the next restart. First-time setup runs again on the installed OS. System-wide packages and system logs stay on disk. For secure disposal, sanitize the drive separately.

### Boxes flashed before Updates & Recovery

Run this once as an administrator on the **public flashed image**. The first command preserves SSH access on older personalized public images.

```sh
if [ -f /etc/ssh/authorized_keys.d/cinephage ]; then
  sudo install -D -m 0644 /etc/ssh/authorized_keys.d/cinephage /var/lib/cinephage-keys/cinephage
fi
sudo nixos-rebuild boot --flake github:Pop101/Cinephage/main#cinephage-image
sudo systemctl reboot
```

If the box has no sudo password, boot a NixOS installer, mount its root and EFI partitions at `/mnt` and `/mnt/boot`, then run `nixos-enter --root /mnt -c 'passwd cinephage'`. Boot the box and run the commands above. A legacy generation with a built-in access key can restore that key at boot. For resale, reflash a clean public image if the reset screen reports one.

### Manual installs

Update your checkout in `/etc/nixos`, keeping its local hardware configuration. Run `sudo nixos-rebuild boot --flake path:/etc/nixos#cinephage` and restart. To go back, run `sudo nixos-rebuild boot --rollback` and restart.

## Personal state

- Quit Firefox on both systems before restoring `~/.mozilla/firefox/po478ab7.bigscreen/` as `cinephage`. It contains private browsing data.
- Choose audio output in Plasma and pair remotes through KDE Connect or Bluetooth.
- Downloads expire after 30 days without access.

## Development

The regular build target is `nixosConfigurations.cinephage.config.system.build.toplevel`. The `checks.x86_64-linux.tv-session` VM check captures the Bigscreen home and Watch screens.
