// Alargar y acortar las partes arrastrando sus bordes (viplive/partdrag.py): cuadrar el
// ratón a las líneas de compás y saber cómo quedan las partes mientras se arrastra.
// e: un borde de vl.partEdges ({id, t, bar, mode, lo, hi, unit, handles…}).
.pragma library

// tiempo de la línea de compás k (fuera de la versión, con la duración del último compás)
function barT(bars, k) {
    var n = bars.length
    if (n < 2) return 0
    if (k < 0) return bars[0] + k * (bars[1] - bars[0])
    if (k < n) return bars[k]
    return bars[n - 1] + (k - (n - 1)) * (bars[n - 1] - bars[n - 2])
}

// la línea de compás más cercana a t (también pasado el final)
function barNear(bars, t) {
    var n = bars.length
    if (n < 2) return 0
    if (t >= bars[n - 1]) return n - 1 + Math.round((t - bars[n - 1]) / (bars[n - 1] - bars[n - 2]))
    if (t <= bars[0]) return 0
    var lo = 0, hi = n - 1
    while (hi - lo > 1) { var m = (lo + hi) >> 1; if (bars[m] <= t) lo = m; else hi = m }
    return t - bars[lo] < bars[hi] - t ? lo : hi
}

// compases que se mueve el borde e si se suelta en t. value / sign: la parte que se coge
// (sus compases ahora; +1 si es su borde derecho). Con phrase (⇧), esa parte queda en
// múltiplos de 4 compases.
function snap(e, bars, t, phrase, value, sign) {
    var d = barNear(bars, t) - e.bar
    if (phrase) {
        var n4 = Math.round((value + sign * d) / 4) * 4
        if (n4 < 4) n4 = Math.min(4, Math.max(value + sign * d, 0))
        d = (n4 - value) * sign
    }
    if (e.unit > 1) d = Math.round(d / e.unit) * e.unit
    return Math.max(e.lo, Math.min(e.hi, d))
}

// dónde queda una parte [t0, t1) si el borde e pasa a tNew: con «ripple» lo de después
// se desplaza; con «roll» solo se mueven los dos lados de ese borde
function span(t0, t1, e, tNew) {
    var eps = 0.05, dt = tNew - e.t
    if (e.mode === "ripple") {
        if (t0 >= e.t - eps) return [t0 + dt, t1 + dt]
        if (Math.abs(t1 - e.t) < eps) return [t0, tNew]
        return [t0, t1]
    }
    var a = t0, b = t1
    // una parte a 0 compases sale entre las dos: la de la izquierda no se mueve
    if (Math.abs(t1 - e.t) < eps && !e.zero) b = tNew
    if (Math.abs(t0 - e.t) < eps) a = tNew
    return [a, b]
}

// compases y duración de la parte que se coge (h: uno de e.handles) con el borde en tNew
function partAfter(h, d, tNew) {
    var end = h.side === "end"
    return { bars: h.value + (end ? d : -d), len: end ? tNew - h.t0 : h.t1 - tNew }
}

function fmt(t) {
    t = Math.max(0, t)
    var s = Math.round(t) % 60, m = Math.floor(Math.round(t) / 60)
    return m + ":" + (s < 10 ? "0" : "") + s
}

// «Intro · 16 comp. · 0:32» («Sin intro» si desaparece)
function label(h, d, tNew) {
    var p = partAfter(h, d, tNew)
    if (p.bars <= 0) return "Sin " + h.name.toLowerCase()
    return h.name + " · " + p.bars + " comp. · " + fmt(p.len)
}
