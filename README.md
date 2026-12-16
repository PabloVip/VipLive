# VipLive

Convierte canciones en su versión **live mashup** para pinchar:

1. **Intro melódica**: solo la melodía (la intro original o la de la estrofa en bucle)
2. **Voz + melodía**: entra la voz a capela sobre la melodía; el bajo, opcional, en la 2.ª mitad
3. **Tema completo**: entra todo en el «1» de un compás (con la mezcla original)
4. **Final a capela**: solo la voz, y acaba con eco, reverb o fundido

## Uso

Instala la app con `tools/install_mac_app.sh` (queda en Aplicaciones, con icono) y ábrela desde Launchpad o Spotlight; también vale `VipLive.command`. Se pueden soltar canciones sobre el icono del Dock. Arrastra canciones o carpetas a la ventana:
se analizan en cola y aparecen en la lista de la izquierda. Elige una plantilla, escucha,
ajusta y pulsa **Exportar esta** o **Exportar todas**.

- **Espacio**: escuchar / pausa. Clic en la onda: saltar ahí.
- **G**: hace «1» del compás el golpe de bombo más cercano al cursor.
- **Plantillas**: como tus ejemplos, desde el estribillo, Hype (filtro, redoble e impacto),
  solo final a capela, solo entrada a capela. Todo se puede retocar por canción.
- **Rejilla**: la de VipLive (ajustada al bombo) o la de rekordbox, si la canción ya está
  analizada allí. «◀ 1 pulso / 1 pulso ▶» y ×2 / ÷2 para corregir a mano.

### Exportar

- MP3 320, WAV/AIFF 24 bits o FLAC, con las etiquetas y la carátula del original.
- Nombre: `Original (Live Mashup) [BPM].mp3` (opcional la tonalidad Camelot, aproximada).
- Volumen: original, o normalizado a LUFS. Siempre con limitador de pico real a −1 dB.
- **XML para rekordbox** (`VipLive_rekordbox.xml` en la carpeta de salida) con la rejilla y
  hot cues (Intro, Voz, Entra el tema, Estribillos, Final a capela). En rekordbox:
  *Preferencias → Avanzado → Base de datos → rekordbox xml*, elige el archivo y arrastra
  las pistas desde «rekordbox xml» a tu colección.

## Cómo funciona

| Paso | Herramienta |
|---|---|
| Separar voz, batería, bajo y melodía | [Demucs](https://github.com/facebookresearch/demucs) (`htdemucs_ft`), en la GPU del Mac |
| Tempo | rejilla de tempo fijo ajustada a los golpes de batería y bajo, y después al ataque del bombo (±1 ms) |
| «1» del compás | votación entre [beat_this](https://github.com/CPJKU/beat_this), [All-In-One](https://github.com/ssmall256/all-in-one-mlx) y una heurística propia (bombo, cambios de acorde, entradas de instrumentos) |
| Partes de la canción y estribillo | All-In-One (versión para Apple Silicon), con respaldo propio por repetición |
| Rejilla de rekordbox | lectura directa de sus archivos de análisis (`ANLZ0000.DAT`) |
| Tonalidad | perfiles de Temperley sobre croma (aproximada); si el archivo trae la etiqueta, se usa esa |
| Volumen | pyloudnorm (LUFS) + limitador propio de pico real |

Detalles que evitan fallos al pinchar:
- Todas las partes empiezan y acaban en línea de compás: la versión tiene rejilla limpia.
- Los cortes se adelantan 12 ms al golpe y se funden en 6 ms: sin clics ni medio platillo.
- Las sílabas que empiezan antes del «1» (anacrusa) suenan sobre la intro, sin cortarse.
- La voz a capela se limpia de restos de bombo y bajo (paso alto + puerta suave).
- Aviso si la canción cambia de tempo.

Ideas tomadas de [XtendoDJ](https://github.com/mkloviiin/XtendoDJ) (GPL-3.0); el código de
VipLive es propio.

## Instalar de cero

```sh
/opt/homebrew/bin/python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest tests   # pruebas con audio sintético
```
Necesita `ffmpeg` (`brew install ffmpeg`). La primera vez se descargan los modelos (~500 MB).
Las pistas separadas se guardan en `~/Library/Caches/VipLive` (máximo 8 GB; se borran
solas las menos usadas).
