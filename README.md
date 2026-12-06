# Cinephage

Turn a spare PC into a streaming and Steam gaming box. [Build and flash it](#getting-started).

[![Open GitHub issues](https://img.shields.io/github/issues/Pop101/Cinephage?style=flat-square)](https://github.com/Pop101/Cinephage/issues)

![Cinephage project cover showing a TV launcher](.github/images/readme-hero.svg)

## Table of Contents

- [Overview](#overview)
- [Technologies](#technologies)
- [Getting Started](#getting-started)
- [Usage](#usage)
- [Gaming](#gaming)
- [Screenshots](#screenshots)

## Overview

Cinephage boots straight into Plasma Bigscreen. Use a keyboard or controller to open your streaming services, browse the weekly picks, or search for a title across providers. Sign in directly with each provider. Cinephage saves your viewing history on the box.

## Technologies

- [NixOS](https://nixos.org/) manages the system, updates, and rollbacks.
- [Plasma Bigscreen](https://invent.kde.org/plasma/plasma-bigscreen) provides the TV launcher.
- [Firefox](https://www.mozilla.org/firefox/) plays web streams with uBlock Origin and SponsorBlock.
- [PipeWire](https://pipewire.org/) routes audio for Night Listening and live captions.

## Getting Started

1. On an x86-64 Linux Nix builder with KVM and Python 3, run `python3 scripts/build-image.py`.
2. Flash `cinephage.img` to the target drive. **This erases the drive.** Boot in UEFI mode with Secure Boot off.
3. Follow the on-screen setup, connect to Ethernet or Wi-Fi, and choose your services.

## Usage

- **Find a title.** Open Bigscreen Search, choose JustWatch, then select a provider to start watching. Change the country code for regional offers.
- **Finish an episode.** Select the last-watched title on Home or a **Resume at** card in Recently viewed. Press Play if the site asks. Other cards reopen the title page.
- **Change the lineup.** Show or hide services in Settings. **FMHY.net** controls the whole weekly rotation. Open TV Store for media apps or install a Nix package by name. Find live captions and listening presets under **Settings → Audio & Captions**.
- **Update or roll back.** Open Updates & Recovery to check for a release or restore the previous generation.

Home uses artwork from supported players when available. To enable MoviePosterDB lookup, put your embed API key in `~/.config/cinephage/movieposterdb-key` (mode `0600`) and sign out and back in. This sends the last played title to MoviePosterDB. Use a key with the appropriate plan for your use. [MoviePosterDB API docs](https://movieposterdb.com/it/embed/docs)

[Market research](RESEARCH.md) · [Wi-Fi and SSH setup](INSTALL.md) · [Audio and captions](MEDIA.md)

## Gaming

- **Steam.** Open **Games → Steam** to sign in from Big Picture. Steam downloads Valve Proton as games need it. To try another version, open a game's **Properties → Compatibility** and select a tool such as Proton Experimental. Some anti-cheat systems require the game's developer to enable Proton support. [Valve’s compatibility notes](https://partner.steamgames.com/doc/steamdeck/proton)
- **Windows games outside Steam.** Add the installed `.exe` as a non-Steam game, then select Proton in its compatibility settings. For per-game scaling or fullscreen, enter `gamescope -f -- %command%` in Launch Options. [Add a non-Steam game](https://help.steampowered.com/en/faqs/view/4B8B-9697-2338-40EC) · [Gamescope options](https://github.com/ValveSoftware/gamescope#readme)
- **Netflix Games.** Open **Games → Netflix Games**. The shortcut uses Chrome and offers to install it if needed. Sign in with your Netflix account and follow the game’s controller prompts. Availability depends on your region and device. [Netflix Games requirements](https://help.netflix.com/en/node/132197)

## Screenshots

![Cinephage Home with a last-watched title and favorite shortcuts](.github/screenshots/homescreen.png)

| Watch | Choose your services |
| --- | --- |
| [![Watch with weekly picks and streaming services](.github/screenshots/watch.png)](.github/screenshots/watch.png) | [![Service picker with visibility checkboxes](.github/screenshots/services.png)](.github/screenshots/services.png) |

Regenerate these from a clean TV session on the Linux builder with `bash scripts/rebuild-screenshots.sh`.
