# Receta de PyInstaller para la app de Mac independiente (no necesita la carpeta del
# proyecto). Se usa desde tools/build_mac_dmg.sh.
import os
from PyInstaller.utils.hooks import collect_all

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
datas = [(os.path.join(ROOT, "viplive", "qml"), "viplive/qml"),
         (os.path.join(ROOT, "viplive", "assets"), "viplive/assets")]
binaries, hidden = [], ["viplive.waveitem", "viplive.covers", "viplive.selftest",
                        "viplive.models", "viplive.voice", "viplive.mbr",
                        "viplive.mbr.mel_band_roformer", "viplive.mbr.attend", "packaging"]
for pkg in ("demucs", "beat_this", "allin1_mlx", "mlx", "natten_mlx", "mlx_audio_io",
            "mlx_spectro", "librosa", "pyloudnorm", "soundfile", "mutagen", "einops",
            "rotary_embedding_torch", "julius", "openunmix", "dora", "torchaudio",
            "omegaconf", "antlr4", "hydra", "safetensors", "huggingface_hub", "hf_xet",
            "certifi"):
    try:
        d, b, h = collect_all(pkg)
        datas += d; binaries += b; hidden += h
    except Exception as e:
        print("no se pudo recoger", pkg, e)

a = Analysis([os.path.join(ROOT, "main.py")], pathex=[ROOT], binaries=binaries, datas=datas,
             hiddenimports=hidden, excludes=["tkinter", "matplotlib", "IPython", "jupyter"],
             noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="VipLive", console=False,
          argv_emulation=False, codesign_identity=None)
coll = COLLECT(exe, a.binaries, a.datas, name="VipLive")
app = BUNDLE(coll, name="VipLive.app", icon=os.environ.get("VIPLIVE_ICNS"),
             bundle_identifier="local.viplive",
             info_plist={"CFBundleShortVersionString": "1.0", "NSHighResolutionCapable": True,
                         "LSMinimumSystemVersion": "13.0",
                         "CFBundleDocumentTypes": [{"CFBundleTypeName": "Audio",
                                                    "CFBundleTypeRole": "Viewer",
                                                    "LSItemContentTypes": ["public.audio"]}]})
