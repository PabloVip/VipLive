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
2. **Elige un estilo**: Hype (por defecto), Clásico (como los live de las pools), Hype
   Intro, Estribillo, Solo final o Solo entrada. El Clásico y la Hype Intro tienen
   **variantes** junto al selector de tipo (o con la tecla **D**): Clásico **Corto ·
   Normal · Largo** y Hype Intro **Normal · Intro de 4 · Final a capela · Extendida**.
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

**Clásico** (la receta de los live de las DJ pools, medida compás a compás en 34 lives
del USB del DJ y comparada con sus originales en 23):
- 8 compases de intro: 4 de melodía sola (unos 11 dB por debajo del tema) y 4 con batería
  y bajo sacados del arranque del tema (unos 2 dB por debajo), como los pro.
- 4 compases a capela antes del tema (voz y melodía; el bajo en la 2.ª mitad). 0 si la
  canción ya canta con su ritmo desde que entra la voz; si su batería entra más tarde, la
  voz entra 4 compases antes de la batería (lo cantado antes se salta; los pro no ponen
  intros a capela largas). Con el borde de la voz se puede llevar a 8.
- El tema **recortado** (como los pro: cortan hacia el 57 % del original y usan la mitad
  de sus compases): acaba al final de una frase de 8 compases entre 32 y 48 compases
  cantados, la más cercana al 57 %, sin saltar al último estribillo.
- Salida del ritmo: el instrumental suena en el «1» y para, con una cola de eco (−7,
  −11, −15… dB por pulso, como lo medido); la voz sigue seca.
- Final: 8 compases a capela (unos 6 dB por debajo del tema, sin melodía) con **lo que
  sigue tras el corte**, así la letra no salta, y el eco de la última palabra (unos
  2,5 s). Sin el final instrumental del original. En Ajustes, el final a capela puede ser
  el primer estribillo o los últimos compases cantados.
- El borde Tema | Final se arrastra: mueve el corte (y el final a capela empieza ahí).
- **Corto · Normal · Largo** (junto al selector de tipo, tecla D o Ajustes → «Cortar el
  tema»): cuánto tema queda, según los formatos que más hay en el USB del DJ (307 lives).
  **Corto**, como los «Complet Live Mashup» (53 archivos, 126 s de mediana): el corte hacia
  los 30 compases cantados (24–32; ~2 min). **Normal**, el de arriba (57 %). **Largo**, como
  los «(Melodic) Intro + Acapella Out» (79 archivos, ~165 s): hacia los 48 (40–56). El
  corto siempre corta antes que el normal y el largo después (una frase de 8 menos o más
  si no hay otra), si la canción da para ello. Las tres se exportan « (Live Mashup)»:
  tienen las mismas partes y el DJ las tiene todas en su lista LIVE («Live Mashup» es el
  nombre de 160 de sus lives; los Complet cortos también se llaman así).
- En Ajustes: «Cortar el tema» (No / Corto / Normal / Largo; si se ha arrastrado el corte
  dice en qué compás está y elegir otra vez lo busca solo), «El final sale de» (la letra
  que sigue al corte, el estribillo o los últimos compases cantados; sin corte, los
  últimos compases o el último estribillo), «Bajo en la intro» (con la batería de la
  intro) y «Parada del ritmo con eco» (también en los demás live con final a capela).

**Hype Intro** (como las 201 «Hype Intro» del USB; 30 medidas): 8 compases de batería y
bajo del primer estribillo (o de la frase con más ritmo), casi al nivel del tema (unos
−1 dB tras el limitador; los pro, −1,8),
y después **la canción original desde su principio y hasta su propio final**, sin a capela,
sin redoble y sin eco. Si la canción empieza sin su batería (una intro cantada), la de la
intro sigue debajo hasta que entra la suya: −8 dB en el primer compás, −14 en el segundo
(deja sitio a la voz) y otra vez −8. Se exporta como « (Hype Intro)» (con la Camelot en el
nombre como los live) y va a la lista `HYPE INTRO` del XML. La intro se alarga o se acorta
arrastrando su borde. Variantes (junto al selector de tipo o tecla D): **Intro de 4**
(4 compases de ritmo; así 5 de las 27 medidas, 8 en 10) y **Final a capela** (los 8
últimos compases cantados a capela, el ritmo para en el «1» con eco y la voz se apaga con
eco; se exporta « (Hype Intro + Acapella Out)», como los 6 del USB que acaban así, y va a
`HYPE INTRO`). En Ajustes solo salen las filas que valen para la Hype Intro: la intro de
ritmo, «Ritmo de la intro debajo de la voz», «Final: El de la canción / A capela» y
«Repetir el estribillo».

