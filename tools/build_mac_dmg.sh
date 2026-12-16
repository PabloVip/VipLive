#!/bin/zsh
# Crea dist/VipLive.dmg: la app completa, sin depender de la carpeta del proyecto.
# En el Mac donde se instale hace falta ffmpeg (brew install ffmpeg); los modelos se
# descargan solos la primera vez que se analiza una canción.
set -e
DIR=$(cd "$(dirname "$0")/.." && pwd)
cd "$DIR"
TMP=$(mktemp -d)
.venv/bin/python tools/make_icon.py "$TMP/icon.png" 2>/dev/null || cp viplive/assets/icon.png "$TMP/icon.png"
mkdir -p "$TMP/VipLive.iconset"
for s in 16 32 128 256 512; do
  sips -z $s $s "$TMP/icon.png" --out "$TMP/VipLive.iconset/icon_${s}x${s}.png" >/dev/null
  sips -z $((s*2)) $((s*2)) "$TMP/icon.png" --out "$TMP/VipLive.iconset/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$TMP/VipLive.iconset" -o "$TMP/VipLive.icns"
VIPLIVE_ICNS="$TMP/VipLive.icns" .venv/bin/pyinstaller --noconfirm --clean \
  --workpath build/pyinstaller --distpath dist tools/viplive.spec
codesign --force --deep -s - dist/VipLive.app          # firma local (sin cuenta de Apple)
.venv/bin/python tools/fix_record_hashes.py dist/VipLive.app   # la firma cambia las librerías
codesign --force -s - dist/VipLive.app                 # sellar de nuevo (solo por fuera)
codesign --verify --deep --strict dist/VipLive.app
rm -f dist/VipLive.dmg
hdiutil create -volname VipLive -srcfolder dist/VipLive.app -ov -format UDZO dist/VipLive.dmg >/dev/null
du -sh dist/VipLive.app dist/VipLive.dmg
