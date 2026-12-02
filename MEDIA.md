# Audio and live captions

Open **Settings → Audio & Captions** to change these controls. Live captions start off at each login. Enabling them starts local English recognition on the default PipeWire output monitor. Changing the playback device also changes the caption source. The slider saves the caption width (30–90%) in `~/.config/cinephage/captions.json`. The recognizer discards its transcript when it stops.

Night Listening applies the existing downward compressor (−24 dB, 4:1, 10 ms attack, 220 ms release, zero makeup) and limiter (−6 dB threshold, −2 dB output gain). Pure Music has an empty effects chain. Off enables global bypass. Select the TV or USB audio device you want as the default output.

The archive for Vosk’s small US English 0.15 model and the Vosk 0.3.45 wheel have fixed SHA-256 hashes in `modules/media.nix`. The 14 unpacked model files matched those on the original machine. Firefox opens separately when you choose Find SRT.
