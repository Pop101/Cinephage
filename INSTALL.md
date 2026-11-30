# Install and recovery

## Flash options

`python3 scripts/build-image.py /path/to/living-room.img` sets the output path. The default build excludes SSH keys and saved networks, including local provisioning files. For a personal image, add `--personalize`. This mode accepts one public key per line in `hosts/cinephage/authorized-keys`. The file is ignored by Git. Cinephage generates its own SSH host keys at boot.

Ethernet and Wi-Fi both use DHCP. Choose Wi-Fi on the TV during setup, or preconfigure it when the personalized builder asks. Credentials go into your local image after the Nix build. Personal Wi-Fi provisioning requires `guestfish`. Keep personalized images private.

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

## Rebuild

Copy the checkout to `/etc/nixos`. Use `sudo nixos-rebuild switch --flake path:/etc/nixos#cinephage-image` on a flashed system, or use `#cinephage` for a manual install. The `path:` prefix includes your ignored provisioning files.

If a flashed system needs a local password for sudo, boot a NixOS installer, mount its root and EFI partitions at `/mnt` and `/mnt/boot`, and run `nixos-enter --root /mnt -c 'passwd cinephage'`.

## Personal state

- Quit Firefox on both systems before restoring `~/.mozilla/firefox/po478ab7.bigscreen/` as `cinephage`. It contains private browsing data.
- Choose audio output in Plasma and pair remotes through KDE Connect or Bluetooth.
- Downloads expire after 30 days without access.

## Development

The regular build target is `nixosConfigurations.cinephage.config.system.build.toplevel`. The `checks.x86_64-linux.tv-session` VM check captures the Bigscreen home and Watch screens.
