"""
AI-суфлёр для стримов (macOS) — полностью локальная, бесплатная версия.

Конвейер:
  BlackHole (звук собеседника) -> Faster-Whisper -> Ollama (локально) -> прозрачный оверлей

Никаких API-ключей и оплаты. Нужна только установленная Ollama с моделью.
Перед запуском см. SETUP.md.
"""

import os
import sys
import json
import queue
import threading
import time
import urllib.request
from pathlib import Path

import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel
from PyQt6.QtWidgets import QApplication, QWidget, QLabel, QVBoxLayout
from PyQt6.QtCore import Qt, pyqtSignal, QObject
from PyQt6.QtGui import QColor, QPalette

# ---------------------------------------------------------------------------
# НАСТРОЙКИ
# ---------------------------------------------------------------------------

# Имя виртуального устройства, куда направлен звук собеседника.
# Обычно "BlackHole 2ch". Точное имя смотри: python -m sounddevice
INPUT_DEVICE_NAME = "BlackHole 2ch"

SAMPLE_RATE = 16000          # Whisper работает на 16 кГц
BLOCK_SECONDS = 0.5          # размер аудио-блока для VAD
SILENCE_THRESHOLD = 0.008    # порог тишины (RMS); подстрой под свой звук
SILENCE_BLOCKS = 3           # сколько подряд "тихих" блоков = конец фразы
MIN_SPEECH_BLOCKS = 2        # минимум блоков речи, чтобы реагировать

WHISPER_MODEL = "small"      # tiny / base / small / medium — баланс скорость/точность
WHISPER_LANG = "ru"          # язык собеседника; None = автоопределение

OLLAMA_URL = "http://localhost:11434/api/chat"
OLLAMA_MODEL = "qwen2.5:7b"  # уже скачана; альтернатива полегче: llama3.2
MAX_TOKENS = 300