**Hype Intro extendida** (4.ª variante, o «Repetir el estribillo» en Ajustes): la Hype
Intro, pero **el 1.er estribillo suena dos veces seguidas**. Así alargan el tema las Hype
Intro de las pools que lo hacen: de las 8 de una canción alineadas con su original, 4
repiten un tramo y 3 de ellas el primer estribillo, justo después de sonar (Uh Ma Bb de
Myke, los compases 4–17; Rompe de E. Rodriguez, 7–19; Sexy Movimiento de Try It, 17–25:
8–13 compases); las 21 «Hype Intro … Extended» del USB duran 244 s de mediana frente a
214 s de las demás. El tramo empieza en el «1» del estribillo y dura lo que él en frases de
4 (de 8 a 16 compases); si se canta el estribillo nada más empezar, ese no cuenta (es la
presentación). Se salta atrás en una línea de compás, con el mismo fundido de 6 ms que el
salto de la corta (y su anacrusa); si una palabra cruza la línea del salto y un compás
antes o después no corta ninguna, se salta ahí. Después, la canción sigue desde donde lo
dejó hasta su propio final. En la vista de pistas sale como «Otra vez» en la fila del
tema: su borde derecho lo alarga o lo acorta (ripple: lo de después solo se desplaza; a 0
compases no se repite nada y el borde se queda donde estaba el salto) y el izquierdo
cambia dónde se vuelve atrás (dura lo mismo). Se exporta « (Hype Intro)» a `HYPE INTRO`,
como las de las pools que repiten estribillos (4 de 4 medidas se llaman así; «(Hype
Intro) (Extended Latino)», 18 archivos, es la serie de una pool que va en 128 archivos de
todos los tipos, y «(Hype Intro Extended)» solo lo escriben 2 de 216).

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

**Volumen del Extended y la Corta**: el del original, como los de las pools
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
- Hype (con efectos): intro sin filtrar con batería, que se apaga al entrar la voz
  mientras esta suena sola un compás, redoble de menos a más y el tema entra limpio, sin
  golpe de platillo (se pueden activar en Ajustes).
- Cuando entra el tema: preparación de 1, 2 o 4 compases (redoble de caja sacado de la
  propia canción, subida de ruido, filtro que quita los graves o repetición de la voz),
  silencio en el último pulso y golpe de platillo en el «1». La voz entra siempre seca.
- Final: eco que repite la última palabra, reverb, frenazo de vinilo o fundido, y
  ambiente (reverb y eco) en la voz del final a capela.

