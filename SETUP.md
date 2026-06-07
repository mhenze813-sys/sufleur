# AI Teleprompter for Streams (macOS)

Listens to the **other party** (audio from an app, not your microphone), transcribes
speech locally with Whisper, generates a short suggested reply, and shows it in a
transparent window on top of all programs.

## Two versions

- **`prompter_ollama.py` — free, fully local.** The model runs on your Mac via
  Ollama. No API key, no card, no monthly billing.
  Pipeline: `BlackHole -> Whisper -> Ollama -> overlay`. **Start with this one.**
- `prompter.py` — Claude API version (smarter, but paid; needs a key and a card).

Below is the guide for the **free local** version. The section on the Claude
version is at the end, if you ever want it.

---

## Fastest path: the installer

The `install_and_build.sh` script installs everything (Homebrew packages, Ollama,
the model, Python dependencies) and builds `Prompter.app`:

```
chmod +x install_and_build.sh
./install_and_build.sh
```

Run it **from the project folder** (where `prompter_ollama.py` lives). It is safe
to re-run — anything already installed is skipped. You can pick another model with:

```
OLLAMA_MODEL=llama3.2 ./install_and_build.sh
```

Afterwards, 3 manual steps remain that macOS does not allow to be automated (the
script prints them): set up a Multi-Output Device for audio, allow microphone
access on first launch of the `.app`, and keep `ollama serve` running.

If you prefer installing manually step by step — read on.

---

## Free version: what to install

### 1. Ollama (the local model — the "brain")

```
brew install ollama
ollama serve            # starts the background server (leave it running)
```

In another terminal window, pull a model. The choice depends on your Mac:

```
ollama pull qwen2.5:7b    # good balance, ~5 GB - default starting point
# or lighter, if the Mac is weak / low RAM:
ollama pull gemma3:4b     # faster, ~3 GB
# or smarter, if 32+ GB RAM:
ollama pull qwen2.5:14b
```

Whichever model you picked — put it into `config.json` (`OLLAMA_MODEL` field).

> Memory rule of thumb: an 8B model wants ~8-10 GB free RAM, a 4B one ~5 GB.
> It runs noticeably faster on Apple Silicon than on Intel.

### 2. The rest

Capturing the other party's audio via **BlackHole** — see the "Capturing audio"
section below; it is the same for both versions.

Python dependencies (anthropic is no longer needed):

```
python3 -m venv venv
source venv/bin/activate
pip install faster-whisper sounddevice numpy PyQt6
```

### 3. Run

```
ollama serve            # if not already running
python prompter_ollama.py
```

The first run creates a `config.json` next to it — there you can change the model,
language, device. No key to enter.

---

## Capturing the other party's audio

Your microphone only picks up you. For the prompter to hear the other party, you
need to capture the **system audio**. That requires a virtual audio device.

1. Install **BlackHole 2ch** (free):
   ```
   brew install blackhole-2ch
   ```
2. Open **Audio MIDI Setup**.
3. Create a **Multi-Output Device**: check your headphones + BlackHole 2ch.
   This way the other party's audio goes both to your ears and into BlackHole.
4. In your call/stream app, select this Multi-Output as the output device
   (or make it the system output).

Now BlackHole "hears" the other party, and the script reads from BlackHole.

> Hassle-free alternative: **Loopback** (paid) — does the same more conveniently.

## Check the device name (for both versions)

```
python -m sounddevice
```
Find the line with BlackHole and put the exact name into `config.json`
(`INPUT_DEVICE_NAME` field) — it appears after the first run.

