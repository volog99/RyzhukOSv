"""RyzhukOS: la costruzione del marchio, in versione cinematografica.

La sequenza racconta cosa fa il prodotto, in quest'ordine:

  0,6 s   si accende il nucleo: il nodo centrale, con un lampo di luce
  1,4 s   dal nucleo partono tre tracce di luce, i collegamenti
  2,5 s   in fondo a ogni traccia si accende un agente, con una scintilla
  2,7 s   dagli agenti corrono i bordi: il perimetro del sistema si chiude
  3,6 s   192 schegge di cristallo arrivano dal buio e si incastrano,
          dalle piu' vicine al nucleo alle piu' lontane
  6,5 s   le schegge si fondono nelle 12 facce del logo approvato,
          il neon si accende pieno, passa il primo riflesso
  6,7 s   il cubo, costruito al centro, scivola al suo posto a sinistra
  7,4 s   la scritta RYZHUK entra lettera per lettera, poi OS, poi la riga
  ~10,5 s il logo e' finito e respira: bagliore, battito, riflessi, luce sulla scritta

Il dettaglio in piu' (le schegge) serve solo durante la costruzione: alla fine
il logo e' identico a quello statico, faccia per faccia.
"""

import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(__file__))
import genera as g
from testo import cap_height, shape_glyphs

OUT = "out/animati"
os.makedirs(OUT, exist_ok=True)
C, V, HEX, YY, P = g.C, g.V, g.HEX, g.YY, g.P

T_CORE, T_Y, T_Y_DUR, T_AGENT, T_HEX, T_HEX_DUR = 0.6, 1.4, 1.1, 2.5, 2.7, 1.3
T_SHARD0, T_SHARD1, T_SHARD_DUR = 3.6, 5.6, 1.1
T_SETTLE, T_WORD = 6.5, 7.4
T_SLIDE, T_SLIDE_DUR = 6.7, 1.4
T_IDLE = 7.6

