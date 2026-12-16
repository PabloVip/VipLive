# VipLive

Convierte una canción en su versión **live mashup** para pinchar:

1. **Intro melódica**: solo la melodía (la intro original o la de la estrofa en bucle)
2. **Voz + melodía**: entra la voz a capela sobre la melodía; opcionalmente el bajo en la 2.ª mitad
3. **Tema completo**: entra todo en el «1» de un compás
4. **Final a capela**: solo la voz, y se acaba

Separa voz, batería, bajo y melodía con Demucs y detecta BPM y compases para que los cortes caigan a tiempo.

## Uso

Doble clic en `VipLive.app` (o `VipLive.command`), arrastra una canción y pulsa **Exportar versión live**.

- La primera vez descarga el modelo de separación (~300 MB).
- Separar tarda 30–60 s por canción; queda en caché en `~/Library/Caches/VipLive`, así que volver a abrirla es instantáneo.
- Si el «1» del compás no cae bien, usa los botones «◀ 1 pulso / 1 pulso ▶». Si el BPM sale doble o mitad, ×2 / ÷2.

## Instalar de cero

```sh
/opt/homebrew/bin/python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
```
Necesita `ffmpeg` (`brew install ffmpeg`).
