# Cinephage

Turn a spare PC into a streaming box for finding a movie, picking a provider, and resuming an episode from the couch. [Build and flash it](#getting-started).

[![Open GitHub issues](https://img.shields.io/github/issues/Pop101/Cinephage?style=flat-square)](https://github.com/Pop101/Cinephage/issues)

![Cinephage project cover showing a TV launcher](.github/images/readme-hero.svg)

## Table of Contents

- [Overview](#overview)
- [Technologies](#technologies)
- [Getting Started](#getting-started)
- [Usage](#usage)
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
- **Change the lineup.** Show or hide services in Settings. Open TV Store for media apps or install a Nix package by name. Find live captions and listening presets under **Settings → Audio & Captions**.
- **Update or roll back.** Open Updates & Recovery to check for a release or restore the previous generation.

Home uses artwork from supported players when available. To enable MoviePosterDB lookup, put your embed API key in `~/.config/cinephage/movieposterdb-key` (mode `0600`) and sign out and back in. This sends the last played title to MoviePosterDB. Use a key with the appropriate plan for your use. [MoviePosterDB API docs](https://movieposterdb.com/it/embed/docs)

[Market research](RESEARCH.md) · [Wi-Fi and SSH setup](INSTALL.md) · [Audio and captions](MEDIA.md)

## Screenshots

![Cinephage Home with a last-watched title and favorite shortcuts](.github/screenshots/homescreen.png)

| Watch | Choose your services |
| --- | --- |
| [![Watch with weekly picks and streaming services](.github/screenshots/watch.png)](.github/screenshots/watch.png) | [![Service picker with visibility checkboxes](.github/screenshots/services.png)](.github/screenshots/services.png) |

Regenerate these from a clean TV session on the Linux builder with `bash scripts/rebuild-screenshots.sh`.