CSS = f"""
@keyframes fadeIn {{ from {{ opacity: 0; }} to {{ opacity: 1; }} }}
@keyframes fadeOut {{ from {{ opacity: 1; }} to {{ opacity: 0; }} }}
.fade {{ opacity: 0; animation: fadeIn var(--t, .8s) ease-out forwards; animation-delay: var(--d); }}
@keyframes coreIn {{ 0% {{ opacity: 0; transform: scale(0); }} 55% {{ opacity: 1; transform: scale(1.7); }} 100% {{ opacity: 1; transform: scale(1); }} }}
.core {{ transform-box: fill-box; transform-origin: center; opacity: 0; animation: coreIn 1.2s cubic-bezier(.2,.8,.3,1) {T_CORE}s forwards; }}
@keyframes flare {{ 0% {{ opacity: 0; transform: scale(.2); }} 35% {{ opacity: .95; transform: scale(1); }} 100% {{ opacity: 0; transform: scale(1.8); }} }}
.flare {{ transform-box: fill-box; transform-origin: center; opacity: 0; animation: flare 2.2s ease-out {T_CORE}s forwards; }}
@keyframes ringIn {{ from {{ opacity: 0; transform: scale(.3); }} to {{ opacity: .85; transform: scale(1); }} }}
@keyframes nodePulse {{ 0%, 100% {{ transform: scale(1); opacity: .85; }} 50% {{ transform: scale(1.4); opacity: .3; }} }}
.node-ring {{ transform-box: fill-box; transform-origin: center; opacity: 0;
  animation: ringIn .9s cubic-bezier(.2,.8,.3,1) {T_CORE + 0.7}s forwards, nodePulse 2.6s ease-in-out {T_IDLE + 0.4}s infinite; }}
@keyframes draw {{ to {{ stroke-dashoffset: 0; }} }}
.draw {{ stroke-dasharray: 1; stroke-dashoffset: 1; animation: draw var(--t) cubic-bezier(.55,.05,.25,1) forwards; animation-delay: var(--d); }}
@keyframes nodeIn {{ 0% {{ opacity: 0; transform: scale(.2); }} 70% {{ opacity: 1; transform: scale(1.45); }} 100% {{ opacity: 1; transform: scale(1); }} }}
.agent {{ transform-box: fill-box; transform-origin: center; opacity: 0; animation: nodeIn .6s cubic-bezier(.2,.8,.3,1) forwards; animation-delay: var(--d); }}
@keyframes spark {{ 0% {{ opacity: 0; transform: scale(1); }} 15% {{ opacity: 1; }} 100% {{ opacity: 0; transform: scale(4.2); }} }}
.spark {{ transform-box: fill-box; transform-origin: center; opacity: 0; animation: spark 1s ease-out forwards; animation-delay: var(--d); }}
@keyframes shardIn {{ 0% {{ opacity: 0; transform: translate(var(--dx), var(--dy)) rotate(var(--r)) scale(.35); }}
  35% {{ opacity: 1; }} 100% {{ opacity: 1; transform: none; }} }}
.shard {{ transform-box: fill-box; transform-origin: center; opacity: 0; animation: shardIn {T_SHARD_DUR}s cubic-bezier(.16,.84,.3,1) forwards; animation-delay: var(--d); }}
.shards {{ animation: fadeOut .7s ease-in-out {T_SETTLE + 0.15}s forwards; }}
.facets-final {{ opacity: 0; animation: fadeIn .7s ease-in-out {T_SETTLE}s forwards; }}
.blueprint {{ animation: fadeOut .8s ease-in-out {T_SETTLE + 0.2}s forwards; }}
.neon-full {{ opacity: 0; animation: fadeIn .8s ease-out {T_SETTLE}s forwards; }}
@keyframes glowIn {{ 0% {{ opacity: 0; }} 40% {{ opacity: .95; }} 100% {{ opacity: .45; }} }}
@keyframes glowPulse {{ 0%, 100% {{ opacity: .18; }} 50% {{ opacity: .8; }} }}
.glow {{ opacity: 0; animation: glowIn 1.4s ease-out {T_SETTLE + 0.2}s forwards, glowPulse 3s ease-in-out {T_IDLE + 1}s infinite; }}
@keyframes shimmerSweep {{
  0% {{ transform: translateX(-160%) rotate(-22deg); opacity: 0; }}
  10% {{ opacity: .5; }} 45% {{ opacity: .4; }}
  60% {{ transform: translateX(160%) rotate(-22deg); opacity: 0; }}
  100% {{ transform: translateX(160%) rotate(-22deg); opacity: 0; }} }}
.shimmer {{ opacity: 0; animation: shimmerSweep 6.5s ease-in-out {T_SETTLE + 0.5}s infinite; animation-fill-mode: backwards; }}
@keyframes twinkle {{ 0%, 100% {{ opacity: .25; transform: scale(.75); }} 50% {{ opacity: 1; transform: scale(1.2); }} }}
.sparkle {{ transform-box: fill-box; transform-origin: center; animation: twinkle 2.4s ease-in-out infinite; }}
@keyframes trailDrift {{ 0%, 100% {{ transform: translateX(-22px); }} 50% {{ transform: translateX(22px); }} }}
.trail {{ animation: trailDrift 9s ease-in-out infinite; }}
@keyframes cloudDrift {{ 0%, 100% {{ transform: translate(0,0); }} 50% {{ transform: translate(14px,-10px); }} }}
.cloud {{ animation: cloudDrift 14s ease-in-out infinite; }}
@keyframes glyphIn {{ 0% {{ opacity: 0; transform: translateY(26px) scale(.94); }} 100% {{ opacity: 1; transform: none; }} }}
.glyph {{ transform-box: fill-box; transform-origin: center bottom; opacity: 0; animation: glyphIn 1s cubic-bezier(.2,.8,.3,1) forwards; animation-delay: var(--d); }}
@keyframes growY {{ from {{ transform: scaleY(0); }} to {{ transform: scaleY(1); }} }}
.grow-y {{ transform-box: fill-box; transform-origin: center; transform: scaleY(0); animation: growY .8s cubic-bezier(.2,.8,.3,1) forwards; animation-delay: var(--d); }}
@keyframes growX {{ from {{ transform: scaleX(0); }} to {{ transform: scaleX(1); }} }}
.grow-x {{ transform-box: fill-box; transform-origin: left center; transform: scaleX(0); animation: growX .8s cubic-bezier(.2,.8,.3,1) forwards; animation-delay: var(--d); }}
.tag {{ opacity: 0; animation: fadeIn .6s ease-out forwards; animation-delay: var(--d); }}
@keyframes scorri {{ 0% {{ transform: translateX(var(--dx)) scale(1.12); }} 100% {{ transform: none; }} }}
.scorri {{ transform-origin: 150px 150px; animation: scorri {T_SLIDE_DUR}s cubic-bezier(.65,0,.35,1) {T_SLIDE}s both; }}
@media (prefers-reduced-motion: reduce) {{
  * {{ animation: none !important; }}
  .fade, .core, .agent, .facets-final, .neon-full, .glyph, .tag {{ opacity: 1 !important; }}
  .node-ring {{ opacity: .85 !important; }} .glow {{ opacity: .45 !important; }}
  .shards, .blueprint, .flare, .spark, .shimmer {{ opacity: 0 !important; }}
  .draw {{ stroke-dashoffset: 0 !important; }}
  .grow-x, .grow-y, .scorri {{ transform: none !important; }}
}}
"""


