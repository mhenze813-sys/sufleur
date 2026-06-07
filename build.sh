#!/usr/bin/env bash
set -e

echo "==> Virtual environment"
python3 -m venv build-venv
source build-venv/bin/activate

echo "==> Dependencies"
pip install --upgrade pip
pip install faster-whisper sounddevice numpy anthropic PyQt6 pyinstaller

echo "==> Building"
pyinstaller prompter.spec --noconfirm

echo
echo "Done: dist/Prompter.app"
echo "Next:"
echo "  1. Move Prompter.app wherever you like (e.g. Applications)."
echo "  2. Run it once - a config.json appears next to it. Put your API key there."
echo "  3. Run it again."