- **Espacio**: escuchar / pausa. **G**: hace «1» del compás el golpe de bombo más cercano
  al cursor. **⌘O**: añadir canciones. **⌘E**: exportar. **⇧⌘E**: exportar todas.
  **↑ / ↓**: canción anterior / siguiente. **1–6**: estilos de live. **D**: variante del
  estilo (Clásico corto → normal → largo, Hype Intro → intro de 4 → final a capela, Corta
  seguida ↔ con salto). **X**: Live Mashup →
  Extended → Corta. **O**: versión ↔ original. **V**: onda ↔ pistas. **M**: escuchar la mezcla con la siguiente. **⌘Z / ⇧⌘Z**: deshacer / rehacer. **?** (o el botón «?» junto a Ajustes): todos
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
  tema y el final (en un mashup: intro, voz de A, entra B y final; o tema A, puente,
  entra B), cada parte como un clip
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
    tema del extended y de la corta, final, la voz de A en un mashup). En el Extended, que
    acaba con el final propio del tema, el borde derecho del tema solo lo
    acorta (se corta antes y se apaga en 2 pulsos; los 4 compases de ritmo que se añaden
    solos al final van solo con el final entero).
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
  analizada allí. Se corrige a mano en **Editar rejilla** (botón «Rejilla» junto al zoom,
  o R), como el modo de edición de rejilla de rekordbox: se pasa a la onda del original
  (más fina, para ver dónde empieza cada golpe; se puede acercar hasta ~0,3 s) con las
  líneas de los pulsos encima, los «1» en rojo con su número de compás.
  - **Mover**: arrastrar cualquier línea corre toda la rejilla, sin imán, al milisegundo;
    ← → la mueven 1 ms (⇧: 10 ms).
  - **El «1»**: doble clic en una línea, o «Poner el 1 aquí» (el pulso más cercano a lo
    que suena): cambia qué pulso es el «1», no el tempo. G sigue marcándolo en el bombo.
  - **Tempo**: el BPM con 2 decimales (escrito, −1 / −0,01 / +0,01 / +1), ×2 / ÷2 y
    **Tap** (T: el tempo de los últimos golpes). El **ancla** (el rombo dorado: el último
    pulso colocado, o el «1» de la rejilla) no se mueve al cambiar el tempo; con **⌥ +
    arrastrar** otra línea se estira la rejilla desde el ancla (lo más preciso: el ancla en
    el primer golpe y estirar desde uno del final).
  - **Clic**: un metrónomo en cada pulso (más agudo en el «1») encima de la canción, en la
    muestra exacta, para oír si va con la rejilla.
  - **Tempo variable** (la rejilla sigue los pulsos reales): se puede mover y cambiar el
    «1»; cambiar el BPM o estirarla la deja de tempo fijo, como «Tempo fijo» (la recta que
    mejor pasa por sus pulsos). No se mueven pulsos sueltos.
  - «Automática» y «rekordbox» vuelven a esas rejillas. Cada cambio se deshace con ⌘Z,
    deja la rejilla «A mano» y se guarda con el análisis de la canción: se conserva al
    abrirla otro día, cuando se reanaliza la rejilla automática, con el BPM del archivo y
    con «Aplicar a todas» (no se copia). Al acabar (Listo, Esc, R u O) se vuelve a montar
    la versión con la rejilla nueva (las partes van con los compases), y la exportación y
    el XML de rekordbox la usan.