def lerp(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def facet_data():
    """Le 12 facce del logo statico, identiche: (triangolo, tono)."""
    facce = [
        ((C, V[5], V[0], V[1]), (0.95, 0.84, 0.74, 0.88)),
        ((C, V[3], V[4], V[5]), (0.60, 0.50, 0.40, 0.54)),
        ((C, V[1], V[2], V[3]), (0.32, 0.22, 0.12, 0.26)),
    ]
    out = []
    for (a, b, c, d), tons in facce:
        q = lerp(b, d, 0.45)
        r = lerp(a, d, 0.5)
        for tri, t in zip([(b, c, q), (q, c, d), (a, b, r), (b, d, r)], tons):
            out.append((tri, t))
    return out


def shards_of(tri, rnd, level=2):
    """Divide un triangolo in 4**level schegge; i punti interni sono spostati un poco,
    cosi' le schegge sembrano rotte e non tagliate con il righello."""
    A, B, Cc = tri

    def on_boundary(p, q):
        for u, v in ((A, B), (B, Cc), (Cc, A)):

            def col(z):  # z sul segmento u-v?
                cross = (v[0] - u[0]) * (z[1] - u[1]) - (v[1] - u[1]) * (z[0] - u[0])
                return abs(cross) < 1e-6 * max(1, math.dist(u, v) ** 2)

            if col(p) and col(q):
                return True
        return False

    cache = {}

    def mid(p, q):
        k = tuple(sorted([(round(p[0], 4), round(p[1], 4)), (round(q[0], 4), round(q[1], 4))]))
        if k not in cache:
            m = lerp(p, q, 0.5)
            if not on_boundary(p, q):
                L = math.dist(p, q)
                m = (m[0] + rnd.uniform(-0.12, 0.12) * L, m[1] + rnd.uniform(-0.12, 0.12) * L)
            cache[k] = m
        return cache[k]

    tris = [tri]
    for _ in range(level):
        nxt = []
        for a, b, c in tris:
            ab, bc, ca = mid(a, b), mid(b, c), mid(c, a)
            nxt += [(a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca)]
        tris = nxt
    return tris


def shard_layer(tema):
    rnd = random.Random(11)
    items = []
    for tri, t in facet_data():
        for s in shards_of(tri, rnd):
            cx = sum(p[0] for p in s) / 3
            cy = sum(p[1] for p in s) / 3
            items.append((s, t, cx, cy))
    maxd = max(math.dist((cx, cy), C) for _, _, cx, cy in items)
    out = []
    for s, t, cx, cy in items:
        dist = math.dist((cx, cy), C)
        ang = math.atan2(cy - C[1], cx - C[0]) + rnd.uniform(-0.5, 0.5)
        mag = rnd.uniform(70, 150)
        dx, dy = math.cos(ang) * mag, math.sin(ang) * mag
        delay = T_SHARD0 + (dist / maxd) * (T_SHARD1 - T_SHARD0) + rnd.uniform(0, 0.25)
        tone = t + rnd.uniform(-0.05, 0.05)
        out.append(
            f'<polygon class="shard" style="--d:{delay:.3f}s;--dx:{dx:.1f}px;--dy:{dy:.1f}px;--r:{rnd.uniform(-35, 35):.0f}deg" '
            f'points="{P(s)}" fill="{g.ramp(tone, tema["ramp"])}" stroke="{tema["facet_stroke"]}" stroke-width=".8" stroke-linejoin="round"/>'
        )
    return "\n    ".join(out), len(items)


def final_facets(tema):
    return "\n      ".join(
        f'<polygon points="{P(tri)}" fill="{g.ramp(t, tema["ramp"])}" stroke="{tema["facet_stroke"]}" stroke-width="1.4" stroke-linejoin="round"/>'
        for tri, t in facet_data()
    )


# i bordi partono dagli agenti (vertici 5, 1, 3) e corrono verso i vertici liberi
EDGES = [(5, 0), (5, 4), (1, 0), (1, 2), (3, 2), (3, 4)]
BRANCHES = [5, 1, 3]


def edge_paths(paint, width, cls, extra=""):
    return "".join(
        f'<path class="draw {cls}" style="--d:{T_HEX + (i // 2) * 0.12:.2f}s;--t:{T_HEX_DUR}s" pathLength="1" '
        f'd="M {V[a][0]:.2f},{V[a][1]:.2f} L {V[b][0]:.2f},{V[b][1]:.2f}" fill="none" stroke="{paint}" '
        f'stroke-width="{width}" stroke-linecap="round" {extra}/>'
        for i, (a, b) in enumerate(EDGES)
    )


def branch_paths(paint, width, extra=""):
    return "".join(
        f'<path class="draw" style="--d:{T_Y + i * 0.15:.2f}s;--t:{T_Y_DUR}s" pathLength="1" '
        f'd="M {C[0]},{C[1]} L {V[k][0]:.2f},{V[k][1]:.2f}" fill="none" stroke="{paint}" '
        f'stroke-width="{width}" stroke-linecap="round" {extra}/>'
        for i, k in enumerate(BRANCHES)
    )


def agents(fill, neon, r=11):
    out = []
    for i, k in enumerate(BRANCHES):
        d = T_Y + i * 0.15 + T_Y_DUR - 0.05
        x, y = V[k]
        out.append(
            f'<circle class="spark" style="--d:{d:.2f}s" cx="{x:.2f}" cy="{y:.2f}" r="{r}" fill="none" stroke="{neon}" stroke-width="3"/>'
            f'<circle class="agent" style="--d:{d:.2f}s" cx="{x:.2f}" cy="{y:.2f}" r="{r}" fill="{fill}"/>'
        )
    return "".join(out)


SPARKLES = [
    (118, 96, 12, 28, "#EAF6FB", 0),
    (486, 150, 8, 20, "#F6DFA9", 0.3),
    (108, 432, 8, 16, "#EAF6FB", 0.6),
    (470, 400, 12, 24, "#F6DFA9", 0.9),
    (300, 36, 8, 16, "#EAF6FB", 0.4),
]


def sparkle(x, y, w, h, col, d):
    return (
        f'<path class="sparkle" style="animation-delay:{d}s" fill="{col}" '
        f'd="M {x},{y} Q {x + w / 2},{y + w / 2} {x + w},{y} Q {x + w / 2},{y + h / 2} {x + w},{y + h} Q {x + w / 2},{y + h - w / 2} {x},{y + h} Q {x + w / 2},{y + h / 2} {x},{y} Z"/>'
    )


def icona(tema_nome, sfondo=False, pid="i", interno=False):
    t = g.TEMI[tema_nome]
    neon = f"url(#{pid}neon)"
    shards, n = shard_layer(t)
    bgdefs = tile = back = front = ""
    if sfondo:
        bgdefs = (
            f'<radialGradient id="{pid}bg" cx="50%" cy="34%" r="80%"><stop offset="0%" stop-color="#17293F"/><stop offset="55%" stop-color="#0A1220"/><stop offset="100%" stop-color="#03060B"/></radialGradient>'
            f'<radialGradient id="{pid}c1" cx="50%" cy="50%" r="50%"><stop offset="0%" stop-color="#2B3B5C" stop-opacity=".5"/><stop offset="100%" stop-color="#2B3B5C" stop-opacity="0"/></radialGradient>'
            f'<radialGradient id="{pid}c2" cx="50%" cy="50%" r="50%"><stop offset="0%" stop-color="#3A2A4A" stop-opacity=".35"/><stop offset="100%" stop-color="#3A2A4A" stop-opacity="0"/></radialGradient>'
            f'<linearGradient id="{pid}tc" x1="0" y1="0" x2="1" y2="0"><stop offset="0%" stop-color="#2CD6F5" stop-opacity="0"/><stop offset="45%" stop-color="#2CD6F5" stop-opacity=".5"/><stop offset="100%" stop-color="#2CD6F5" stop-opacity="0"/></linearGradient>'
            f'<linearGradient id="{pid}tg" x1="0" y1="0" x2="1" y2="0"><stop offset="0%" stop-color="#EBAE4C" stop-opacity="0"/><stop offset="55%" stop-color="#EBAE4C" stop-opacity=".45"/><stop offset="100%" stop-color="#EBAE4C" stop-opacity="0"/></linearGradient>'
            f'<filter id="{pid}soft" x="-100%" y="-100%" width="300%" height="300%"><feGaussianBlur stdDeviation="13"/></filter>'
            f'<clipPath id="{pid}tile"><rect width="600" height="600" rx="132"/></clipPath>'
        )
        tile = f'<rect class="fade" style="--d:0s;--t:1s" width="600" height="600" rx="132" fill="url(#{pid}bg)"/>'
        back = f"""<g class="fade" style="--d:.3s;--t:2s" clip-path="url(#{pid}tile)">
    <circle class="cloud" cx="150" cy="120" r="180" fill="url(#{pid}c1)"/>
    <circle class="cloud" cx="470" cy="90" r="150" fill="url(#{pid}c2)" style="animation-delay:-6s"/>
    <path class="trail" d="M -40,470 C 90,430 190,510 320,462 C 430,424 520,486 640,452 L 640,560 L -40,560 Z" fill="url(#{pid}tc)" opacity=".55" filter="url(#{pid}soft)"/>
    <path class="trail" d="M -40,500 C 120,540 240,470 360,510 C 460,542 540,494 640,520 L 640,600 L -40,600 Z" fill="url(#{pid}tg)" opacity=".5" filter="url(#{pid}soft)" style="animation-delay:-4s"/>
  </g>"""
        front = (
            f'<g class="fade" style="--d:{T_SETTLE + 0.6}s;--t:1.2s">'
            + "".join(sparkle(*s) for s in SPARKLES)
            + "</g>"
        )
    extra_css = ""
    if tema_nome == "chiaro":
        # su fondo chiaro il bagliore pieno sporca il bordo: respira piu' piano
        extra_css = (
            f"@keyframes glowInL {{ 0% {{ opacity: 0; }} 40% {{ opacity: .5; }} 100% {{ opacity: .25; }} }}"
            f"@keyframes glowPulseL {{ 0%, 100% {{ opacity: .12; }} 50% {{ opacity: .35; }} }}"
            f".glow {{ animation: glowInL 1.4s ease-out {T_SETTLE + 0.2}s forwards, glowPulseL 3s ease-in-out {T_IDLE + 1}s infinite; }}"
            f"@media (prefers-reduced-motion: reduce) {{ .glow {{ opacity: .25 !important; }} }}"
        )
    defs = f"""<defs>
    <style>{CSS}{extra_css}</style>
    <linearGradient id="{pid}neon" gradientUnits="userSpaceOnUse" x1="60" y1="60" x2="540" y2="540">{g.stops(t["neon"])}</linearGradient>
    <radialGradient id="{pid}fl"><stop offset="0" stop-color="#FFFFFF"/><stop offset=".35" stop-color="#9FEFFF" stop-opacity=".7"/><stop offset="1" stop-color="#00E5FF" stop-opacity="0"/></radialGradient>
    <filter id="{pid}glow" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="9"/></filter>
    <filter id="{pid}ombra" x="-30%" y="-30%" width="160%" height="160%"><feDropShadow dx="0" dy="12" stdDeviation="16" flood-color="#000000" flood-opacity="{t["shadow"]}"/></filter>
    <clipPath id="{pid}hex"><path d="{HEX}"/></clipPath>{bgdefs}
  </defs>"""
    corpo = f"""
  {tile}
  {back}
  <g {'transform="translate(57 57) scale(0.81)"' if sfondo else ""}>
    <g class="blueprint">
      {branch_paths(neon, 3.5)}
      {edge_paths(neon, 3.5, "")}
    </g>
    <g class="shards">
    {shards}
    </g>
    <g class="facets-final" filter="url(#{pid}ombra)">
      {final_facets(t)}
      <g clip-path="url(#{pid}hex)"><rect class="shimmer" x="-80" y="150" width="760" height="46" fill="#FFFFFF" transform="rotate(-22 300 300)"/></g>
    </g>
    <path class="glow" d="{HEX}" fill="none" stroke="{neon}" stroke-width="16" stroke-linejoin="round" filter="url(#{pid}glow)"/>
    <path class="glow" d="{YY}" fill="none" stroke="{neon}" stroke-width="14" stroke-linecap="round" stroke-linejoin="round" filter="url(#{pid}glow)"/>
    <g class="neon-full">
      <path d="{HEX}" fill="none" stroke="{neon}" stroke-width="7" stroke-linejoin="round"/>
      <path d="{YY}" fill="none" stroke="#03060B" stroke-width="13" stroke-linecap="round" stroke-linejoin="round" opacity=".45"/>
      <path d="{YY}" fill="none" stroke="{neon}" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/>
    </g>
    {agents(t["node"], neon)}
    <circle class="flare" cx="300" cy="300" r="90" fill="url(#{pid}fl)"/>
    <circle class="core" cx="300" cy="300" r="14" fill="{t["node"]}"/>
    <circle class="node-ring" cx="300" cy="300" r="30" fill="none" stroke="{neon}" stroke-width="4"/>
  </g>
  {front}"""
    if interno:
        return defs, corpo, n
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 600" width="600" height="600">\n  {defs}{corpo}\n</svg>',
        n,
    )


