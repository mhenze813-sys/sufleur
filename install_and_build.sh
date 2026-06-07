#!/usr/bin/env bash

set -euo pipefail

OLLAMA_MODEL="${OLLAMA_MODEL:-qwen2.5:7b}"
SCRIPT_FILE="prompter_ollama.py"
APP_NAME="Prompter"

say()  { printf "\n\033[1;36m==> %s\033[0m\n" "$*"; }
ok()   { printf "    \033[1;32m✓\033[0m %s\n" "$*"; }
warn() { printf "    \033[1;33m!\033[0m %s\n" "$*"; }
have() { command -v "$1" >/dev/null 2>&1; }

if [[ "$(uname)" != "Darwin" ]]; then
    echo "This script is for macOS." >&2
    exit 1
fi

if [[ ! -f "$SCRIPT_FILE" ]]; then
    echo "$SCRIPT_FILE not found. Run this from the project folder (where $SCRIPT_FILE lives)." >&2
    exit 1
fi

ARCH="$(uname -m)"
say "Architecture: $ARCH"

say "Homebrew"
if have brew; then
    ok "already installed"
else
    warn "installing Homebrew (will ask for password)"
    /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
    if [[ "$ARCH" == "arm64" ]]; then
        eval "$(/opt/homebrew/bin/brew shellenv)"
    else
        eval "$(/usr/local/bin/brew shellenv)"
    fi
    ok "Homebrew installed"
fi

say "System dependencies (ollama, blackhole-2ch, portaudio, python)"

if have ollama; then
    ok "ollama already available ($(command -v ollama)) - brew version not needed"
elif brew list ollama >/dev/null 2>&1; then
    ok "ollama installed via brew"
else
    warn "installing ollama"
    brew install ollama || warn "brew install ollama failed - check manually"
fi

brew_cask_safe() {
    local pkg="$1"
    if brew list --cask "$pkg" >/dev/null 2>&1; then
        ok "$pkg already present"
    else
        warn "installing $pkg"
        brew install --cask "$pkg" || warn "$pkg failed - install manually: brew install --cask $pkg"
    fi
}
brew_formula_safe() {
    local pkg="$1"
    if brew list "$pkg" >/dev/null 2>&1; then
        ok "$pkg already present"
    else
        warn "installing $pkg"
        brew install "$pkg" || warn "$pkg failed - install manually: brew install $pkg"
    fi
}

brew_cask_safe blackhole-2ch
brew_formula_safe portaudio
brew_formula_safe python

say "Ollama: server and model"

if ! curl -s http://localhost:11434/api/tags >/dev/null 2>&1; then
    warn "starting ollama serve in background"
    nohup ollama serve >/tmp/ollama.log 2>&1 &
    for _ in $(seq 1 20); do
        sleep 1
        curl -s http://localhost:11434/api/tags >/dev/null 2>&1 && break
    done
fi

if curl -s http://localhost:11434/api/tags >/dev/null 2>&1; then
    ok "Ollama server responding"
else
    warn "Ollama server not responding - start it manually: ollama serve"
fi

if ollama list 2>/dev/null | grep -q "${OLLAMA_MODEL%%:*}"; then
    ok "model $OLLAMA_MODEL already downloaded"
else
    warn "downloading model $OLLAMA_MODEL (may take time and bandwidth)"
    if ollama pull "$OLLAMA_MODEL"; then
        ok "model downloaded"
    else
        warn "model download failed - pull manually: ollama pull $OLLAMA_MODEL"
    fi
fi

say "Python environment"
if [[ ! -d build-venv ]]; then
    python3 -m venv build-venv
    ok "venv created"
else
    ok "venv already exists"
fi
source build-venv/bin/activate
pip install --quiet --upgrade pip
pip install --quiet faster-whisper sounddevice numpy PyQt6 pyinstaller pyobjc-framework-Cocoa
ok "Python packages installed"

say "Building $APP_NAME.app"

cat > _build.spec <<SPEC
from PyInstaller.utils.hooks import collect_all
datas, binaries, hiddenimports = [], [], []
for pkg in ("faster_whisper", "ctranslate2", "av", "tokenizers", "onnxruntime", "objc", "AppKit", "Foundation"):
    try:
        d, b, h = collect_all(pkg); datas += d; binaries += b; hiddenimports += h
    except Exception:
        pass
a = Analysis(["$SCRIPT_FILE"], binaries=binaries, datas=datas,
             hiddenimports=hiddenimports)
pyz = PYZ(a.pure, a.zipped_data)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="$APP_NAME",
          console=False)
coll = COLLECT(exe, a.binaries, a.datas, name="$APP_NAME")
app = BUNDLE(coll, name="$APP_NAME.app", bundle_identifier="com.local.prompter",
    info_plist={
        "NSMicrophoneUsageDescription": "Access to the audio device for speech recognition of the other party.",
        "LSUIElement": True,
        "NSHighResolutionCapable": True,
    })
SPEC

pyinstaller _build.spec --noconfirm --clean
rm -f _build.spec
ok "done: dist/$APP_NAME.app"

cat <<'DONE'

------------------------------------------------------------
 BUILD COMPLETE. 3 steps remain that cannot be automated:
------------------------------------------------------------

 1) SET UP THE OTHER PARTY'S AUDIO (one time):
    - Open "Audio MIDI Setup".
    - Create a Multi-Output Device: check your headphones + BlackHole 2ch.
    - In your call/stream app, select this Multi-Output as audio output.
      That way the other party is audible to you AND fed into the prompter.

 2) FIRST LAUNCH OF THE .app:
    - dist/Prompter.app - right click -> "Open" (since it is unsigned).
    - macOS will ask for microphone access - allow it.
    - A config.json appears next to it - tweak model/language/device if needed.

 3) MAKE SURE OLLAMA IS RUNNING ON EACH LAUNCH:
    - The server must be up before using the prompter: ollama serve
      (you can add it to login items; by default start it manually).

 To check the audio device name if the prompter is "silent":
    source build-venv/bin/activate && python -m sounddevice
 and put the exact BlackHole name into config.json (INPUT_DEVICE_NAME).
------------------------------------------------------------
DONE
