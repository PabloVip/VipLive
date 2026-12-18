# VipLive

Convierte canciones en su versión **live mashup** para pinchar:

1. **Intro melódica**: solo la melodía (la intro original o la de la estrofa en bucle)
2. **Voz + melodía**: entra la voz a capela sobre la melodía; el bajo, opcional, en la 2.ª mitad
3. **Tema completo**: entra todo en el «1» de un compás (con la mezcla original)
4. **Final a capela**: solo la voz, y acaba con eco, reverb o fundido

## Uso

Instala la app con `tools/install_mac_app.sh` (queda en Aplicaciones, con icono) y ábrela
desde Launchpad o Spotlight; también vale `VipLive.command`.

Para otro Mac, `tools/build_mac_dmg.sh` crea `dist/VipLive.dmg` con la app completa (no
necesita esta carpeta ni Python). En ese Mac hace falta ffmpeg (`brew install ffmpeg`) y
la primera canción tarda más porque se descargan los modelos (unos 1,35 GB, con su
porcentaje en la lista; si no hay internet lo dice y se puede reintentar). Como no está firmada con
una cuenta de Apple, la primera vez hay que abrirla con clic derecho → Abrir.

1. **Suelta canciones** (o carpetas) en la ventana o sobre el icono del Dock. Se preparan
   en cola y aparecen en la lista de la izquierda.
2. **Elige un estilo**: Hype (por defecto), Clásico (como tus ejemplos), Estribillo,
   Solo final o Solo entrada.
3. **Escucha**: pulsa una parte o la onda para ir a ella.
4. **Exporta**: elige carpeta y formato abajo y pulsa **Exportar** (o **Exportar todas**).
   La canción que se está guardando lleva una ruedita en la lista («Exportando…») y la
   **×** junto a «Exportando 2 de 5…» cancela: la que se está guardando termina (cada
   archivo se escribe aparte y se mueve a su sitio al acabar, así que nunca queda uno a
   medias) y las demás no se exportan.

Lo demás está en **Ajustes** (⌘,): compases de cada parte, efectos, ambiente en la voz,
BPM y el «1» del compás, volumen y qué poner en el nombre del archivo.

La lista de canciones y lo que hayas tocado en cada una se guarda solo: al volver a abrir
la app sigue como la dejaste. Con clic derecho en una canción puedes verla en el Finder o
quitarla; la papelera de arriba quita las ya exportadas o vacía la lista.

**Extended** (estilo aparte): como los extended de las pools (16 pares edit/original del
USB del DJ, alineados compás a compás): 8 compases de intro nueva y **la canción entera
hasta su propio final**. La intro es un bucle de 4 compases del instrumental (batería,
bajo y melodía, sin la voz) de un estribillo —el último que tiene todo a su nivel; en las
referencias el bucle sale de un estribillo o de la mitad del tema, y 12 de 13 no empiezan
con un compás de batería sola—, y la voz entra en el compás 8, como en el original (lo que
había antes de que cante se cambia por la intro). El final es el del tema (16 de 16
llegan a su último compás y 14 no añaden nada): solo si tras la última voz quedan menos de
4 compases con batería, se repiten 4 compases de ritmo justo después (en la frase; así lo
hacen 2 de 16) y sigue el final propio. Así dura unos 10 s más que el original, como los de
referencia. Si la canción ya trae 8 compases con ritmo antes de la voz, se respeta su
intro. Con «Final instrumental» de más de 0 compases (Ajustes) vuelve el final de DJ de
antes: la canción hasta que acaba la voz y esos compases de instrumental. Se exporta como
« (Extended)». Con «También la versión Extended» (Ajustes → Al exportar) cada live
mashup sale también en extended.

**Corta** (short edit, como las de las DJ pools), dos estilos junto a «Corta»:
- **Seguida** (de serie): como las cortas de las pools (7 de 8 recortadas no tienen ningún
  salto; Mi Lova 8+28+8, Tamo Loco 8+40+8, Sufriendo 8+28+8): 8 compases de batería y bajo
  (del arranque del bloque), un bloque seguido de 28 a 40 compases que empieza donde el
  tema está a tope (batería, bajo y voz a su nivel, en la frase de 4 de los estribillos) y
  acaba en un final de frase justo antes de una bajada (el compás siguiente pierde el bombo
  o el bajo; si no hay, al final de un estribillo o a los 32), y 8 compases de batería y
  bajo. 44–56 compases: 1:25–2 min.
