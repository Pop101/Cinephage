#!/usr/bin/env python3
"""Cinephage offline live caption worker.

Capture *output* (never the microphone) via PipeWire/PulseAudio's default
sink monitor; transcribe using a local Vosk English acoustic model.

No transcript or audio is saved, and no remote transcription API is used.
Emits ephemeral JSON status/partial/final messages on stdout for the Bigscreen
overlay. Model files are preinstalled; network is not used at runtime.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import selectors
import signal
import subprocess
import sys
import time
import wave

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
from vosk import Model, KaldiRecognizer, SetLogLevel

MODEL = Path(os.environ["CINEPHAGE_VOSK_MODEL"])
SAMPLE_RATE = 16000
READ_BYTES = 4096
STOP = False


def emit(kind: str, text: str = "") -> None:
    print(json.dumps({"type": kind, "text": text}, ensure_ascii=False), flush=True)


def on_stop(_signum, _frame):
    global STOP
    STOP = True


def recognizer(model):
    rec = KaldiRecognizer(model, SAMPLE_RATE)
    rec.SetWords(False)
    return rec


def feed(rec, data: bytes, prev: str, last_partial: float, force=False):
    """Decode PCM and send only useful speech changes; avoid spamming GUI."""
    if rec.AcceptWaveform(data):
        result = json.loads(rec.Result())
        content = " ".join(result.get("text", "").split())
        if content:
            emit("final", content)
        return "", time.monotonic()
    content = " ".join(json.loads(rec.PartialResult()).get("partial", "").split())
    now = time.monotonic()
    if content and content != prev and (force or now - last_partial >= .20):
        emit("partial", content)
        return content, now
    return prev, last_partial


def do_file_test(model, path: Path):
    with wave.open(str(path), "rb") as wav:
        if wav.getnchannels() != 1 or wav.getsampwidth() != 2 or wav.getframerate() != SAMPLE_RATE:
            raise RuntimeError("Expected 16 kHz mono signed 16-bit WAV")
        total = wav.getnframes() / SAMPLE_RATE
        rec = recognizer(model)
        start = time.monotonic()
        full = []
        while True:
            data = wav.readframes(4096)
            if not data:
                break
            if rec.AcceptWaveform(data):
                full.append(json.loads(rec.Result()).get("text", ""))
        full.append(json.loads(rec.FinalResult()).get("text", ""))
        transcript = " ".join(" ".join(full).split())
        elapsed = time.monotonic() - start
        emit("test", f"{total:.2f}s audio processed in {elapsed:.2f}s; transcript: {transcript}")
        if not transcript:
            raise RuntimeError("Model did not decode any speech")
    return 0


def get_sink():
    proc = subprocess.run(
        ["pactl", "get-default-sink"], capture_output=True, text=True, timeout=4)
    if proc.returncode or not proc.stdout.strip():
        raise RuntimeError("No default output sink is configured")
    return proc.stdout.strip()


def open_output_monitor(sink):
    # Monitor is captured *after* routing/effects, at the audio output
    # actually playing through the speakers. @DEFAULT_SOURCE@ is NOT used.
    cmd = [
        "parec", "--raw", "--format=s16le", "--rate=16000",
        "--channels=1", "--latency-msec=120", "--process-time-msec=40",
        "--device", f"{sink}.monitor"]
    return subprocess.Popen(
        cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, bufsize=0)


def capture(model, fixed_sink=None):
    if not MODEL.is_dir():
        raise RuntimeError("Offline Vosk model is missing")
    sink = None
    proc = None
    rec = None
    sel = selectors.DefaultSelector()
    partial = ""
    last_partial = 0.0
    last_recheck = 0.0
    next_retry = 0.0
    emit("status", "Listening to system output (English, on-device)")
    try:
        while not STOP:
            now = time.monotonic()
            if now - last_recheck > 5 or not sink:
                last_recheck = now
                try:
                    current_sink = fixed_sink or get_sink()
                    if current_sink != sink:
                        sink = current_sink
                        if proc:
                            sel.unregister(proc.stdout)
                            proc.terminate()
                            try:
                                proc.wait(timeout=1)
                            except subprocess.TimeoutExpired:
                                proc.kill()
                                proc.wait()
                            proc.stdout.close()
                        proc = None
                        rec = recognizer(model)
                        partial = ""
                        emit("partial", "")
                        emit("status", "Capturing system audio output monitor")
                except (OSError, subprocess.TimeoutExpired, RuntimeError) as e:
                    emit("status", f"Waiting for an audio output: {e}")
            if proc is None and sink and now >= next_retry:
                try:
                    proc = open_output_monitor(sink)
                    assert proc.stdout is not None
                    sel.register(proc.stdout, selectors.EVENT_READ)
                    emit("ready", f"On-device captions ready; monitoring {sink}")
                except OSError as e:
                    emit("status", f"Cannot capture system audio: {e}")
                    proc = None
                    next_retry = now + 3

            events = sel.select(timeout=0.2)
            if not proc:
                continue
            if proc.poll() is not None:
                sel.unregister(proc.stdout)
                proc.stdout.close()
                proc = None
                emit("status", "Audio monitor disconnected; reconnecting")
                next_retry = time.monotonic() + 1
                continue
            for key, _ in events:
                data = os.read(key.fileobj.fileno(), READ_BYTES)
                if not data:
                    continue
                try:
                    partial, last_partial = feed(rec, data, partial, last_partial)
                except Exception as e:
                    emit("error", f"Speech decoding failed: {e}")
                    return 1
    finally:
        if proc is not None:
            try:
                sel.unregister(proc.stdout)
            except (ValueError, KeyError):
                pass
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            proc.stdout.close()
        sel.close()
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--test-wav", type=Path)
    ap.add_argument("--monitor-sink", help="Capture a named output sink (integration testing)")
    args = ap.parse_args()
    signal.signal(signal.SIGTERM, on_stop)
    signal.signal(signal.SIGINT, on_stop)
    SetLogLevel(-1)
    if not MODEL.is_dir():
        emit("error", "Speech model not found; live captions unavailable")
        return 1
    emit("status", "Loading offline speech recognition model…")
    try:
        model = Model(str(MODEL))
        emit("model", "Local English speech model loaded")
        return do_file_test(model, args.test_wav) if args.test_wav else capture(model, args.monitor_sink)
    except Exception as e:
        emit("error", str(e))
        return 1


if __name__ == "__main__":
    sys.exit(main())
