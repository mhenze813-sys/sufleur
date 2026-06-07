# Sufleur — AI Teleprompter for Streams (macOS)

A local teleprompter that listens to the **other party**, transcribes their speech,
and shows a short suggested reply in a transparent window on top of everything.

Fully local and free option (no API keys, no billing):

```
BlackHole (other party's audio) -> Faster-Whisper -> Ollama (local) -> transparent overlay
```

## Features

- Captures the other party's audio via a virtual audio device (BlackHole)
- Local speech recognition (Faster-Whisper)
- Reply generation by a local model via Ollama — no cloud, no billing
- Transparent click-through overlay on top of all windows
- Flag to hide the window from screen capture (with caveats — see below)
- Builds into a macOS `.app`

## Quick start

Requires [Ollama](https://ollama.com) installed with any model
(e.g. `qwen2.5:7b`).

```bash
chmod +x install_and_build.sh
./install_and_build.sh
```

The installer pulls dependencies and builds `dist/Prompter.app`.
Details and manual setup are in [SETUP.md](SETUP.md).

## Files

| File | Purpose |
|------|---------|
| `prompter_ollama.py` | Main version (local, free, on Ollama) |
| `prompter.py` | Claude API variant (smarter, but paid) — optional |
| `install_and_build.sh` | Install dependencies + build the `.app` in one command |
| `build.sh`, `prompter.spec` | Build the Claude version via PyInstaller |
| `SETUP.md` | Full guide: audio, models, build, troubleshooting |

## Note on hiding from screen capture

The window is marked with the `sharingType = none` flag. This hides it from
legacy capture APIs, screenshots, and screen sharing via Google Chrome, **but it
does NOT work** on macOS 15+ against modern capture (ScreenCaptureKit, QuickTime,
recent Zoom) — Apple deliberately composites and captures the whole screen frame.
The reliable way to keep the overlay out of a broadcast is to **share a specific
window, not the whole screen**.

This tool is intended for streams, presentations, rehearsals, and personal use.
Do not use it where it breaks the rules (exams, tests, hiring processes that
prohibit assistance).

## License

MIT — do what you want, no warranty.
