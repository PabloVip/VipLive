#!/bin/zsh
# Construye VipLive.app (con icono, y con su nombre en el Dock y en la barra de menú)
# y la instala en /Applications. Usa el código y el entorno de esta carpeta.
set -e
DIR="${0:A:h:h}"
APP="$DIR/build/VipLive.app"
PY="$DIR/.venv/bin/python"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"

# Icono
TMP=$(mktemp -d)
QT_QPA_PLATFORM=offscreen "$PY" "$DIR/tools/make_icon.py" "$TMP/icon.png"
mkdir "$TMP/VipLive.iconset"
for s in 16 32 128 256 512; do
  sips -z $s $s "$TMP/icon.png" --out "$TMP/VipLive.iconset/icon_${s}x${s}.png" >/dev/null
  sips -z $((s*2)) $((s*2)) "$TMP/icon.png" --out "$TMP/VipLive.iconset/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$TMP/VipLive.iconset" -o "$APP/Contents/Resources/VipLive.icns"
cp "$TMP/icon.png" "$DIR/viplive/assets/icon.png"

# El intérprete de Python va dentro de la app: así macOS la muestra como «VipLive»
# (con el binario de Homebrew saldría «Python» con su icono).
HOME_PY=$(sed -n 's/^executable = //p' "$DIR/.venv/pyvenv.cfg")
FW_REAL=$(cd "$(dirname "$HOME_PY")/.." && pwd -P)           # .../Python.framework/Versions/3.12
OPT_FW="/opt/homebrew/opt/python@3.12/Frameworks/Python.framework/Versions/3.12"
cp "$FW_REAL/Resources/Python.app/Contents/MacOS/Python" "$APP/Contents/MacOS/python"
# que enlace con la ruta estable de Homebrew (sobrevive a «brew upgrade»)
install_name_tool -change "$FW_REAL/Python" "$OPT_FW/Python" "$APP/Contents/MacOS/python" 2>/dev/null || true

cat > "$APP/Contents/MacOS/VipLive" <<SH
#!/bin/zsh
DIR="$DIR"
if [ ! -x "\$DIR/.venv/bin/python" ]; then
  osascript -e 'display alert "VipLive" message "No encuentro la carpeta de VipLive en $DIR."'
  exit 1
fi
cd "\$DIR"
export PATH="/opt/homebrew/bin:/usr/local/bin:\$PATH"   # ffmpeg (Homebrew)
export __PYVENV_LAUNCHER__="\$DIR/.venv/bin/python"   # usa el entorno del proyecto
export PYTORCH_ENABLE_MPS_FALLBACK=1
exec "\${0:A:h}/python" "\$DIR/main.py" "\$@"
SH
chmod +x "$APP/Contents/MacOS/VipLive"

cat > "$APP/Contents/Info.plist" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>VipLive</string>
  <key>CFBundleDisplayName</key><string>VipLive</string>
  <key>CFBundleIdentifier</key><string>local.viplive</string>
  <key>CFBundleExecutable</key><string>VipLive</string>
  <key>CFBundleIconFile</key><string>VipLive</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>0.2</string>
  <key>LSMinimumSystemVersion</key><string>12.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>CFBundleDocumentTypes</key><array><dict>
    <key>CFBundleTypeName</key><string>Audio</string>
    <key>CFBundleTypeRole</key><string>Viewer</string>
    <key>LSItemContentTypes</key><array><string>public.audio</string></array>
  </dict></array>
</dict></plist>
PL
codesign --force --deep -s - "$APP" 2>/dev/null
rm -rf "$TMP"

rm -rf /Applications/VipLive.app
cp -R "$APP" /Applications/
touch /Applications/VipLive.app
echo "Instalada en /Applications/VipLive.app"
