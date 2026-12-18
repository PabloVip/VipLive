# VipLive

App para Mac que convierte tus canciones en **versiones de DJ** listas para pinchar:

- **Live Mashup**, en seis estilos: Hype, Clásico, Hype Intro, Estribillo, Solo final y
  Solo entrada (el Clásico y la Hype Intro tienen variantes).
- **Extended**: intro de DJ y la canción entera hasta su final.
- **Corta** (short edit): **Seguida** o **Con salto**.
- **Mashups de dos canciones**: «Voz de A sobre B» o «Primero A, luego B», con rampa de
  tempo si los BPM están lejos.
- **Mashups de tres canciones**: seguidas o «Una base, dos voces».
- **Transición**: una edición corta para cambiar de BPM en la sesión.
- **Stems**: voz, batería, bajo y melodía por separado.

Todo se exporta listo para **rekordbox**: nombre limpio, etiquetas, carátula, rejilla y
hot cues en un XML. Las recetas no son inventadas: salen de medir compás a compás cientos
de edits profesionales de la biblioteca de un DJ (lives, extended, cortas, Hype Intro,
mashups y transiciones de las DJ pools) contra sus canciones originales.

## Instalar

- **En tu Mac, desde el código**: `tools/install_mac_app.sh` crea la app y la deja en
  Aplicaciones, con icono (ábrela desde Launchpad o Spotlight). También vale
  `VipLive.command`. Antes hay que preparar el entorno (ver [Desarrollo](#desarrollo)).
- **Para otro Mac**: `tools/build_mac_dmg.sh` crea `dist/VipLive.dmg` con la app completa
  (no necesita esta carpeta ni Python).

En el Mac donde se usa hace falta **ffmpeg** (`brew install ffmpeg`). La primera canción
tarda más porque se descargan los modelos (unos **1,35 GB**, con su porcentaje en la
lista; si no hay internet lo dice y se puede reintentar). Después funciona sin conexión.
Como la app no está firmada con una cuenta de Apple, la primera vez hay que abrirla con
**clic derecho → Abrir**.

## Empezar

1. **Suelta canciones** (o carpetas) en la ventana o sobre el icono del Dock, o pulsa ⌘O.
   Se preparan en cola y aparecen en la lista de la izquierda.
2. **Elige el tipo y el estilo**: Live Mashup (Hype de serie), Extended o Corta; las
   variantes salen junto al selector de tipo.
3. **Escucha y ajusta**: pulsa una parte o la onda para ir a ella, y arrastra los bordes
   de las partes si quieres otra duración.
4. **Exporta**: elige carpeta y formato abajo y pulsa **Exportar** (o **Exportar todas**).

Lo demás está en **Ajustes** (⌘,). La lista y lo que hayas tocado en cada canción se
guarda solo: al volver a abrir la app sigue como la dejaste.

## Qué puedes hacer

### Tipos y estilos

| | |
|---|---|
| **Hype** | Intro con ritmo que se apaga al entrar la voz, redoble y el tema entra limpio; final a capela con eco. |
| **Clásico** | Como los live de las pools: intro de melodía y ritmo, a capela, el tema recortado y final a capela. Variantes **Corto · Normal · Largo** (cuánto tema queda). |
| **Hype Intro** | 8 compases de batería y bajo del estribillo y la canción original entera. Variantes **Normal · Intro de 4 · Final a capela · Extendida** (repite el 1.er estribillo). |
| **Estribillo** | Entra y acaba con el estribillo. |
| **Solo final** | El tema y un final a capela. |
| **Solo entrada** | Intro, entrada a capela y el tema, sin final a capela. |
| **Extended** | 8 compases de intro (un bucle del instrumental) y la canción entera hasta su final. |
| **Corta · Seguida** | 8 compases de ritmo, un bloque seguido del tema (28–40 compases) y 8 de ritmo. |
| **Corta · Con salto** | 1.ª estrofa y 1.er estribillo, salto al último estribillo y final instrumental. |

### Editar la versión

- **Alargar y acortar las partes arrastrando** sus bordes, como recortar un clip en FL
  Studio: en la cinta de arriba de la onda o en los clips de la vista de pistas. Imán a
  las líneas de compás (con ⇧, de 4 en 4). Ver [Arrastrar partes](#arrastrar-partes).
- **Inicio y Fin**: dos marcas para recortar la versión, también con I / F, ⌥ + clic o
  clic derecho en la onda. Lo de fuera ni suena ni se exporta. Ver
  [Inicio y Fin](#inicio-y-fin).
- **Onda | Pistas** (V): la onda de la versión, o una fila por parte como la Playlist de
  FL Studio. Con «Stems» encendido se ve dónde suena la voz, la batería, el bajo y la
  melodía.
- **Versión | Original** (O): salta a la canción original en el mismo momento musical, y
  al volver, al mismo punto de la versión.
- **Tempo y tono** (en los chips de la cabecera o en Ajustes): el BPM de la versión sin
  cambiar el tono (como el Master Tempo), el tono en semitonos (±6) o una tonalidad de la
  rueda Camelot. Avisa si el cambio es tan grande que puede sonar artificial.
- **Editar la rejilla a mano** (R, o el botón «Rejilla» junto al zoom): sobre la onda del
  original, como el modo de edición de rejilla de rekordbox. Ver
  [Rejilla](#rejilla).
- **Efectos y estructura** en Ajustes: compases de cada parte, preparación antes del
  tema, cómo acaba, ambiente en la voz, volumen…
- **Aplicar a todas**: copia el estilo y sus ajustes al resto de la lista (lo que es de
  cada canción, como el recorte o la rejilla a mano, no se copia).
- Todo se deshace con ⌘Z (⇧⌘Z rehace).

### Mashups y transiciones

- **Mashup de dos**: clic derecho en una canción → «Mashup con…» → la otra. Sale en la
  lista como «A x B (Mashup)». **Cómo**: «Voz de A sobre B» o «Primero A, luego B»; ⇄
  cambia el orden.
- **Mashup de tres**: con un mashup abierto, el botón **+** (o clic derecho → «Añadir una
  tercera canción…»). **Cómo**: seguidas (A → B → C) o «Una base, dos voces».
- **Transición**: clic derecho → «Transición a…», o «Transición» en el selector de un
  mashup. Pasa de una canción a otra cambiando de tempo.
- **Escuchar la mezcla** (botón «Mezcla» entre dos canciones de la lista, clic derecho o
  M): el final de una versión y la intro de la siguiente a la vez, como en rekordbox.
  Dice si los tonos casan.

### Stems

Clic derecho en una canción → «Separar en stems», o «También los stems» al exportar:
la canción entera en `(Vocals)`, `(Drums)`, `(Bass)` y `(Melody)`, en su carpeta, con
la rejilla en el XML. Con «También a capela e instrumental» salen además `(Acapella)` e
`(Instrumental)`.

### Exportar

- **Formatos**: MP3 320, WAV o AIFF de 24 bits, o FLAC.
- **Nombres** como los de las pools: `Canción (Live Mashup) [BPM] [8A].mp3`,
  `(Hype Intro)`, `(Hype Intro + Acapella Out)`, `(Extended)`, `(Short Edit)`,
  `A x B (Mashup)`, `A x B (Transition 97-126)`. El título sale limpio de lo que añaden
  las pools.
- **Etiquetas**: título, artista, álbum y carátula del original; BPM y tonalidad de la
  versión. Sin las URL ni los comentarios de las pools.
- **XML para rekordbox** (`VipLive_rekordbox.xml` en la carpeta de salida): rejilla, hot
  cues **E** = principio y **A** = entra la voz o el tema (como se usan en el XDJ), una
  memory cue en el compás 1 y listas por tipo (`LIVE`, `HYPE INTRO`, `EXTENDED`,
  `CORTA`, `MASHUP`, `TRANSITION`, `ACAPELLA`, `INSTRUMENTAL`, `STEMS`) y por día.
- **Arrastrar**: una canción exportada se arrastra desde la lista a rekordbox, al Finder
  o a cualquier app.
- Exportar varias se puede cancelar con la **×**: la que se está guardando termina
  entera y las demás no se exportan; nunca queda un archivo a medias.

### Carpeta vigilada

Ajustes → **Carpeta vigilada**: lo que llegue a una carpeta (por ejemplo, donde se
descargan las de la pool, y sus subcarpetas) se añade solo, se prepara y se exporta con
el estilo, el formato y la carpeta de salida elegidos. Lo que ya estaba no se toca, y las
versiones que exporta VipLive no se vuelven a procesar.

### Atajos de teclado

Están todos en la app con **?** (o el botón «?» junto a Ajustes).

| Tecla | Qué hace |
|---|---|
| Espacio | Escuchar / pausa |
| ↑ ↓ | Canción anterior / siguiente |
| 1 – 6 | Estilos de live: Hype, Clásico, Hype Intro, Estribillo, Solo final, Solo entrada |
| D | Variante del estilo (Clásico corto / normal / largo, Hype Intro…, Corta seguida / con salto) |
| X | Tipo: Live Mashup → Extended → Corta |
| V | Onda ↔ pistas |
| O | Versión ↔ original |
| I  F | Inicio / Fin donde está el cursor |
| M | Escuchar la mezcla con la siguiente |
| G | El «1» del compás en el golpe de bombo más cercano |
| R | Editar la rejilla / acabar (también Esc) |
| ← →  (⇧) | Con la rejilla en edición: moverla 1 ms (10 ms) |
| T | Con la rejilla en edición: Tap, marcar el tempo al ritmo |
| +  −  0 | Acercar, alejar, ver la canción entera |
| ⌘Z  ⇧⌘Z | Deshacer / rehacer |
| ⌘O | Añadir canciones |
| ⌘E  ⇧⌘E | Exportar / exportar todas |
| ⌘, | Ajustes |
| ? | Atajos y gestos |
| Esc | Cerrar la hoja abierta o la mezcla |

## Referencia

Cómo está hecha cada versión y por qué. Los números salen de las referencias medidas
(versiones profesionales alineadas compás a compás con su original).

### Live Mashup

Las partes de un live: **intro** (melodía, con ritmo o no), **voz** (a capela sobre la
melodía), **tema** (entra todo en el «1» de un compás) y **final a capela**.

**Clásico** (34 lives medidos, 23 alineados con su original):
- **Intro** de 8 compases: 4 de melodía sola (unos 11 dB por debajo del tema) y 4 con
  batería y bajo sacados del arranque del tema (unos 2 dB por debajo).
- **A capela** de 4 compases antes del tema (voz y melodía; el bajo en la 2.ª mitad). 0
  si la canción ya canta con su ritmo; si su batería entra más tarde, la voz entra 4
  compases antes que ella (los pro no ponen intros a capela largas). Arrastrando, hasta 8.
- **Tema recortado**, como los pro (cortan hacia el 57 % del original): acaba al final de
  una frase de 8 compases entre 32 y 48 compases cantados, sin saltar al último
  estribillo. El instrumental para en el «1» con una cola de eco; la voz sigue seca.
- **Final** de 8 compases a capela (unos 6 dB por debajo del tema, sin melodía) con lo
  que sigue tras el corte, así la letra no salta, y el eco de la última palabra. Sin el
  final instrumental del original.
- **Variantes**, según los formatos que más hay en 307 lives medidos: **Corto**, como los
  «Complet Live Mashup» (~2 min: el corte hacia los 30 compases cantados); **Normal** (el
  57 %); **Largo**, como los «Intro + Acapella Out» (~2:45: hacia los 48). Las tres se
  exportan « (Live Mashup)».
- En Ajustes: «Cortar el tema» (No / Corto / Normal / Largo), «El final sale de» (lo que
  sigue al corte, el estribillo o los últimos compases cantados), «Bajo en la intro» y
  «Parada del ritmo con eco».

**Hype** (con efectos, como las Hype Intro de referencia): intro sin filtro con batería
que, al entrar la voz, se apaga cerrando un filtro mientras la voz suena sola un compás;
8 compases a capela, redoble de menos a más y el tema entra limpio (sin golpe de
platillo); final a capela con eco. Se exporta « (Live Mashup)».

**Estribillo**, **Solo final** y **Solo entrada**: el live desde el estribillo (con subida
de ruido y golpe al entrar), solo con final a capela, o solo con entrada a capela.

**Volumen de las partes**: la intro, la voz y el final a capela se suben al nivel que
tienen en los live hechos a mano (la intro unos 5 dB por debajo del tema). Se quita en
Ajustes → «Igualar el volumen».

**Efectos** (en Ajustes, cada uno con su botón para escucharlo):
- Intro: batería en la 2.ª mitad o en toda la intro, que al entrar la voz se corta o se
  apaga con un filtro; la voz que entra sola 1 o 2 compases; melodía filtrada que se abre.
- Entrada del tema: preparación de 1, 2 o 4 compases (redoble sacado de la canción,
  subida de ruido, filtro de graves o repetición de la voz), silencio en el último pulso
  y golpe de platillo en el «1». La voz entra siempre seca.
- Final: eco de la última palabra, reverb, frenazo de vinilo o fundido, y ambiente (reverb
  y eco) en la voz.

### Hype Intro

30 medidas: 8 compases de batería y bajo del primer estribillo (o de la frase con más
ritmo), casi al nivel del tema, y después **la canción original desde su principio hasta
su propio final**, sin a capela, sin redoble y sin eco. Si la canción empieza sin su
batería (una intro cantada), el ritmo de la intro sigue debajo hasta que entra el suyo,
más bajo (−8 dB, −14 en el segundo compás para dejar sitio a la voz). Se exporta
« (Hype Intro)» con la Camelot en el nombre, en la lista `HYPE INTRO`.

- **Intro de 4**: 4 compases de ritmo (así 5 de las 27 medidas).
- **Final a capela**: los 8 últimos compases cantados a capela, el ritmo para en el «1»
  con eco. Se exporta « (Hype Intro + Acapella Out)».
- **Extendida** (o «Repetir el estribillo» en Ajustes): el 1.er estribillo suena dos
  veces seguidas, como hacen las Hype Intro de las pools que alargan el tema (las
  «Extended» duran unos 30 s más). El tramo empieza en el «1» del estribillo y dura lo
  que él en frases de 4 (8–16 compases); se salta atrás en una línea de compás donde no
  se corta una palabra. En las pistas sale como «Otra vez»: su borde derecho cambia lo que
  se repite (a 0, nada) y el izquierdo, dónde se vuelve atrás.

### Extended

16 pares edit/original alineados:
- **Intro** de 8 compases: un bucle de 4 compases del instrumental (batería, bajo y
  melodía, sin voz) del último estribillo que tiene todo a su nivel, y la voz entra en
  el compás 8 como en el original. Si la canción ya trae 8 compases con ritmo antes de la
  voz, se respeta su intro.
- **Final**: el del tema (16 de 16 llegan a su último compás). Solo si tras la última voz
  quedan menos de 4 compases con batería, se repiten 4 de ritmo.
- Con «Final instrumental» de más de 0 compases (Ajustes), la canción hasta que acaba la
  voz y esos compases de instrumental.
- Con «También la versión Extended» (Ajustes → Al exportar), cada live sale también en
  extended.

### Corta

- **Seguida** (7 de 8 cortas de referencia no tienen ningún salto): 8 compases de batería
  y bajo, un bloque seguido de 28 a 40 compases que empieza donde el tema está a tope y
  acaba en un final de frase justo antes de una bajada (o al final de un estribillo), y
  8 compases de batería y bajo. Unos 1:25–2 min.
- **Con salto**: 8 compases de intro con ritmo, la 1.ª estrofa y el 1.er estribillo, un
  salto al último estribillo y 8 de final instrumental. El salto va en una línea de
  compás, donde la armonía de antes y después casa mejor. En Ajustes se eligen los
  estribillos (1, 2 o 3) y hay un botón para escuchar el salto.

Las dos se exportan « (Short Edit)».

### Volumen

- **Live Mashup y mashups**: −8 LUFS de serie (los packs de las pools suenan a −8,3 los
  live y −8,0 las Hype Intro); también −9, −11, −14 o el original. Siempre con limitador
  de pico real a −1 dB, y si el limitador baja el volumen se sube lo que falta.
- **Extended y Corta**: al volumen del original, como los de las pools. El tema no pasa
  por el limitador; lo nuevo (intro, final) no pasa del pico del original.
- **Stems, a capela e instrumental**: la misma ganancia y el mismo limitador que la
  versión, no igualados cada uno por su lado; así juntos suman la canción y el a capela
  queda al nivel de la voz.

### Arrastrar partes

- Al pasar el ratón por el borde de una parte sale un agarre. Mientras se arrastra se ve
  «Intro · 16 comp. · 0:44»; al soltar se vuelve a montar. Un clic sin arrastrar escucha
  desde ahí.
- El **borde derecho** alarga o acorta la parte y lo de después se desplaza (intro, tema
  de la extended y la corta, final, la voz de A en un mashup). En la Extended, el tema
  solo se acorta.
- **Entre dos partes seguidas** de la canción (Voz | Tema | Final) se mueve el punto
  donde se pasa de una a otra: más final a capela es menos tema.
- El **borde izquierdo** de la voz (o del tema de la extended) hace que empiece más tarde
  en la canción, y la intro cubre lo que falta.
- Una parte llevada a **0 compases** desaparece pero deja un clip plegado en su fila: se
  arrastra para volver a ponerla.
- Los compases de la intro y del final son del estilo (se copian con «Aplicar a todas»);
  dónde empieza y acaba lo cantado y el corte del tema son de cada canción. Al cambiar de
  estilo se vuelve a lo de ese estilo.
- No se arrastran el salto de la corta, dónde entra B en un mashup ni el principio o el
  final de la canción original: para eso están el Inicio y el Fin.

### Inicio y Fin

- Dos marcas en la onda (y en las pistas) con imán al compás; sin recorte son una
  pestañita en cada punta. «Quitar recorte» (o ⌘Z) deja la versión entera.
- La escucha se para en el Fin, y el chip de duración y el tiempo de abajo cuentan la
  versión recortada, la que se exporta.
- Se corta en la línea de compás (sin clic) y el archivo, la rejilla y los hot cues
  empiezan en el Inicio.
- Se guarda en compases (el Fin contado desde el final), así sigue en su sitio al cambiar
  la intro. Es de cada canción y se quita al cambiar de estilo. Vale en todos los tipos.

### Rejilla

La de VipLive (ajustada al bombo) o la de rekordbox, si la canción ya está analizada
allí. En Ajustes → «Ritmo y compás» también se corrigen el BPM del original (÷2, ×2) y el
«1» un pulso antes o después.

**Editar rejilla** (R) pasa a la onda del original, más fina, con las líneas de los pulsos
encima y los «1» en rojo con su número de compás:
- **Mover**: arrastrar cualquier línea corre toda la rejilla, al milisegundo; ← → la mueven
  1 ms (⇧: 10 ms).
- **El «1»**: doble clic en una línea o «Poner el 1 aquí». Cambia qué pulso es el «1», no
  el tempo. G lo marca en el golpe de bombo más cercano.
- **Tempo**: BPM con 2 decimales (escrito, −1 / −0,01 / +0,01 / +1), ÷2 / ×2 y **Tap**
  (T). El **ancla** (el rombo dorado) no se mueve al cambiar el tempo; con **⌥ +
  arrastrar** otra línea se estira la rejilla desde el ancla.
- **Clic**: un metrónomo en cada pulso encima de la canción, para oír si cuadra.
- **Tempo variable**: si la canción se mueve de tempo, la rejilla sigue sus pulsos reales;
  «Tempo fijo» la pasa a la media.
- «Automática» y «rekordbox» vuelven a esas rejillas. Cada cambio se deshace con ⌘Z y deja
  la rejilla «A mano», que se guarda con la canción (no se copia con «Aplicar a todas»).
  Al acabar (Listo, Esc o R) la versión se vuelve a montar con la rejilla nueva.
- En un mashup la rejilla se corrige en cada canción.

### Mashups

Medidos ~2 400 mashups de la biblioteca de referencia (31 alineados con sus originales).
Cada canción va con su título sin lo que le añaden las pools (versión, DJ, género, BPM);
«(Remix)» o «(feat. …)» se quedan.

**Voz de A sobre B**: 8 compases de la base de B, la voz de A encima (16–32 compases,
hasta el final de su primer estribillo) y luego **B entera con su voz** hasta el final.
B entra en su estribillo, con su anacrusa. Opciones: «Entra la base con su voz» o «Solo
esta voz», desde dónde canta la voz y el tempo (el de la base o el de la voz).

**Primero A, luego B** (la forma más habitual en los mashups del DJ): A tal cual desde su
intro hasta el final de su primer estribillo, un **puente** con la voz de A sobre la base
de B (8 compases; Corte, 4, 8 o 16) y B desde su estribillo hasta el final. Se elige
sola si los tempos están a más de un 8 %.

Reglas comunes:
- **Tempos a más de un 8 %** (los DJ nunca estiran más): cada canción a su tempo. Los
  últimos compases de A aceleran o frenan ~3 BPM por compás hasta el de B (rampa de 3–8
  compases, graves de A a −12 dB) y B entra en el «1». Con más de un 30 %, un **parón**
  de 2 compases con la voz de A sola. El nombre lleva los dos tempos:
  `A x B (Mashup 97-126) [126].mp3`, y el XML una marca de tempo por compás.
- **Sin graves antes de B**: 2 compases sin bombo ni bajo (No, 1, 2 o 4).
- **Tono**: no se transporta solo (ninguna referencia lo hace); se ve si casan en Camelot
  y la voz se sube o baja a mano.
- **Duración**: si pasaría de 5 minutos, B acaba tras un estribillo con 8 compases de
  final instrumental.
- **Volumen**: la voz 2,4 LU por debajo de la base; en «Primero A, luego B», A se iguala
  a B.
- La voz se estira compás a compás contra la rejilla, así cae en su sitio también con
  tempo variable y en la rampa.
- Se exporta `A x B (Mashup) [BPM].mp3` con la carátula de A y el tempo y la tonalidad de
  la base, en la lista `MASHUP`.

**Tres canciones, seguidas**: A tal cual hasta el final de su primer estribillo, el paso
a B, **B desde su estribillo** 16–32 compases, el paso a C y C hasta el final (acortada si
pasaría de 6 minutos). Cada paso es como en «Primero A, luego B»: puente de 6 compases
(Corte, 4, 6 u 8), rampa o parón. Hot cues A = voz de A, B = entra B, C = entra C. En las
pistas: «Tema A», «Puentes», «Tema B» y «Tema C».

**Tres canciones, «Una base, dos voces»**: la base (batería, bajo y melodía) de una
canción todo el rato y, por turnos encima, la voz de las otras dos: 8 compases de intro,
la **1.ª voz** (16–24 compases), la **2.ª voz** (16–24), opcionalmente **vuelve** el
estribillo de la 1.ª y **entra la canción de la base** con su voz en su estribillo. Un
solo tempo, el de la base (las voces se estiran como mucho un 8 %; si no, avisa). La voz
que sale deja un eco corto. **Base**: A, B o C; de serie, la del tempo del medio. Hot cues
A = 1.ª voz, B = 2.ª voz, C = la vuelta o la entrada de la base.

La **×** vuelve a dos canciones.

### Transición

101 en la biblioteca de referencia, 18 medidas. Una edición corta para cambiar de tempo:
A tal cual 16–32 compases desde su primer estribillo, el **cambio** según la diferencia de
tempo (hasta un 2 %: 4 compases de la voz de B sobre la base de A; hasta un 30 %: rampa
de 3–8 compases; más: parón de 2 compases), **B desde su estribillo** 16–32 compases y 8
compases de final instrumental para mezclar con la siguiente. Se exporta
`A x B (Transition 97-126) [126].mp3` en la lista `TRANSITION`, con hot cues B = el cambio
y C = entra B. Los bordes de A, de B y del final se arrastran en las pistas.

### Escuchar la mezcla

El final de una versión y la intro de la siguiente, cuadradas a compás y frase (8
compases o lo que dure lo más corto): la siguiente entra sin graves, en la mitad se
cambian los graves y la primera se apaga. Con tempos cercanos, la siguiente se ajusta
como en un plato sin Master Tempo; a más de un 8 %, la primera acelera o frena en sus
últimos compases (o para 2 compases sin graves si pasan de un 30 %). Espacio pausa, Esc
la cierra. Los mashups de la lista se saltan.

### Nombres y etiquetas

- El nombre y el título salen limpios del original: sin sus etiquetas de BPM y tonalidad
  (`[81] [10B]`, `(100 Bpm)`, `4A - `) ni lo que añaden las pools y los renombradores
  (`[Reggaeton]`, `[LOW-QL]`, `085 - Artista - …`, `@usuario`). Lo que es del título se
  queda: `(Remix)`, `(feat. X)`, `(Original Mix)`, `A x B`.
- Los live y las Hype Intro llevan la Camelot (`[8A]`) si la del original es fiable (de su
  etiqueta o su nombre); con «Tonalidad en el nombre», todos, también con la detectada.
- No se copian el comentario de las pools, el «Mix Name» ni etiquetas con URL.
- Si el archivo ya existe, la app pregunta: reemplazar o guardar una copia (« (1)»).

### rekordbox

- **Hot cues**, como se usan en el XDJ (sacado de los cues de 511 pistas reales: A+E o
  solo A):
  - **E** = el principio de la versión (compás 1, «Intro»).
  - **A** = donde entra la voz o el tema al acabar la intro. Sin intro, el compás 1.
  - **B, C, D** = las partes siguientes («Entra el tema», «Entra B», «Final»…) y, si sobran
    pads, los estribillos.
- Una sola **memory cue**, en el compás 1: con *Auto Cue* en MEMORY la pista se carga ahí.
- Rejilla con una marca de tempo por compás si el tempo cambia.
- Listas en una carpeta «VipLive»: una por tipo y `Fechas/DD-MM-AAAA` con lo exportado
  cada día. Se rehacen en cada exportación sin duplicar pistas.
- En rekordbox: *Preferencias → Avanzado → Base de datos → rekordbox xml*, elige el
  archivo y arrastra las pistas o las listas desde «rekordbox xml» a tu colección.

### Stems

`Canción (Vocals) [BPM]`, `(Drums)`, `(Bass)` y `(Melody)`, los nombres de Serato DJ, en
la carpeta `Canción (Stems)` dentro de la de salida (se arrastra entera a rekordbox,
Serato o Traktor). Llevan el tempo y el tono de la versión, sus etiquetas, la carátula y
su entrada en el XML con la rejilla, así cuadran en varios platos. Las cuatro suman la
canción.

## Cómo funciona

| Paso | Herramienta |
|---|---|
| Separar la voz | Mel-Band RoFormer «Kim Vocal 2» ([pesos](https://huggingface.co/KimberleyJSN/melbandroformer), MIT; código de [ZFTurbo](https://github.com/ZFTurbo/Music-Source-Separation-Training), MIT), en la GPU del Mac: a capelas con muchos menos restos (SDR de la voz 11,0 dB frente a 8,3 de Demucs en el banco Multisong de MVSEP) |
| Separar batería, bajo y melodía | [Demucs](https://github.com/facebookresearch/demucs) (`htdemucs_ft`) sobre el instrumental; la melodía es lo que queda, así los cuatro stems suman la canción |
| Tempo y rejilla | rejilla ajustada a los golpes de batería y bajo y después a donde empieza el golpe del bombo (±1 ms). Si la canción se tocó sin claqueta (≥ 13 ms de deriva), sigue los pulsos reales de beat_this, compás a compás. El tempo se pliega a 76–152 BPM, salvo los temas de 152–162 (dembow rápido), y el BPM de la etiqueta o del nombre se dobla o se parte si hace falta (errores de octava del 8,1 % al 1,0 % en 298 pistas con BPM fiable) |
| «1» del compás | votación entre [beat_this](https://github.com/CPJKU/beat_this), [All-In-One](https://github.com/ssmall256/all-in-one-mlx) y una heurística propia (bombo, cambios de acorde, entradas de instrumentos) |
| Partes de la canción y estribillo | All-In-One (versión para Apple Silicon), con respaldo propio por repetición |
| Dónde empieza a cantar | la voz separada: el primero de dos compases seguidos con voz a menos de 12 dB de su nivel habitual (un susurro o un resto de la separación no cuenta) |
| Rejilla de rekordbox | lectura directa de sus archivos de análisis (`ANLZ0000.DAT`) |
| Tempo, tono y estiramiento | Signalsmith Stretch vía [python-stretch](https://github.com/gregogiudici/python-stretch) (MIT) |
| Tonalidad | perfiles de Temperley sobre croma (aproximada); si el archivo trae la etiqueta, se usa esa |
| Volumen | pyloudnorm (LUFS) + limitador propio de pico real |

Detalles que evitan fallos al pinchar:
- Todas las partes empiezan y acaban en línea de compás: la versión tiene rejilla limpia.
- Los cortes se adelantan 12 ms al golpe y se funden en 6 ms: sin clics ni medio platillo.
- Las sílabas que empiezan antes del «1» (anacrusa) suenan sobre la intro, sin cortarse.
- La voz a capela se limpia de restos de bombo y bajo (paso alto + puerta suave).
- Con tempo variable, los cortes y bucles siguen los compases reales y el XML lleva una
  marca de tempo en cada compás donde cambia.

La interfaz está hecha con Qt Quick (`viplive/qml/`), con estilo cristal: el fondo toma
los colores de la carátula, y con carátulas muy claras se oscurece para que los textos
se lean bien (contraste WCAG AA).

Ideas tomadas de [XtendoDJ](https://github.com/mkloviiin/XtendoDJ) (GPL-3.0); el código de
VipLive es propio.

## Desarrollo

```sh
/opt/homebrew/bin/python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest tests   # pruebas con audio sintético
```

- Las mismas pruebas corren solas en GitHub Actions (`.github/workflows/tests.yml`, en
  Linux y sin modelos) con cada push y cada PR.
- `tools/install_mac_app.sh` instala la app en Aplicaciones; `tools/build_mac_dmg.sh` crea
  `dist/VipLive.dmg`.
- Necesita `ffmpeg` (`brew install ffmpeg`). Los modelos (~1,35 GB, ver
  `viplive/models.py`) se descargan la primera vez: el de voz (913 MB, fijado a la revisión
  con licencia MIT) y Demucs htdemucs_ft en la caché de Hugging Face
  (`~/.cache/huggingface`), beat_this en `~/.cache/torch/hub/checkpoints` y All-In-One en
  `~/.cache/all-in-one-mlx`.
- Los stems separados se guardan en `~/Library/Caches/VipLive` (máximo 8 GB; se borran
  solos los menos usados).