- **Mashup de dos canciones** (clic derecho en una canción → «Mashup con…» → la otra). Sale
  en la lista como «A x B (Mashup)» y se escucha, se ve y se exporta como cualquier
  versión. Cada canción va con su título sin lo que le añaden las pools (la versión y
  quién la hizo, «(Dj Santi Garcia Extended)», «(Try It Mashup)»; el género, el DJ o el
  BPM en trozos « - … - »; el artista delante): «Azote (Dj Santi Garcia Extended)» es
  «Azote» y una etiqueta que es una cadena de la pool («Rauw Aejandro Ft Dj Playero - DJ
  JUNIOR POICON - Reggaeton - Intro Outro - 111 Bpmbpm») se cambia por el título del
  nombre del archivo («De Carolina»). «(Remix)», «(feat. …)» u «(Original Mix)» se quedan.
  Igual en las transiciones y los de tres canciones (nombre, etiquetas, lista y XML). Debajo del título: cambiar el orden (⇄) y **Cómo**, con dos formas (las dos que
  más se repiten en ~2 400 mashups del USB del DJ; 31 medidos contra sus originales, 14 de
  ellos suyos):
  - **Voz de A sobre B**: 8 compases de la base de B, la voz de A encima (de 16 a 32
    compases, hasta el final de su primer estribillo; las referencias, 16–27) y luego
    **B entera con su voz** hasta el final (26 de 26 referencias acaban con B tal cual). B
    entra en su estribillo, con su anacrusa, y la voz de A se apaga medio pulso después.
    Opciones: qué pasa después («Entra la base con su voz» o «Solo esta voz»), desde dónde
    canta la voz y el tempo (el de la base: se estira la voz; o el de la voz).
  - **Primero A, luego B** (lo que más hace el DJ: 13 de 26 referencias y 8 de 12 de sus
    propios mashups): A tal cual, su mezcla, desde su intro hasta el final de su primer
    estribillo; un **puente** con la voz de A sobre la base de B (8 compases; 0, 4, 8 o 16:
    «Corte» es el cambio seco en la frase) y B desde su estribillo hasta el final. Sin voz
    de A en esos compases, corte en la frase. Se elige solo si los tempos están a más de un
    8 % (todas las referencias así son de esta forma).
  - **Tempos lejanos** (más de un 8 %: los DJ nunca estiran más, estiramiento mediano 2,5 %):
    cada canción a su tempo. Los últimos compases de A aceleran o frenan compás a compás
    hasta el de B, ~3 BPM por compás (de 3 a 8 compases), con los graves de A −12 dB, y B
    entra en el «1» (10 de 16 transiciones del USB lo hacen así). Con más de un 30 %, un
    **parón** de 2 compases con la voz de A sola y B en el «1». La versión lleva entonces el
    tempo de cada compás en la rejilla (y una marca de tempo por compás en el XML de
    rekordbox) y se llama como en las pools: `A x B (Mashup 97-126) [126].mp3`.
  - **Sin graves antes de B**: 2 compases sin bombo ni bajo justo antes de que entre B (No,
    1, 2 o 4; 10 de 19 referencias, mediana 3).
  - **Tono**: no se transporta solo (ninguna de 25 parejas de referencia lo hace, aunque 8
    de 15 «chocan» en Camelot); se ve si casan y la voz se puede subir o bajar a mano
    («Tono de la voz», en semitonos).
  - **Duración**: si pasaría de 5 minutos (los del DJ: mediana 4:35), B acaba después de un
    estribillo con 8 compases de final instrumental.
  - Volumen: la voz 2,4 LU por debajo de la base (mediana de los ejemplos, de −0,4 a −5,9);
    en «Primero A, luego B» A se iguala al volumen de B.
  - La voz (o A entera) se estira por tramos, compás a compás contra la rejilla de la
    versión, así cae en su sitio también con tempo variable y en la rampa (en las pruebas,
    a menos de 5 ms de cada «1»).
  - En la vista de pistas, «Primero A, luego B» tiene una fila «Tema A» (A y el cambio de
    tempo); se arrastran el final de A y el del puente.
  - Al exportar: `A x B (Mashup) [BPM].mp3` con la carátula de A, el tempo y la tonalidad
    de la base, y en el XML de rekordbox (lista MASHUP) con su rejilla y hot cues (E =
    Intro, A = Voz y luego Estribillo, Puente / Cambio de tempo, Entra B, Final).