def icona_linea(colore=None, tema_nome="scuro", sp=30, pid="l", interno=False):
    """Senza facce: nucleo, tracce, agenti, perimetro. Stessa storia, solo linee."""
    t = g.TEMI[tema_nome]
    paint = colore or f"url(#{pid}neon)"
    grad = (
        ""
        if colore
        else f'<linearGradient id="{pid}neon" gradientUnits="userSpaceOnUse" x1="60" y1="60" x2="540" y2="540">{g.stops(t["neon"])}</linearGradient>'
    )
    dot = colore or ("#FDFEFF" if tema_nome == "scuro" else t["node"])
    defs = f"<defs><style>{CSS}</style>{grad}</defs>"
    corpo = f"""
  {edge_paths(paint, sp, "", 'stroke-linejoin="round"')}
  {branch_paths(paint, f"{sp * 0.9:.1f}")}
  {"".join(f'<circle class="spark" style="--d:{T_Y + i * 0.15 + T_Y_DUR - 0.05:.2f}s" cx="{V[k][0]:.2f}" cy="{V[k][1]:.2f}" r="{sp * 0.55:.1f}" fill="none" stroke="{paint}" stroke-width="3"/>' for i, k in enumerate(BRANCHES))}
  <circle class="core" cx="300" cy="300" r="{sp * 1.25:.1f}" fill="{dot}"/>"""
    if interno:
        return defs, corpo
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 600" width="600" height="600">\n  {defs}{corpo}\n</svg>'


