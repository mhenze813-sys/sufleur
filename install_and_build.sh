#!/usr/bin/env bash
#
# install_and_build.sh — установка зависимостей + сборка Prompter.app (локальная версия)
#
# Делает:
#   1. проверяет/ставит Homebrew
#   2. ставит Ollama, BlackHole, portaudio, python (через brew)
#   3. скачивает модель Ollama
#   4. создаёт venv и ставит Python-пакеты
#   5. собирает Prompter.app через PyInstaller
#   6. печатает оставшиеся ручные шаги (их нельзя автоматизировать)
#
# Запуск:  chmod +x install_and_build.sh && ./install_and_build.sh
#
# Безопасно запускать повторно: уже установленное пропускается.

set -euo pipefail

# ── настройки ──────────────────────────────────────────────────────────────
OLLAMA_MODEL="${OLLAMA_MODEL:-qwen2.5:7b}"   # переопредели: OLLAMA_MODEL=llama3.2 ./install_and_build.sh
SCRIPT_FILE="prompter_ollama.py"           # какую версию собирать
APP_NAME="Prompter"

# ── вспомогательное ─────────────────────────────────────────────────────────
say()  { printf "\n\033[1;36m==> %s\033[0m\n" "$*"; }
ok()   { printf "    \033[1;32m✓\033[0m %s\n" "$*"; }
warn() { printf "    \033[1;33m!\033[0m %s\n" "$*"; }
have() { command -v "$1" >/dev/null 2>&1; }

# ── 0. проверки окружения ───────────────────────────────────────────────────
if [[ "$(uname)" != "Darwin" ]]; then
    echo "Этот скрипт для macOS." >&2
    exit 1
fi

if [[ ! -f "$SCRIPT_FILE" ]]; then
    echo "Не найден $SCRIPT_FILE. Запусти скрипт из папки проекта (где лежит $SCRIPT_FILE)." >&2
    exit 1
fi

ARCH="$(uname -m)"   # arm64 (Apple Silicon) или x86_64 (Intel)
say "Архитектура: $ARCH"

# ── 1. Homebrew ─────────────────────────────────────────────────────────────
say "Homebrew"
if have brew; then
    ok "уже установлен"
else
    warn "ставлю Homebrew (попросит пароль)"
    /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
    # подключаем brew в текущую сессию
    if [[ "$ARCH" == "arm64" ]]; then
        eval "$(/opt/homebrew/bin/brew shellenv)"
    else
        eval "$(/usr/local/bin/brew shellenv)"
    fi
    ok "Homebrew установлен"
fi

# ── 2. системные пакеты через brew ──────────────────────────────────────────
say "Системные зависимости (ollama, blackhole-2ch, portaudio, python)"

# Ollama: если уже доступна как команда (например, из десктопного приложения
# /Applications/Ollama.app) — НИЧЕГО не ставим, иначе brew конфликтует за симлинк.
if have ollama; then
    ok "ollama уже доступна ($(command -v ollama)) — brew-версия не нужна"
elif brew list ollama >/dev/null 2>&1; then
    ok "ollama установлена через brew"
else
    warn "ставлю ollama"
    brew install ollama || warn "brew install ollama не прошёл — проверь вручную"
fi

# Остальные пакеты: установка не-фатальна (|| warn), чтобы скрипт шёл дальше.
brew_cask_safe() {
    local pkg="$1"
    if brew list --cask "$pkg" >/dev/null 2>&1; then
        ok "$pkg уже есть"
    else
        warn "ставлю $pkg"
        brew install --cask "$pkg" || warn "$pkg не установился — поставь вручную: brew install --cask $pkg"
    fi
}
brew_formula_safe() {
    local pkg="$1"
    if brew list "$pkg" >/dev/null 2>&1; then
        ok "$pkg уже есть"
    else
        warn "ставлю $pkg"
        brew install "$pkg" || warn "$pkg не установился — поставь вручную: brew install $pkg"
    fi
}

