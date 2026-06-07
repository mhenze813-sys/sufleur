#!/usr/bin/env bash
# Сборка Prompter.app — запускать на самом Mac.
set -e

echo "==> Виртуальное окружение"
python3 -m venv build-venv
source build-venv/bin/activate

echo "==> Зависимости"
pip install --upgrade pip
pip install faster-whisper sounddevice numpy anthropic PyQt6 pyinstaller

echo "==> Сборка"
pyinstaller prompter.spec --noconfirm

echo
echo "Готово: dist/Prompter.app"
echo "Дальше:"
echo "  1. Перенеси Prompter.app куда удобно (например в Программы)."
echo "  2. Запусти один раз — рядом появится config.json. Впиши туда API-ключ."
echo "  3. Запусти снова."