- **Con salto**: 8 compases de intro con ritmo, la 1.ª estrofa y el 1.er estribillo, un
  salto al último estribillo y 8 compases de final instrumental: se quitan la 2.ª estrofa,
  el puente y los estribillos repetidos. El salto se hace en una línea de compás, en el
  sitio (entre los inicios de frase de 4 compases) donde menos se nota: se compara la
  armonía de cada pulso para que lo que suena después del salto sea lo mismo que venía en
  el original. En Ajustes se eligen los estribillos (1, 2 o 3) y hay un botón para escuchar
  el salto.

Las dos se exportan como « (Short Edit)» y el final de lo cantado se arrastra en las dos.

**Open Show** (4.º tipo del selector, para abrir la sesión o el show; 18 open shows del USB
medidos): una intro de 16 compases (de 8 a 32, se arrastra su borde) con **el estribillo
del propio tema**: la 1.ª mitad, la voz y los pads o acordes sin batería ni bajo (con un
paso alto suave); la 2.ª, entran el bajo y los charles (la batería con un paso alto a
2 kHz: sin bombo; en las referencias el bombo suena en el 20 % de la intro y la voz en el
88 %). Los 2 últimos compases, una subida; el último pulso, un parón; y el **drop**: el tema
entero, con bombo y bajo de golpe, desde un compás fuerte (el primero con bombo y bajo a su
nivel, en la frase de 4; en las referencias entra en su compás 0, 2, 4–5, 9 o 16), y
seguido hasta su propio final, sin final de DJ. La intro va unos 3 dB por debajo del tema
(mediana de las referencias: −3,0). Se exporta como « (Open Show)», a la lista
`OPEN SHOW` del XML, con E = el principio y A = el drop.

**Volumen del Extended, la Corta y el Open Show**: el del original, como los de las pools
(el tema idéntico al original: +0,04 dB de mediana y picos por encima de 0 dBTP). El tema
no se normaliza ni pasa por el limitador; lo nuevo (intro, final, subida) se limita al
pico real del original (entre −1 y 0 dBTP). El volumen de Ajustes (LUFS) vale para los
live mashups y los mashups.

**Volumen de las partes**: la intro, la voz con melodía y el final a capela se suben al
nivel que tienen en los live mashups hechos a mano (la intro unos 5 dB por debajo del
tema). Se quita en Ajustes → «Igualar el volumen».

**Efectos** (en Ajustes, cada uno con su botón para escucharlo):

- Intro: batería (en la 2.ª mitad o en toda la intro, sacada del arranque del tema) para
  cuadrar la mezcla, que al entrar la voz se puede cortar o dejar que siga 1 o 2 compases
  apagándose con un filtro (como en las Hype Intro), la voz que entra sola 1 o 2 compases
  (sin melodía ni bajo) y melodía filtrada que se abre hasta que entra la voz.
- Hype sigue lo medido en tus Hype Intro: intro sin filtrar con batería, que se apaga al
  entrar la voz mientras esta suena sola un compás, redoble de menos a más y el tema
  entra limpio, sin golpe de platillo (se pueden activar en Ajustes).
- Cuando entra el tema: preparación de 1, 2 o 4 compases (redoble de caja sacado de la
  propia canción, subida de ruido, filtro que quita los graves o repetición de la voz),
  silencio en el último pulso y golpe de platillo en el «1». La voz entra siempre seca.
- Final: eco que repite la última palabra, reverb, frenazo de vinilo o fundido, y
  ambiente (reverb y eco) en la voz del final a capela.

- **Espacio**: escuchar / pausa. **G**: hace «1» del compás el golpe de bombo más cercano
  al cursor. **⌘O**: añadir canciones. **⌘E**: exportar. **⇧⌘E**: exportar todas.
  **↑ / ↓**: canción anterior / siguiente. **1–5**: estilos de live. **X**: Live Mashup →
  Extended → Corta → Open Show. **O**: versión ↔ original. **V**: onda ↔ pistas. **M**: escuchar la mezcla con la siguiente. **⌘Z / ⇧⌘Z**: deshacer / rehacer. **?** (o el botón «?» junto a Ajustes): todos
  los atajos y gestos en una hoja.