brew_cask_safe blackhole-2ch
brew_formula_safe portaudio
brew_formula_safe python

# ── 3. запуск Ollama + модель ───────────────────────────────────────────────
say "Ollama: сервер и модель"

# поднимаем сервер в фоне, если не запущен
if ! curl -s http://localhost:11434/api/tags >/dev/null 2>&1; then
    warn "запускаю ollama serve в фоне"
    nohup ollama serve >/tmp/ollama.log 2>&1 &
    # ждём, пока поднимется
    for _ in $(seq 1 20); do
        sleep 1
        curl -s http://localhost:11434/api/tags >/dev/null 2>&1 && break
    done
fi

if curl -s http://localhost:11434/api/tags >/dev/null 2>&1; then
    ok "сервер Ollama отвечает"
else
    warn "сервер Ollama не отвечает — запусти вручную: ollama serve"
fi

if ollama list 2>/dev/null | grep -q "${OLLAMA_MODEL%%:*}"; then
    ok "модель $OLLAMA_MODEL уже скачана"
else
    warn "скачиваю модель $OLLAMA_MODEL (может занять время и трафик)"
    if ollama pull "$OLLAMA_MODEL"; then
        ok "модель скачана"
    else
        warn "не удалось скачать модель — скачай вручную: ollama pull $OLLAMA_MODEL"
    fi
fi

# ── 4. Python venv + пакеты ─────────────────────────────────────────────────
say "Python-окружение"
if [[ ! -d build-venv ]]; then
    python3 -m venv build-venv
    ok "venv создан"
else
    ok "venv уже есть"
fi
# shellcheck disable=SC1091
source build-venv/bin/activate
pip install --quiet --upgrade pip
pip install --quiet faster-whisper sounddevice numpy PyQt6 pyinstaller pyobjc-framework-Cocoa
ok "Python-пакеты установлены"

# ── 5. сборка .app ──────────────────────────────────────────────────────────
say "Сборка $APP_NAME.app"

# генерим spec под локальный скрипт (не зависим от внешнего prompter.spec)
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
        "NSMicrophoneUsageDescription": "Доступ к аудиоустройству для распознавания речи собеседника.",
        "LSUIElement": True,
        "NSHighResolutionCapable": True,
    })
SPEC

pyinstaller _build.spec --noconfirm --clean
rm -f _build.spec
ok "готово: dist/$APP_NAME.app"

# ── 6. ручные шаги ──────────────────────────────────────────────────────────
cat <<'DONE'

────────────────────────────────────────────────────────────
 СБОРКА ЗАВЕРШЕНА. Осталось 3 шага, которые нельзя сделать за тебя:
────────────────────────────────────────────────────────────

 1) НАСТРОИТЬ ЗВУК СОБЕСЕДНИКА (один раз):
    • Открой «Настройка Audio-MIDI» (Audio MIDI Setup).
    • Создай Multi-Output Device: отметь свои наушники + BlackHole 2ch.
    • В приложении звонка/стрима выбери этот Multi-Output как вывод звука.
      Так собеседник слышен тебе И попадает в суфлёр.

 2) ПЕРВЫЙ ЗАПУСК .app:
    • dist/Prompter.app — правый клик → «Открыть» (т.к. без подписи Apple).
    • macOS спросит доступ к микрофону — разреши.
    • Рядом появится config.json — при желании поменяй модель/язык/устройство.

 3) УБЕДИСЬ, ЧТО OLLAMA РАБОТАЕТ ПРИ КАЖДОМ ЗАПУСКЕ:
    • Перед использованием суфлёра должен быть поднят сервер: ollama serve
      (можно добавить в автозапуск; по умолчанию его надо запускать вручную).

 Проверить имя аудиоустройства, если суфлёр «молчит»:
    source build-venv/bin/activate && python -m sounddevice
 и впиши точное имя BlackHole в config.json (INPUT_DEVICE_NAME).
────────────────────────────────────────────────────────────
DONE
