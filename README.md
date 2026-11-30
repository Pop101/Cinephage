# Cinephage

Turn a spare PC into a streaming box.

![Cinephage project cover: tv launcher](.github/images/readme-hero.svg)

## Table of Contents

- [Technologies](#technologies)
- [Using Cinephage](#using-cinephage)
- [Setup](#setup)

## Technologies

- [NixOS](https://nixos.org/)
- [Plasma Bigscreen](https://invent.kde.org/plasma/plasma-bigscreen)
- [PipeWire](https://pipewire.org/)
- [Firefox](https://www.mozilla.org/firefox/)

## Using Cinephage

- **Watch from the couch.** Plasma Bigscreen, Firefox kiosk mode, uBlock Origin, SponsorBlock, live captions, and Night Listening.
- **SSH on first boot.** DHCP on Ethernet and Wi-Fi, public-key SSH, and a local IP on the home screen.

## Setup

Use an x86-64 Linux builder with Nix, KVM, Python 3, and `ssh-keygen`. For Wi-Fi provisioning, install `guestfish`.

1. Put your SSH public key in `hosts/cinephage/authorized-keys`.
2. Run `python3 scripts/build-image.py`. Add your Wi-Fi if you need it.
3. Flash `cinephage.img` to the whole target drive. **This erases the drive.** Boot in UEFI mode with Secure Boot off.

The Bigscreen home screen shows the local IP. Use it with `ssh cinephage@<address>`. If you add Wi-Fi, keep your personalized image private.

[Manual install and recovery](INSTALL.md) · [Audio and captions](MEDIA.md)