- **Escuchar la mezcla** (botón «Mezcla» entre dos canciones de la lista, clic derecho →
  «Escuchar la mezcla con la siguiente», o **M** con la abierta): el final de una versión
  y la intro de la siguiente a la vez, cuadradas a compás y frase (8 compases o lo que
  dure el final o la intro, lo más corto), como en rekordbox: la siguiente entra sin
  graves, en la mitad se cambian los graves y la primera se apaga. Si el tempo es
  distinto, la siguiente se acelera o frena como en un plato sin Master Tempo (cambia un
  poco el tono); con más de un 8 % de diferencia avisa. También dice si los tonos casan
  (rueda Camelot). **Espacio** la pausa, **Esc** la cierra y la canción sigue donde estaba.
  La siguiente es la siguiente canción: un mashup (sale justo debajo de la canción de su
  voz) no corta la mezcla, se salta.
- **Inicio y Fin** (recortar la versión): dos marcas en la onda que se arrastran, con imán
  a las líneas de compás (con **⇧**, de 4 en 4 compases); también clic derecho en la onda →
  «Empezar aquí» / «Acabar aquí», **⌥ + clic** (Inicio) y **⌥⇧ + clic** (Fin), o las teclas
  **I** y **F** donde está el cursor. Lo de fuera se ve apagado, la escucha se para en el
  Fin y el chip de duración dice lo que dura recortada; el tiempo de abajo también cuenta
  la versión recortada, la que se exporta (desde el Inicio, «−0:04» antes de él, sobre lo
  que dura recortada), mientras la onda y las pistas siguen enteras. Sin recorte, las
  marcas son una pestañita en cada punta (no tapan el «1» de la regla) y al pasar el
  ratón se ven enteras. «Quitar recorte» (o ⌘Z) la deja entera. Se corta en la línea de compás (el Fin, 12 ms antes del golpe siguiente y con un
  fundido de 6 ms: sin clic) y el archivo exportado, la rejilla y los hot cues del XML
  empiezan en el Inicio (si el Inicio cae a mitad de una parte, su cue pasa al principio).
  Se guarda en compases: el Inicio contado desde el principio y el Fin desde el final, así
  al cambiar los compases de la intro el Fin sigue en el mismo sitio de la música; al
  cambiar de estilo se quita. Es de cada canción: no se copia con «Aplicar a todas». Vale
  también en el Extended, la Corta y los mashups.
- **Vista de pistas** (Onda | Pistas, junto al zoom, o **V**): la versión como en la
  Playlist de FL Studio, con la regla de compases y una fila para la intro, la voz, el
  tema y el final (en un mashup: intro, voz de A, entra B y final), cada parte como un clip
  con su trozo de onda; pulsar un clip lo escucha desde su inicio. Debajo, si está
  activado «Stems», dónde suenan la voz, la batería, el bajo y la melodía, con las capas de
  efectos más claras (batería de la intro y cómo se apaga, redoble, cola del final). Usa
  el mismo zoom que la onda, el Inicio y el Fin también se ven y se arrastran ahí, y la app
  recuerda la vista elegida. (Nombres: **pistas** es esta vista, como las pistas de la
  Playlist de FL Studio; **stems** son la voz, la batería, el bajo y la melodía separadas,
  como se dice entre DJ: el interruptor «Stems» de esta vista, «Separar en stems» y
  «También los stems» al exportar.)