- **Mashup de tres canciones** (el 10 % de los mashups del USB del DJ y 5 de sus 14): con
  un mashup abierto, el botón **+** junto a las canciones (o clic derecho en el mashup →
  «Añadir una tercera canción…») y la tercera. Suena **A → B → C en fila**, como «Bandoleros
  x Badgyal x Conteo» (A 30 compases, B 38, C 60, puentes de ~6): A tal cual desde su intro
  hasta el final de su primer estribillo, el paso a B, **B tal cual desde su estribillo**
  16–32 compases (hasta el final de un estribillo), el paso a C y C hasta el final (o
  acortada tras un estribillo si pasaría de 6 minutos). Cada paso es como en «Primero A,
  luego B»: con tempos a menos de un 8 %, un **puente** de 6 compases (Corte, 4, 6 u 8)
  con la voz de la que sale sobre la base de la que entra y 2 compases sin graves (la que
  sale se estira al tempo de la siguiente); más lejos, **rampa** de tempo (graves −12 dB)
  o, con más de un 30 %, **parón**. Se llama `A x B x C (Mashup) [BPM].mp3`, o con los
  tempos que se oyen si cambia (`A x B x C (Mashup 88-104)`); hot cues E = Intro, A = Voz
  de A, B = Entra B, C = Entra C; lista MASHUP. En la vista de pistas: filas «Tema A»,
  «Puentes», «Tema B» y «Tema C»; se arrastran el final de A, el de cada puente y el de B.
  La **×** vuelve a dos canciones (y ⌘Z deshace).
  - **«Cómo: Una base, dos voces»** (la forma de «La placita x Buenos genes x La noche de
    anoche», del propio DJ): la base (batería, bajo y melodía) de una canción todo el rato y,
    por turnos encima, la voz de cada una de las otras dos: 8 compases de intro, la **1.ª
    voz** (su estrofa y su estribillo, 16–24 compases en frases de 8), la **2.ª voz** (la
    frase que acaba con su primer estribillo limpio, 16–24), opcionalmente **vuelve** el
    estribillo de la 1.ª y **entra la canción de la base** con su voz en el «1» de su
    estribillo (2 compases sin graves antes; opcional, también antes de la 1.ª voz). Un
    solo tempo, el de la base: solo se estiran las voces y como mucho un 8 %; si no, se
    avisa y va seguida. Las voces quedan 2,4 LU por debajo de la base y, al cambiar, la que
    sale deja un eco corto. **Base**: A, B o C; de serie, la del tempo del medio (así las
    voces se estiran menos; si empatan, B). Las pastillas dicen quién es la base y quién la
    voz; el tono de cada voz se mueve a mano. Se llama `A x B x C (Mashup) [BPM].mp3`; hot
    cues E = Intro, A = 1.ª voz, B = 2.ª voz, C = la vuelta o la entrada de la base. En la
    vista de pistas: filas «Intro», «Voz A», «Voz C», «Base» (también debajo de las voces) y
    «Final»; se arrastran el final de cada voz y el de la vuelta (de 4 en 4 compases; la
    vuelta a 0 deja su borde para sacarla).
- **Transición** (101 en el USB; 18 medidas compás a compás): clic derecho en una canción
  → «Transición a…» → la siguiente de la sesión, o «Tipo: Transición» en un mashup. Una
  edición corta para **cambiar de tempo** en la sesión, cada canción a su tempo: A tal cual
  16–32 compases desde su primer estribillo (empieza fuerte: en las referencias casi todas
  empiezan con el ritmo entero y A suena 7–48 compases, mediana ~28, antes del cambio),
  el **cambio** según la diferencia de tempo —hasta un 2 %: 4 compases de la voz de B
  sobre la base de A («Toneplay»); hasta un 30 %: rampa de 3–8 compases (~3 BPM por
  compás, graves −12 dB; 10 de 16); más: parón de 2 compases solo con la voz y B en el
  «1»—, **B tal cual desde su estribillo** 16–32 compases y 8 compases de final
  instrumental para mezclar con la siguiente. Se exporta como
  `A x B (Transition 97-126) [126].mp3` en la lista `TRANSITION` del XML, con la rejilla
  compás a compás (una marca de tempo por compás de la rampa) y hot cues E y A = el
  principio, B = el cambio (Rampa, Parón o Voz de B) y C = Entra B. Los bordes de A, de B
  y del final se arrastran en la vista de pistas.
- **Escuchar la mezcla** entre dos canciones con tempos a más de un 8 %: en vez de estirar
  la segunda, la primera acelera o frena en sus últimos compases (o se queda 2 compases sin
  graves si pasan de un 30 %) y la segunda entra a su tempo.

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
- Nombre: `Original (Live Mashup) [BPM].mp3` (`(Hype Intro)` en ese estilo, `(Hype Intro +
  Acapella Out)` si acaba a capela, `(Extended)`, `(Short Edit)`). El Hype con
  efectos es un live mashup (intro, a capela y final a capela): `(Live Mashup)`, no
  `(Hype Intro)`, que en el USB del DJ es la canción entera tras un ritmo. Los live mashup
  y las Hype Intro llevan además la tonalidad
  Camelot (`[8A]`) si la del original es fiable (de su etiqueta o su nombre, p. ej. de
  Mixed In Key), como el 61 % de los Live de una biblioteca real; con «Tonalidad en el
  nombre» la llevan todos, también con la detectada (aproximada).