def logotipo(tema_nome, tagline="SISTEMA OPERATIVO PER AGENTI", pid="w", mono=None):
    t = g.TEMI[tema_nome]
    icon_size, gap = 300, 56
    ch = cap_height(700, 104)
    x = icon_size + gap
    base = 150 + ch / 2 - 22
    g1 = shape_glyphs("RYZHUK", 700, 104, 0.005, x - 6.9, base)
    w1 = g1[-1][1][2] - (x - 6.9) + 6.9
    xdiv = g1[-1][1][2] + 26
    ch2 = cap_height(700, 58)
    g2 = shape_glyphs("OS", 700, 58, 0.10, xdiv + 2 + 26, base - (ch - ch2) / 2)
    tag_base = base + 44
    xt = x + 36 + 14
    g3 = shape_glyphs(tagline.replace(" ", " "), 500, 16, 0.5, xt, tag_base)
    right = max(g2[-1][1][2], g3[-1][1][2]) + 8
    W, H = math.ceil(right), 300
    if mono:
        idefs, icorpo = icona_linea(mono, tema_nome, 30, pid=pid + "i", interno=True)
        f1 = f2 = f3 = div = line = mono
        grads = ""
    else:
        idefs, icorpo, _ = icona(tema_nome, pid=pid + "i", interno=True)
        f1, f2, f3 = f"url(#{pid}w)", f"url(#{pid}o)", t["tag"]
        div, line = f"url(#{pid}d)", t["tagline"]
        sw = w1
        grads = (
            f'<linearGradient id="{pid}w" gradientUnits="userSpaceOnUse" x1="{x}" y1="{base - ch}" x2="{x + sw}" y2="{base}">{g.stops(t["word"])}'
            f'<animateTransform attributeName="gradientTransform" type="translate" values="{-0.35 * sw:.1f} 0; {0.9 * sw:.1f} 0; {-0.35 * sw:.1f} 0" '
            f'keyTimes="0;0.5;1" calcMode="spline" keySplines=".42 0 .58 1;.42 0 .58 1" dur="6s" begin="10.2s" repeatCount="indefinite"/></linearGradient>'
            f'<linearGradient id="{pid}o" gradientUnits="userSpaceOnUse" x1="{g2[0][1][0]}" y1="{g2[0][1][1]}" x2="{g2[-1][1][2]}" y2="{g2[-1][1][3]}">{g.stops(t["os"])}</linearGradient>'
            f'<linearGradient id="{pid}d" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{t["divider"]}" stop-opacity="0"/>'
            f'<stop offset=".5" stop-color="{t["divider"]}"/><stop offset="1" stop-color="{t["divider"]}" stop-opacity="0"/></linearGradient>'
        )
    lettere = "".join(
        f'<path class="glyph" style="--d:{T_WORD + i * 0.14:.2f}s" d="{d}" fill="{f1}"/>'
        for i, (d, b) in enumerate(g1)
    )
    osl = "".join(
        f'<path class="glyph" style="--d:{T_WORD + 1.05 + i * 0.16:.2f}s" d="{d}" fill="{f2}"/>'
        for i, (d, b) in enumerate(g2)
    )
    riga = "".join(
        f'<path class="tag" style="--d:{T_WORD + 1.55 + i * 0.035:.3f}s" d="{d}" fill="{f3}"/>'
        for i, (d, b) in enumerate(g3)
    )
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">
  <defs>{grads}</defs>
  <g class="scorri" style="--dx:{W / 2 - icon_size / 2:.1f}px">
  <svg x="0" y="0" width="{icon_size}" height="{icon_size}" viewBox="0 0 600 600" overflow="visible">{idefs}{icorpo}</svg>
  </g>
  {lettere}
  <rect class="grow-y" style="--d:{T_WORD + 0.75:.2f}s" x="{xdiv:.2f}" y="{base - ch - 4:.2f}" width="2" height="{ch + 8:.2f}" fill="{div}"/>
  {osl}
  <rect class="grow-x" style="--d:{T_WORD + 1.4:.2f}s" x="{x:.2f}" y="{tag_base - 5.5:.2f}" width="36" height="1" fill="{line}"/>
  {riga}