On first run macOS will ask for microphone access — allow it (BlackHole counts
as an "input" from the system's point of view).

## Tuning (config.json)

- `WHISPER_MODEL` — `tiny`/`base`/`small`/`medium`. Bigger = more accurate, slower.
- `WHISPER_LANG` — the other party's language (`"ru"`, `"en"`, or `null` for auto).
- `OLLAMA_MODEL` — which Ollama model to use (`qwen2.5:7b`, `gemma3:4b`...).
- `INPUT_DEVICE_NAME` — name of the capture device (BlackHole).
- `SILENCE_THRESHOLD` (top of the script) — raise it if it reacts to noise; lower
  it if it misses speech.

## Keeping the overlay out of a screen share

The app marks its window with the `sharingType = none` flag and stays on top of all
windows. But understand the limits:

- **Works** against legacy capture APIs, screenshots, and screen sharing via
  **Google Chrome** (it uses old APIs) — there the overlay is invisible.
- **Does NOT work** on macOS 15+ against modern capture: ScreenCaptureKit,
  QuickTime, screen recording, and recent Zoom versions capture the whole
  composited screen frame and ignore the flag. This is a deliberate Apple
  decision; there is no workaround.

**The reliable way to hide the overlay from viewers is to share a SPECIFIC WINDOW,
not the whole screen** (Zoom/Meet/Discord can do this). Then only the chosen window
is in frame, and viewers do not see the overlay on top of it.

The hide flag needs the `pyobjc-framework-Cocoa` package (the installer adds it).
Without it the app simply runs without hiding, printing a warning.

## Build into a desktop app (.app)

To launch with a double click without a terminal:

```
chmod +x build.sh
./build.sh
```

The script creates `dist/Prompter.app`. Then:

1. Move `Prompter.app` wherever you like (e.g. "Applications").
2. Run it once — a `config.json` appears next to the `.app`. Put your
   `ANTHROPIC_API_KEY` there (and change the model/device if you like).
3. Run it again — the app works.

### Build notes

- **Build on the Mac itself**, of the same architecture (Apple Silicon / Intel)
  you will run on. Cross-building does not work.
- **First launch may complain that the app is from an unidentified developer.**
  Right click the `.app` -> "Open" -> confirm. This is because the build is not
  signed with an Apple certificate (not needed for personal use).
- **Microphone access**: macOS will ask on first launch — allow it. If you
  declined by accident: System Settings -> Privacy -> Microphone -> enable Prompter.
- **Size**: the `.app` will be large (~300-500 MB) because of Whisper and its
  dependencies — that is normal.
- The **Whisper model** is downloaded on first transcription into the
  `~/.cache/huggingface` cache. So the first run needs internet; afterwards it
  works locally. (The model can be bundled into the build if you need fully
  offline from the start — ask and I'll add it.)

### If it crashes on launch

Run the binary directly to see the error:
```
./dist/Prompter.app/Contents/MacOS/Prompter
```
Most often it is missing `ctranslate2`/`av` binaries — then add the problematic
package to the `collect_all` list in `prompter.spec`.

## Latency

For the local version, latency depends on the Mac's power and the model size.
Rule of thumb: transcription ~1-2 s + Ollama reply ~2-5 s. Quite usable on Apple
Silicon with a 4-8B model; slower on old Intel. To reduce it: a smaller Whisper
model (`base`) + a lighter Ollama model (`gemma3:4b`).

## Common problems

- **Silence / nothing transcribed** — the call outputs audio not to the
  Multi-Output, or `INPUT_DEVICE_NAME` is wrong.
- **Reacts to pauses/noise** — tune `SILENCE_THRESHOLD` and `SILENCE_BLOCKS`.
- **Overlay intercepts clicks** — it should not (click-through is on); if it does,
  check that the line with `WA_TransparentForMouseEvents` is not commented out.
- **`[Ollama not running?]` in the overlay** — start `ollama serve` in a terminal
  and check that the model is downloaded (`ollama list`).

---

## Paid version on the Claude API (optional)

If the local model feels not smart enough — there is a `prompter.py` version on
the Claude API. It requires an API key and a linked card (pay-as-you-go billing).
Same dependencies plus `anthropic`:

```
pip install faster-whisper sounddevice numpy anthropic PyQt6
```

The key goes into `config.json` (`ANTHROPIC_API_KEY` field), the model into
`CLAUDE_MODEL` (`claude-haiku-4-5` cheaper/faster, `claude-sonnet-4-6` smarter).
Building into an `.app` uses the same `build.sh`/`prompter.spec` (they reference
`prompter.py`; for the local version change the filename to `prompter_ollama.py`).
