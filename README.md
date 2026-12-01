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

- **Watch from the couch.** Pick your streaming services and revisit weekly picks. Firefox includes uBlock Origin and SponsorBlock. Live captions and Night Listening work across apps.
- **Pick up a title.** On Home, select a Recently viewed card marked **Resume at** to pick up at the saved time. On sites that require it, press Play first. Other cards reopen the title. History stays on the box.
- **Find a movie or show.** Open Bigscreen Search, type the title, then choose **Search movies and TV on JustWatch**. Select a provider offer to open that title in Firefox. Change the two-letter country code for regional offers.
- **Make it yours.** Open Settings → Streaming Services to change the lineup. TV Store features media apps and opens the full catalog.
- **Update the box.** Open Updates & Recovery to check for a new version, restart into it, or roll back.

## Setup

1. On an x86-64 Linux Nix builder with KVM and Python 3, run `python3 scripts/build-image.py`.
2. Flash `cinephage.img` to the whole target drive. **This erases the drive.** Boot in UEFI mode with Secure Boot off.
3. Follow the on-screen setup. Ethernet and Wi-Fi use DHCP. Sign in with your own streaming accounts.

[Market research](RESEARCH.md) · [Personal Wi-Fi and SSH setup](INSTALL.md) · [Audio and captions](MEDIA.md)