- El nombre (y el título) sale limpio del original: sin sus etiquetas de BPM y tonalidad
  (`[81] [10B]`, `(100 Bpm)`, `4A - `, `- 9A`, `… Mashup 88Bpm)`) ni lo que añaden las
  pools y los renombradores (`[None]`, `[Reggaeton]`, `[89-123]`, `(Boxremixes)`,
  `[LOW-QL]`, `085 - Artista - …`, `@usuario`). Lo que es del título se queda:
  `(Remix)`, `(feat. X)`, `(Original Mix)`, `A x B`.
- Volumen: −8 LUFS de serie en una instalación nueva (los packs de las pools suenan a
  −8,3 los live y −8,0 las Hype Intro), −9, −11, −14 o el original; si ya habías elegido
  uno, se respeta. Siempre con limitador de pico real a −1 dB: si el limitador baja el
  volumen, se sube lo que falta y se vuelve a limitar, así llega al elegido (antes se
  quedaba 1–1,5 dB por debajo). Los pro llegan a −8 con picos por encima de 0 dB; aquí no.
  Esto vale para los live mashups y los mashups: el Extended y la Corta
  quedan al volumen del original (ver arriba).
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
  - Listas: una carpeta «VipLive» con una lista por tipo (`LIVE`, `HYPE INTRO`, `EXTENDED`,
    `CORTA`, `MASHUP`, `TRANSITION`, `ACAPELLA`, `INSTRUMENTAL`, `STEMS`) y `Fechas/DD-MM-AAAA` con lo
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
- **A capela e instrumental** («También el a capela y el instrumental»): la canción entera
  con el mismo criterio de volumen que los stems y la versión elegida, no igualados cada
  uno por su lado. En un live, una sola ganancia, la que pone la canción entera (a capela +
  instrumental) a los LUFS de Ajustes, y el mismo limitador; en un Extended o una Corta, el
  volumen del original. Así suman la canción al volumen de la versión (en dos canciones
  reales, a 0,1–0,4 dB del live) y el a capela queda al nivel de la voz en el tema: antes,
  igualado solo a −9 LUFS, salía 4–5 dB más fuerte que la voz al ponerlo encima. Si uno
  pasa del techo por su cuenta (la voz y la base se tapan en parte los picos en la suma),
  su limitador solo toca esos picos.

## Cómo funciona

| Paso | Herramienta |
|---|---|
| Separar la voz | Mel-Band RoFormer «Kim Vocal 2» ([pesos](https://huggingface.co/KimberleyJSN/melbandroformer), MIT; código de [ZFTurbo](https://github.com/ZFTurbo/Music-Source-Separation-Training), MIT), en la GPU del Mac: a capelas con muchos menos restos de instrumentos (SDR de la voz 11,0 dB frente a 8,3 de Demucs en el banco Multisong de MVSEP) |
| Separar batería, bajo y melodía | [Demucs](https://github.com/facebookresearch/demucs) (`htdemucs_ft`) sobre el instrumental; la melodía es lo que queda, así los cuatro stems suman la canción |
| Tempo | si la etiqueta o el nombre del archivo dicen el doble o la mitad, se dobla o se parte solo si el resultado queda entre 76 y 152 BPM (muchas etiquetas cuentan el reguetón a doble tempo: «176» en una de 88) · rejilla de tempo fijo ajustada a los golpes de batería y bajo, y después a donde empieza el golpe del bombo (±1 ms; en los bombos con barrido de tono, como los 808, el grave llega 10–40 ms más tarde y la línea no se va con él). Si la canción se tocó sin claqueta y el tempo se mueve (≥ 13 ms de deriva), la rejilla sigue los pulsos reales de beat_this pegados al bombo, compás a compás. El tempo se pliega a 76–152 BPM, salvo los temas de 152–162 (dembow rápido, hard techno), que salían a la mitad: si queda en 76–81 y los pulsos de beat_this van al doble, se dobla (en 298 pistas del USB del DJ con BPM fiable —el del nombre igual al de rekordbox—, errores de octava del 8,1 % al 1,0 %) |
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