- **Alargar y acortar las partes arrastrando** (como recortar un clip en FL Studio): al pasar
  el ratón por el borde de un clip (en las pistas) o de una parte (en la cinta de arriba de
  la onda) sale un agarre; se arrastra con imán a las líneas de compás (con **⇧**, la parte
  queda en múltiplos de 4 compases). Mientras se arrastra se ve dónde quedan las partes y
  «Intro · 16 comp. · 0:44»; al soltar se vuelve a montar (un clic sin arrastrar escucha
  desde ahí). Cada arrastre se deshace con **⌘Z** y los pasos de Ajustes siguen valiendo
  (enseñan lo arrastrado).
  - Una parte arrastrada hasta 0 compases (la intro, o la voz del live detrás de la intro)
    desaparece, pero deja un clip plegado en su fila (al principio para la intro, donde
    entra el tema para la voz; la intro, también en la cinta de la onda): se arrastra a la
    derecha para ponerla otra vez.
  - El borde derecho de una parte la alarga o la acorta y lo de después se desplaza (intro,
    tema del extended y de la corta, final, la voz de A en un mashup). En el Extended y el
    Open Show, que acaban con el final propio del tema, el borde derecho del tema solo lo
    acorta (se corta antes y se apaga en 2 pulsos; los 4 compases de ritmo que se añaden
    solos al final van solo con el final entero). En el Open Show, el borde derecho de la
    intro (de 4 compases como poco).
  - Entre dos partes seguidas en la canción (Voz | Tema | Final a capela del live) se mueve
    el punto donde se pasa de una a otra: más final a capela es menos tema.
  - El borde izquierdo de la Voz (o del Tema del extended) hace que empiece más tarde en la
    canción, y la intro cubre lo que falta.
  - Los compases de la intro y del final son del estilo (se copian con «Aplicar a todas»);
    dónde empieza y acaba lo cantado, los compases a capela y el final de la corta (y del
    tema del extended), de cada canción. Al cambiar de estilo se vuelve a lo de ese estilo.
  - El salto de la corta, dónde entra B en un mashup y el principio o el final de una
    versión que empieza o acaba con la canción no se arrastran: para eso están el Inicio
    y el Fin, que siguen contados desde su borde (alargar la intro deja ver esos compases
    de más; alargar el final mueve el Fin con él).
- **Comparar con el original** (Versión | Original, junto al botón de escuchar): salta a la
  canción original en el mismo momento musical, y al volver, a ese punto de la versión.
- **Arrastrar a rekordbox**: una canción ya exportada se arrastra desde la lista a
  rekordbox, al Finder o a cualquier app. Con clic derecho, «Mostrar la versión exportada».
  Al terminar una exportación con la app en segundo plano, su icono salta en el Dock.
- **Rejilla**: la de VipLive (ajustada al bombo) o la de rekordbox, si la canción ya está
  analizada allí. Se corrige a mano con los botones de pulso y ×2 / ÷2.

- **Mashup de dos canciones** (clic derecho en una canción → «Mashup con…» → la otra): la
  voz de la primera sobre la base (batería, bajo y melodía) de la segunda, cuadradas a
  tempo, tono y frase. Sale en la lista como «A x B (Mashup)» y se escucha, se ve y se
  exporta como cualquier versión. Debajo del título: cambiar cuál pone la voz (⇄), qué
  pasa después («Entra la base con su voz» o «Solo esta voz»), desde dónde canta la voz
  (cuando empieza a cantar o el estribillo) y el tempo (el de la base o el de la voz).
  Lo de serie sale de medir los 10 mashups de ejemplo:
  - 8 compases de base sin voz al principio (8 de 10).
  - Después la voz de A sobre la base de B, y luego **B entera con su propia voz** hasta el
    final (así acaban los 5 de 5 en los que se pudo comprobar con los originales; A suena
    de 16 a 32 compases, hasta el final de su primer estribillo). B entra en su estribillo,
    con su anacrusa, y la voz de A se apaga medio pulso después.
  - Tempo: el de la base, y la voz se estira (solo a capela suena mucho mejor que estirar
    batería y bajo); con más de un 12 % de diferencia avisa. Si los tempos son el doble o la
    mitad, se cuadra a medio o doble tiempo.
  - Tono: si las tonalidades no casan en la rueda Camelot, la voz se sube o baja hasta
    3 semitonos a la tonalidad compatible más cercana (en los ejemplos, 4 de 5 van en la
    misma tonalidad y el otro lleva la voz transportada). Si ninguna queda a 3 o menos, no
    se transporta y avisa.
  - Volumen: la voz 2,4 LU por debajo de la base (mediana de los ejemplos, de −0,4 a −5,9).
  - La voz se estira por tramos, compás a compás contra la rejilla de B, así cae en su sitio
    también con tempo variable (en las pruebas, a menos de 5 ms de cada «1»).
  - Al exportar: `A x B (Mashup) [BPM].mp3` con la carátula de A, el tempo y la tonalidad
    de la base, y en el XML de rekordbox con su rejilla y hot cues (E = Intro, A = Voz y
    luego Estribillo, Entra B, Final).

La interfaz está hecha con Qt Quick (`viplive/qml/`) con estilo cristal: el fondo toma los
colores de la carátula de la canción. Con carátulas muy claras (blanca, amarilla) se
oscurece (los colores de las manchas no pasan de una luminancia y un velo apaga la
carátula clara) para que los textos blancos sigan pasando de 4,5:1 (WCAG AA). Los avisos
salen arriba, sin tapar los controles.