</svg>"""


if __name__ == "__main__":
    import glob
    import xml.dom.minidom

    for f in glob.glob(OUT + "/*.svg"):
        os.remove(f)
    ic, n = icona("scuro")
    files = {
        "ryzhukos-icona-animata.svg": ic,
        "ryzhukos-icona-chiaro-animata.svg": icona("chiaro", pid="c")[0],
        "ryzhukos-icona-app-animata.svg": icona("scuro", sfondo=True, pid="a")[0],
        "ryzhukos-icona-linea-animata.svg": icona_linea(None, "scuro", 30),
        "ryzhukos-logo-scuro-animato.svg": logotipo("scuro"),
        "ryzhukos-logo-chiaro-animato.svg": logotipo("chiaro", pid="k"),
        "ryzhukos-logo-scuro-en-animato.svg": logotipo("scuro", "AGENT OPERATING SYSTEM", pid="e"),
        "ryzhukos-logo-mono-bianco-animato.svg": logotipo("scuro", pid="mb", mono="#FFFFFF"),
        "ryzhukos-logo-mono-nero-animato.svg": logotipo("chiaro", pid="mn", mono="#0A1220"),
    }
    for name, svg in files.items():
        path = os.path.join(OUT, name)
        open(path, "w", encoding="utf-8").write(svg)
        xml.dom.minidom.parse(path)
    print(
        "schegge per icona:",
        n,
        "| file:",
        len(files),
        "| peso logo scuro:",
        os.path.getsize(OUT + "/ryzhukos-logo-scuro-animato.svg") // 1024,
        "kB",
    )
