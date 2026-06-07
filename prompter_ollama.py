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

INPUT_DEVICE_NAME = "BlackHole 2ch"

SAMPLE_RATE = 16000
BLOCK_SECONDS = 0.5
SILENCE_THRESHOLD = 0.008
SILENCE_BLOCKS = 3
MIN_SPEECH_BLOCKS = 2

WHISPER_MODEL = "small"
WHISPER_LANG = "ru"

OLLAMA_URL = "http://localhost:11434/api/chat"
OLLAMA_MODEL = "qwen2.5:7b"
MAX_TOKENS = 300

def base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parents[3]
    return Path(__file__).resolve().parent

def load_config():
    cfg_path = base_dir() / "config.json"
    if not cfg_path.exists():
        template = {
            "INPUT_DEVICE_NAME": INPUT_DEVICE_NAME,
            "OLLAMA_MODEL": OLLAMA_MODEL,
            "WHISPER_MODEL": WHISPER_MODEL,
            "WHISPER_LANG": WHISPER_LANG,
        }
        cfg_path.write_text(json.dumps(template, ensure_ascii=False, indent=2))
        print(f"Created {cfg_path}. Adjust settings if needed and run again.",
              file=sys.stderr)
    return json.loads(cfg_path.read_text()) if cfg_path.exists() else {}

SYSTEM_PROMPT = (
    "You are a teleprompter assistant during a live stream conversation. "
    "You receive what the other person said (transcribed from audio, may contain errors). "
    "Give a short, concrete first-person reply that the host can say out loud. "
    "At most 2-3 sentences. No preamble or explanations - just the reply itself."
)

audio_q: "queue.Queue[np.ndarray]" = queue.Queue()

def find_device(name: str) -> int:
    for idx, dev in enumerate(sd.query_devices()):
        if name.lower() in dev["name"].lower() and dev["max_input_channels"] > 0:
            return idx
    raise RuntimeError(
        f"Device '{name}' not found. Run `python -m sounddevice` "
        f"and put the exact name into INPUT_DEVICE_NAME."
    )

def audio_callback(indata, frames, time_info, status):
    if status:
        print(f"[audio] {status}", file=sys.stderr)

    mono = indata.mean(axis=1) if indata.ndim > 1 else indata
    audio_q.put(mono.copy())

def rms(block: np.ndarray) -> float:
    return float(np.sqrt(np.mean(block ** 2)))

def transcription_loop(model: WhisperModel, on_phrase):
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

OLLAMA_MODEL_RUNTIME = OLLAMA_MODEL

def ask_ollama(heard: str, on_token, on_done):
    payload = {
        "model": OLLAMA_MODEL_RUNTIME,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"The other person said: \"{heard}\""},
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
        on_token("[Ollama not running? Check: ollama serve]")
        on_done("")
    except Exception as e:
        on_token(f"[error: {e}]")
        on_done("")

class Bridge(QObject):
    heard_signal = pyqtSignal(str)
    answer_signal = pyqtSignal(str)

class Overlay(QWidget):
    def __init__(self, bridge: Bridge):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        self.setGeometry(60, 80, 520, 240)

        layout = QVBoxLayout()
        layout.setContentsMargins(18, 14, 18, 14)

        self.heard_label = QLabel("Listening to the other party...")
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
        try:
            from AppKit import NSApp, NSWindowSharingNone
            for w in NSApp.windows():
                try:
                    w.setSharingType_(NSWindowSharingNone)
                except Exception:
                    pass
        except Exception as e:
            print(f"[capture-hide] unavailable ({e}). "
                  f"Install pyobjc, or just share a specific window.",
                  file=sys.stderr)

def main():
    global OLLAMA_MODEL_RUNTIME, INPUT_DEVICE_NAME, WHISPER_MODEL, WHISPER_LANG

    cfg = load_config()
    INPUT_DEVICE_NAME = cfg.get("INPUT_DEVICE_NAME", INPUT_DEVICE_NAME)
    OLLAMA_MODEL_RUNTIME = cfg.get("OLLAMA_MODEL", OLLAMA_MODEL)
    WHISPER_MODEL = cfg.get("WHISPER_MODEL", WHISPER_MODEL)
    WHISPER_LANG = cfg.get("WHISPER_LANG", WHISPER_LANG) or None

    device = find_device(INPUT_DEVICE_NAME)
    print(f"Input: {sd.query_devices()[device]['name']}")

    print(f"Loading Whisper '{WHISPER_MODEL}'...")
    model = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")

    app = QApplication(sys.argv)
    bridge = Bridge()
    overlay = Overlay(bridge)
    overlay.show()
    overlay.exclude_from_capture()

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

    print("Prompter running. Stop with Ctrl+C in the terminal.")
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