### Exportar

- MP3 320, WAV/AIFF 24 bits o FLAC, con las etiquetas y la carátula del original (título,
  artista, álbum, carátula), el BPM y la tonalidad de la versión. No pasa lo que ponen las
  DJ pools: el comentario (su URL o la tonalidad y energía de Mixed In Key del original),
  el «Mix Name» (TIT3) ni ninguna etiqueta cuyo valor sea una URL. El comentario queda
  vacío.
- Nombre: `Original (Live Mashup) [BPM].mp3`. Los live mashup llevan además la tonalidad
  Camelot (`[8A]`) si la del original es fiable (de su etiqueta o su nombre, p. ej. de
  Mixed In Key), como el 61 % de los Live de una biblioteca real; con «Tonalidad en el
  nombre» la llevan todos, también con la detectada (aproximada).
- El nombre (y el título) sale limpio del original: sin sus etiquetas de BPM y tonalidad
  (`[81] [10B]`, `(100 Bpm)`, `4A - `, `- 9A`, `… Mashup 88Bpm)`) ni lo que añaden las
  pools y los renombradores (`[None]`, `[Reggaeton]`, `[89-123]`, `(Boxremixes)`,
  `[LOW-QL]`, `085 - Artista - …`, `@usuario`). Lo que es del título se queda:
  `(Remix)`, `(feat. X)`, `(Original Mix)`, `A x B`.
- Volumen: original, o normalizado a LUFS, con limitador de pico real a −1 dB (los live
  mashups y los mashups). El Extended, la Corta y el Open Show, al volumen del original
  (ver arriba).
- **XML para rekordbox** (`VipLive_rekordbox.xml` en la carpeta de salida) con la rejilla
  (con tempo variable, una marca de tempo por compás) y los hot cues en los pads como se
  usan en el XDJ (sacado de los cues de una biblioteca real, 511 pistas: A+E o solo A,
  1–2 pads por pista):
  - **E** = el principio de la versión (compás 1, «Intro»).
  - **A** = donde entra la voz o el tema al acabar la intro: «Voz» en el live y el mashup,
    «Entra el tema» en la extended y la corta. Sin intro (o con el Inicio después de
    ella) A es el compás 1, como E.
  - **B, C, D** = los siguientes en orden de tiempo: las partes («Entra el tema»,
    «Entra B», «Último estribillo», «Final…») y, si sobran pads, los estribillos.
    Como mucho 5; un estribillo nunca va en E.
  - Una sola **memory cue**, en el compás 1: con *Auto Cue* en MEMORY la pista se carga
    ahí.
  - Listas: una carpeta «VipLive» con una lista por tipo (`LIVE`, `EXTENDED`, `CORTA`,
    `OPEN SHOW`, `MASHUP`, `ACAPELLA`, `INSTRUMENTAL`, `STEMS`) y `Fechas/DD-MM-AAAA` con lo
    exportado cada día. Se rehacen en cada exportación sin duplicar pistas.

  En rekordbox: *Preferencias → Avanzado → Base de datos → rekordbox xml*, elige el
  archivo y arrastra las pistas o las listas desde «rekordbox xml» a tu colección.
- **Stems** (voz, batería, bajo y melodía por separado): con clic derecho en una canción →
  «Separar en stems», o con «También los stems» (Ajustes → Al exportar) al exportar cada versión,
  sale la canción entera en cuatro archivos: `Canción (Vocals) [BPM]`, `(Drums)`,
  `(Bass)` y `(Melody)`, los nombres de Serato DJ, en inglés como «Acapella» e
  «Instrumental» (es como los ven los DJ en las pools; «Vocals» y no «Acapella» porque
  es la voz tal cual sale de la separación, para que las cuatro sumen la canción). Van
  en la carpeta `Canción (Stems)` dentro de la de salida (una carpeta por canción no
  tapa las versiones y se arrastra entera a rekordbox, Serato o Traktor), con el tempo
  y el tono de la versión, sus etiquetas, la carátula y su entrada en el XML de
  rekordbox con la rejilla, así cuadran al cargarlas en varios platos. El volumen no se
  iguala pista a pista: las cuatro llevan la misma ganancia (la que pone la mezcla al
  volumen elegido) y el mismo limitador (el de la mezcla), y si aun así alguna pasa de
  −1 dB se bajan las cuatro por igual; así juntas suenan como la canción. Si ya existen,
  las cuatro nuevas llevan el mismo « (1)».