def base_dir() -> Path:
    """Папка приложения: рядом с .app или рядом со скриптом."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parents[3]
    return Path(__file__).resolve().parent


def load_config():
    """Читает config.json рядом с приложением. Создаёт шаблон, если его нет."""
    cfg_path = base_dir() / "config.json"
    if not cfg_path.exists():
        template = {
            "INPUT_DEVICE_NAME": INPUT_DEVICE_NAME,
            "OLLAMA_MODEL": OLLAMA_MODEL,
            "WHISPER_MODEL": WHISPER_MODEL,
            "WHISPER_LANG": WHISPER_LANG,
        }
        cfg_path.write_text(json.dumps(template, ensure_ascii=False, indent=2))
        print(f"Создан {cfg_path}. При желании поправь настройки и запусти снова.",
              file=sys.stderr)
    return json.loads(cfg_path.read_text()) if cfg_path.exists() else {}

SYSTEM_PROMPT = (
    "Ты — помощник-суфлёр во время живого разговора на стриме. "
    "Тебе приходит реплика собеседника (распознанная с аудио, возможны ошибки). "
    "Дай короткий, конкретный вариант ответа от первого лица, который ведущий "
    "может произнести вслух. Максимум 2-3 предложения. Без вступлений и пояснений — "
    "только сам ответ."
)

# ---------------------------------------------------------------------------
# АУДИО + РАСПОЗНАВАНИЕ
# ---------------------------------------------------------------------------

audio_q: "queue.Queue[np.ndarray]" = queue.Queue()


def find_device(name: str) -> int:
    for idx, dev in enumerate(sd.query_devices()):
        if name.lower() in dev["name"].lower() and dev["max_input_channels"] > 0:
            return idx
    raise RuntimeError(
        f"Устройство '{name}' не найдено. Запусти `python -m sounddevice` "
        f"и впиши точное имя в INPUT_DEVICE_NAME."
    )


def audio_callback(indata, frames, time_info, status):
    if status:
        print(f"[audio] {status}", file=sys.stderr)
    # моно, float32
    mono = indata.mean(axis=1) if indata.ndim > 1 else indata
    audio_q.put(mono.copy())


def rms(block: np.ndarray) -> float:
    return float(np.sqrt(np.mean(block ** 2)))


def transcription_loop(model: WhisperModel, on_phrase):
    """Накапливает речь до паузы, затем распознаёт законченную фразу."""
    buffer: list[np.ndarray] = []
    silence_run = 0

    while True:
        block = audio_q.get()
        loud = rms(block) > SILENCE_THRESHOLD

        if loud:
            buffer.append(block)
            silence_run = 0
        else:
            if buffer:
                silence_run += 1
                buffer.append(block)
                if silence_run >= SILENCE_BLOCKS:
                    if len(buffer) >= MIN_SPEECH_BLOCKS + SILENCE_BLOCKS:
                        audio = np.concatenate(buffer).astype(np.float32)
                        segments, _ = model.transcribe(
                            audio,
                            language=WHISPER_LANG,
                            vad_filter=True,
                            beam_size=1,
                        )
                        text = " ".join(s.text for s in segments).strip()
                        if text:
                            on_phrase(text)
                    buffer = []
                    silence_run = 0


# ---------------------------------------------------------------------------
# OLLAMA (локальная модель)
# ---------------------------------------------------------------------------

OLLAMA_MODEL_RUNTIME = OLLAMA_MODEL  # перезапишется из конфига в main()


def ask_ollama(heard: str, on_token, on_done):
    """Стримит ответ локальной модели Ollama по мере генерации."""
    payload = {
        "model": OLLAMA_MODEL_RUNTIME,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Собеседник сказал: «{heard}»"},
        ],
        "stream": True,
        "options": {"num_predict": MAX_TOKENS},
    }
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        OLLAMA_URL, data=data, headers={"Content-Type": "application/json"}
    )
    try:
        acc = ""
        with urllib.request.urlopen(req, timeout=60) as resp:
            for raw in resp:
                line = raw.decode("utf-8").strip()
                if not line:
                    continue
                obj = json.loads(line)
                chunk = obj.get("message", {}).get("content", "")
                if chunk:
                    acc += chunk
                    on_token(acc)
                if obj.get("done"):
                    break
        on_done(acc)
    except urllib.error.URLError:
        on_token("[Ollama не запущена? Проверь: ollama serve]")
        on_done("")
    except Exception as e:
        on_token(f"[ошибка: {e}]")
        on_done("")


# ---------------------------------------------------------------------------
# ОВЕРЛЕЙ (PyQt6, прозрачный, поверх всех, click-through)
# ---------------------------------------------------------------------------

class Bridge(QObject):
    heard_signal = pyqtSignal(str)
    answer_signal = pyqtSignal(str)


class Overlay(QWidget):
    def __init__(self, bridge: Bridge):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool                      # не появляется в Dock/переключателе
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        # click-through: события мыши проходят сквозь окно
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        self.setGeometry(60, 80, 520, 240)

        layout = QVBoxLayout()
        layout.setContentsMargins(18, 14, 18, 14)

        self.heard_label = QLabel("Слушаю собеседника…")
        self.heard_label.setStyleSheet(
            "color: #8fb7ff; font-size: 13px; background: transparent;"
        )
        self.heard_label.setWordWrap(True)

        self.answer_label = QLabel("")
        self.answer_label.setStyleSheet(
            "color: #ffffff; font-size: 18px; font-weight: 600; background: transparent;"
        )
        self.answer_label.setWordWrap(True)
        self.answer_label.setTextFormat(Qt.TextFormat.PlainText)

        layout.addWidget(self.heard_label)
        layout.addWidget(self.answer_label)
        layout.addStretch()
        self.setLayout(layout)

        # полупрозрачная тёмная подложка под текстом — для читаемости
        pal = self.palette()
        pal.setColor(QPalette.ColorRole.Window, QColor(0, 0, 0, 150))
        self.setPalette(pal)
        self.setAutoFillBackground(True)

        bridge.heard_signal.connect(self.set_heard)
        bridge.answer_signal.connect(self.set_answer)

    def set_heard(self, text: str):
        self.heard_label.setText(f"🎧 {text}")
        self.answer_label.setText("…")

    def set_answer(self, text: str):
        self.answer_label.setText(text)

    def exclude_from_capture(self):
        """
        Помечает окно как не подлежащее захвату экрана (sharingType = none).

        ВАЖНО про границы возможностей:
        - Работает против старых API захвата, скриншотов и шеринга через Chrome.
        - На macOS 15+ современный захват (ScreenCaptureKit, QuickTime, свежий
          Zoom) берёт весь скомпонованный кадр экрана и этот флаг ИГНОРИРУЕТ —
          это сознательное решение Apple, обхода нет.
        - Надёжный способ скрыть оверлей от зрителей: шарить КОНКРЕТНОЕ ОКНО,
          а не весь экран.
        """
        try:
            from AppKit import NSApp, NSWindowSharingNone
            for w in NSApp.windows():
                try:
                    w.setSharingType_(NSWindowSharingNone)
                except Exception:
                    pass
        except Exception as e:
            print(f"[capture-hide] недоступно ({e}). "
                  f"Поставь pyobjc, либо просто шарь конкретное окно.",
                  file=sys.stderr)


# ---------------------------------------------------------------------------
# СБОРКА И ЗАПУСК
# ---------------------------------------------------------------------------

def main():
    global OLLAMA_MODEL_RUNTIME, INPUT_DEVICE_NAME, WHISPER_MODEL, WHISPER_LANG

    cfg = load_config()
    INPUT_DEVICE_NAME = cfg.get("INPUT_DEVICE_NAME", INPUT_DEVICE_NAME)
    OLLAMA_MODEL_RUNTIME = cfg.get("OLLAMA_MODEL", OLLAMA_MODEL)
    WHISPER_MODEL = cfg.get("WHISPER_MODEL", WHISPER_MODEL)
    WHISPER_LANG = cfg.get("WHISPER_LANG", WHISPER_LANG) or None

    device = find_device(INPUT_DEVICE_NAME)
    print(f"Вход: {sd.query_devices()[device]['name']}")

    print(f"Гружу Whisper '{WHISPER_MODEL}'…")
    model = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")

    app = QApplication(sys.argv)
    bridge = Bridge()
    overlay = Overlay(bridge)
    overlay.show()
    overlay.exclude_from_capture()   # скрыть от захвата экрана (см. оговорки в методе)

    def on_phrase(text: str):
        bridge.heard_signal.emit(text)
        threading.Thread(
            target=ask_ollama,
            args=(text, bridge.answer_signal.emit, lambda _: None),
            daemon=True,
        ).start()

    def audio_worker():
        block_frames = int(SAMPLE_RATE * BLOCK_SECONDS)
        with sd.InputStream(
            device=device,
            channels=2,
            samplerate=SAMPLE_RATE,
            blocksize=block_frames,
            dtype="float32",
            callback=audio_callback,
        ):
            transcription_loop(model, on_phrase)

    threading.Thread(target=audio_worker, daemon=True).start()

    print("Суфлёр запущен. Закрыть — Ctrl+C в терминале.")
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
