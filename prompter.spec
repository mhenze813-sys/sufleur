from PyInstaller.utils.hooks import collect_all

datas, binaries, hiddenimports = [], [], []

for pkg in ("faster_whisper", "ctranslate2", "av", "tokenizers", "onnxruntime"):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception:
        pass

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
    console=False,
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
        "LSUIElement": True,
        "NSHighResolutionCapable": True,
    },
)