## Cómo funciona

| Paso | Herramienta |
|---|---|
| Separar la voz | Mel-Band RoFormer «Kim Vocal 2» ([pesos](https://huggingface.co/KimberleyJSN/melbandroformer), MIT; código de [ZFTurbo](https://github.com/ZFTurbo/Music-Source-Separation-Training), MIT), en la GPU del Mac: a capelas con muchos menos restos de instrumentos (SDR de la voz 11,0 dB frente a 8,3 de Demucs en el banco Multisong de MVSEP) |
| Separar batería, bajo y melodía | [Demucs](https://github.com/facebookresearch/demucs) (`htdemucs_ft`) sobre el instrumental; la melodía es lo que queda, así los cuatro stems suman la canción |
| Tempo | rejilla de tempo fijo ajustada a los golpes de batería y bajo, y después a donde empieza el golpe del bombo (±1 ms; en los bombos con barrido de tono, como los 808, el grave llega 10–40 ms más tarde y la línea no se va con él). Si la canción se tocó sin claqueta y el tempo se mueve (≥ 13 ms de deriva), la rejilla sigue los pulsos reales de beat_this pegados al bombo, compás a compás. El tempo se pliega a 76–152 BPM, salvo los temas de 152–162 (dembow rápido, hard techno), que salían a la mitad: si queda en 76–81 y los pulsos de beat_this van al doble, se dobla (en 298 pistas del USB del DJ con BPM fiable —el del nombre igual al de rekordbox—, errores de octava del 8,1 % al 1,0 %) |
| «1» del compás | votación entre [beat_this](https://github.com/CPJKU/beat_this), [All-In-One](https://github.com/ssmall256/all-in-one-mlx) y una heurística propia (bombo, cambios de acorde, entradas de instrumentos) |
| Partes de la canción y estribillo | All-In-One (versión para Apple Silicon), con respaldo propio por repetición |
| Dónde empieza a cantar | la voz separada: el primero de dos compases seguidos con voz (más del 15 % del compás) a menos de 12 dB de su nivel habitual (percentil 90 por compás). Un susurro o un resto de la separación a −20/−37 dB ya no cuenta (Columbia empezaba en el compás 0 y canta en el 4, como entran los extended de referencia). Vale para todos los estilos; dónde acaba de cantar no cambia |
| Rejilla de rekordbox | lectura directa de sus archivos de análisis (`ANLZ0000.DAT`) |
| Tonalidad | perfiles de Temperley sobre croma (aproximada); si el archivo trae la etiqueta, se usa esa |
| Volumen | pyloudnorm (LUFS) + limitador propio de pico real |

Detalles que evitan fallos al pinchar:
- Todas las partes empiezan y acaban en línea de compás: la versión tiene rejilla limpia.
- Los cortes se adelantan 12 ms al golpe y se funden en 6 ms: sin clics ni medio platillo.
- Las sílabas que empiezan antes del «1» (anacrusa) suenan sobre la intro, sin cortarse.
- La voz a capela se limpia de restos de bombo y bajo (paso alto + puerta suave).
- Tempo variable: los cortes y bucles siguen los compases reales (cada uno dura lo suyo) y el
  XML de rekordbox lleva una marca de tempo en cada compás donde cambia, para que la
  rejilla cuadre también allí.

Ideas tomadas de [XtendoDJ](https://github.com/mkloviiin/XtendoDJ) (GPL-3.0); el código de
VipLive es propio.

## Instalar de cero

```sh
/opt/homebrew/bin/python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest tests   # pruebas con audio sintético
```
Las mismas pruebas corren solas en GitHub Actions (`.github/workflows/tests.yml`, en Linux y
sin modelos) con cada push y cada PR.

Necesita `ffmpeg` (`brew install ffmpeg`). La primera vez se descargan los modelos (~1,35 GB,
ver `viplive/models.py`): el modelo de voz (913 MB, fijado a la revisión con licencia MIT) y
Demucs htdemucs_ft de Hugging Face (`~/.cache/huggingface`),
beat_this en `~/.cache/torch/hub/checkpoints` y All-In-One en `~/.cache/all-in-one-mlx`.
Después todo funciona sin conexión.
Los stems separados se guardan en `~/Library/Caches/VipLive` (máximo 8 GB; se borran
solas las menos usadas).
