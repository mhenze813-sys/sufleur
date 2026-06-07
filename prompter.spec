# PyInstaller spec для AI-суфлёра.
# Сборка:  pyinstaller prompter.spec
#
# Учитывает три типичные проблемы:
#   1. faster-whisper / ctranslate2 — нужны все бинарники и данные
#   2. av (PyAV, тянется faster-whisper) — нативные библиотеки
#   3. macOS требует NSMicrophoneUsageDescription для доступа к звуку

from PyInstaller.utils.hooks import collect_all

datas, binaries, hiddenimports = [], [], []

for pkg in ("faster_whisper", "ctranslate2", "av", "tokenizers", "onnxruntime"):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception:
        pass  # пакет может отсутствовать — не критично

block_cipher = None

a = Analysis(
    ["prompter.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    cipher=block_cipher,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Prompter",
    debug=False,
    strip=False,
    upx=False,
    console=False,          # без окна терминала
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="Prompter",
)

app = BUNDLE(
    coll,
    name="Prompter.app",
    bundle_identifier="com.local.prompter",
    info_plist={
        "NSMicrophoneUsageDescription":
            "Приложению нужен доступ к аудиоустройству для распознавания речи собеседника.",
        "LSUIElement": True,        # без иконки в Dock (фоновое окно-оверлей)
        "NSHighResolutionCapable": True,
    },
)
