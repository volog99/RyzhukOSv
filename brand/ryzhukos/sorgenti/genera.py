"""Genera il marchio RyzhukOS: icona a cristallo, versione a linea, logotipo, favicon."""

import math
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from testo import cap_height, shape

OUT = "out"
os.makedirs(OUT, exist_ok=True)
C = (300.0, 300.0)
R = 232.0


def vert(k, r=R):
    a = math.radians(-90 + 60 * k)
    return (C[0] + r * math.cos(a), C[1] + r * math.sin(a))


V = [vert(k) for k in range(6)]  # 0 alto, 1 alto-dx, 2 basso-dx, 3 basso, 4 basso-sx, 5 alto-sx


def P(pts):
    return " ".join(f"{x:.2f},{y:.2f}" for x, y in pts)


HEX = "M " + " L ".join(f"{x:.2f},{y:.2f}" for x, y in V) + " Z"
YY = f"M {V[5][0]:.2f},{V[5][1]:.2f} L {C[0]},{C[1]} L {V[1][0]:.2f},{V[1][1]:.2f} M {C[0]},{C[1]} L {V[3][0]:.2f},{V[3][1]:.2f}"

TEMI = {
    "scuro": dict(
        neon=[
            ("0", "#00E5FF"),
            (".35", "#3FE0FF"),
            (".5", "#FFFFFF"),
            (".65", "#FFC85C"),
            ("1", "#FF9226"),
        ],
        ramp=("#1E2835", "#8FA6B4", "#F2FBFF"),
        facet_stroke="rgba(3,9,16,0.38)",
        node="#FDFEFF",
        word=[
            ("0", "#93A2B6"),
            (".12", "#FBFDFF"),
            (".24", "#C4CEDA"),
            (".40", "#93A2B6"),
            ("1", "#93A2B6"),
        ],
        os=[("0", "#00E5FF"), (".45", "#FFFFFF"), ("1", "#FF9226")],
        divider="#4A5C74",
        tag="#7488A3",
        tagline="#3E5473",
        glow=0.55,
        shadow=0.5,
    ),
    "chiaro": dict(
        neon=[
            ("0", "#007A9E"),
            (".35", "#019CC2"),
            (".5", "#3A4658"),
            (".65", "#C98A2E"),
            ("1", "#A8621A"),
        ],
        ramp=("#2A3542", "#9DB3C0", "#F2FBFF"),
        facet_stroke="rgba(8,16,28,0.30)",
        node="#0A1220",
        word=[
            ("0", "#0A1220"),
            (".12", "#4A5C74"),
            (".24", "#22314A"),
            (".40", "#0A1220"),
            ("1", "#0A1220"),
        ],
        os=[("0", "#007A9E"), (".45", "#3A4658"), ("1", "#A8621A")],
        divider="#A9B6C6",
        tag="#5B6B80",
        tagline="#A9B6C6",
        glow=0.25,
        shadow=0.18,
    ),
}


def stops(lst):
    return "".join(f'<stop offset="{o}" stop-color="{c}"/>' for o, c in lst)


def mix(a, b, t):
    a = [int(a[i : i + 2], 16) for i in (1, 3, 5)]
    b = [int(b[i : i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02X}" for x, y in zip(a, b))


def ramp(t, r):
    t = max(0.0, min(1.0, t))
    return mix(r[0], r[1], t / 0.55) if t < 0.55 else mix(r[1], r[2], (t - 0.55) / 0.45)


def facets(tema):
    """Il cubo visto dall'alto: tre facce, ognuna con pochi tagli netti da cristallo.

    Pochi tagli grandi reggono alle misure piccole; tanti tagli piccoli diventano
    una ragnatela. Sopra la faccia chiara, a sinistra la media, a destra la scura:
    la luce viene dall'alto a sinistra come nel logo di Ryzhuk AI.
    """

    def lerp(a, b, t):
        return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)

    # ogni faccia: i 4 angoli in ordine, poi i tagli come terne di punti
    facce = [
        ((C, V[5], V[0], V[1]), (0.95, 0.84, 0.74, 0.88)),
        ((C, V[3], V[4], V[5]), (0.60, 0.50, 0.40, 0.54)),
        ((C, V[1], V[2], V[3]), (0.32, 0.22, 0.12, 0.26)),
    ]
    out = []
    for (a, b, c, d), tons in facce:
        # la diagonale corta divide la faccia; un taglio parte dall'angolo esterno,
        # uno dal lato: nessun ventaglio che si apre dal centro
        q = lerp(b, d, 0.45)
        r = lerp(a, d, 0.5)
        tris = [(b, c, q), (q, c, d), (a, b, r), (b, d, r)]
        for tri, t in zip(tris, tons):
            out.append(
                f'<polygon points="{P(tri)}" fill="{ramp(t, tema["ramp"])}" '
                f'stroke="{tema["facet_stroke"]}" stroke-width="1.4" stroke-linejoin="round"/>'
            )
    return "\n    ".join(out)


def icona_cristallo(tema_nome, sfondo=False, pid="i"):
    t = TEMI[tema_nome]
    bg = ""
    if sfondo:
        bg = (
            f'<radialGradient id="{pid}bg" cx="50%" cy="34%" r="80%"><stop offset="0%" stop-color="#17293F"/>'
            f'<stop offset="55%" stop-color="#0A1220"/><stop offset="100%" stop-color="#03060B"/></radialGradient>'
        )
    defs = f"""<defs>
    <linearGradient id="{pid}neon" gradientUnits="userSpaceOnUse" x1="60" y1="60" x2="540" y2="540">{stops(t["neon"])}</linearGradient>
    <filter id="{pid}glow" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="9"/></filter>
    <filter id="{pid}ombra" x="-30%" y="-30%" width="160%" height="160%"><feDropShadow dx="0" dy="12" stdDeviation="16" flood-color="#000000" flood-opacity="{t["shadow"]}"/></filter>
    <clipPath id="{pid}hex"><path d="{HEX}"/></clipPath>{bg}
  </defs>"""
    tile = f'<rect width="600" height="600" rx="132" fill="url(#{pid}bg)"/>' if sfondo else ""
    nodi = "".join(
        f'<circle cx="{x:.2f}" cy="{y:.2f}" r="11" fill="{t["node"]}"/>'
        for x, y in (V[5], V[1], V[3])
    )
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 600" width="600" height="600">
  {defs}
  {tile}
  <g {'transform="translate(57 57) scale(0.81)"' if sfondo else ""}>
  <g filter="url(#{pid}ombra)">
    <g clip-path="url(#{pid}hex)">
    {facets(t)}
    </g>
    <path d="{HEX}" fill="none" stroke="url(#{pid}neon)" stroke-width="16" stroke-linejoin="round" opacity="{t["glow"]}" filter="url(#{pid}glow)"/>
    <path d="{YY}" fill="none" stroke="url(#{pid}neon)" stroke-width="14" stroke-linecap="round" stroke-linejoin="round" opacity="{t["glow"]}" filter="url(#{pid}glow)"/>
    <path d="{HEX}" fill="none" stroke="url(#{pid}neon)" stroke-width="7" stroke-linejoin="round"/>
    <path d="{YY}" fill="none" stroke="#03060B" stroke-width="13" stroke-linecap="round" stroke-linejoin="round" opacity="0.45"/>
    <path d="{YY}" fill="none" stroke="url(#{pid}neon)" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/>
  </g>
  {nodi}
  <circle cx="300" cy="300" r="14" fill="{t["node"]}"/>
  <circle cx="300" cy="300" r="30" fill="none" stroke="url(#{pid}neon)" stroke-width="4"/>
  </g>
</svg>"""


def icona_linea(colore=None, tema_nome="scuro", spessore=34, sfondo=False, pid="l"):
    """La versione per le misure piccole e per il monocromo: solo linee, niente facce."""
    t = TEMI[tema_nome]
    paint = colore or f"url(#{pid}neon)"
    grad = (
        ""
        if colore
        else f'<linearGradient id="{pid}neon" gradientUnits="userSpaceOnUse" x1="60" y1="60" x2="540" y2="540">{stops(t["neon"])}</linearGradient>'
    )
    bg = ""
    tile = ""
    if sfondo:
        bg = (
            f'<radialGradient id="{pid}bg" cx="50%" cy="34%" r="80%"><stop offset="0%" stop-color="#17293F"/>'
            f'<stop offset="55%" stop-color="#0A1220"/><stop offset="100%" stop-color="#03060B"/></radialGradient>'
        )
        tile = f'<rect width="600" height="600" rx="132" fill="url(#{pid}bg)"/>'
    # alle misure piccole l'esagono si stringe un poco per lasciare respiro al bordo del riquadro
    k = 0.80 if sfondo else 1.0
    tr = f'transform="translate({300 - 300 * k} {300 - 300 * k}) scale({k})"'
    dot = "#FDFEFF" if (sfondo or not colore) and tema_nome == "scuro" else (colore or t["node"])
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 600" width="600" height="600">
  <defs>{grad}{bg}</defs>
  {tile}
  <g {tr}>
    <path d="{HEX}" fill="none" stroke="{paint}" stroke-width="{spessore}" stroke-linejoin="round"/>
    <path d="{YY}" fill="none" stroke="{paint}" stroke-width="{spessore * 0.9:.1f}" stroke-linecap="round" stroke-linejoin="round"/>
    <circle cx="300" cy="300" r="{spessore * 1.25:.1f}" fill="{dot}"/>
  </g>
</svg>"""


def logotipo(tema_nome, tagline="SISTEMA OPERATIVO PER AGENTI", pid="w", mono=None):
    """Icona + RYZHUK | OS + riga di presentazione, come il logo di Ryzhuk AI."""
    t = TEMI[tema_nome]
    icon_size = 300
    gap = 56
    ch = cap_height(700, 104)
    x = icon_size + gap
    base = 150 + ch / 2 - 22  # la parola sta un po' sopra il centro: sotto c'e' la riga
    d1, w1, b1 = shape("RYZHUK", 700, 104, 0.005, x - 6.9, base)
    xdiv = x - 6.9 + w1 + 26
    ch2 = cap_height(700, 58)
    d2, w2, b2 = shape("OS", 700, 58, 0.10, xdiv + 2 + 26, base - (ch - ch2) / 2)
    tag_base = base + 44
    xt = x + 36 + 14
    d3, w3, b3 = shape(tagline, 500, 16, 0.5, xt, tag_base)
    right = max(b2[2], b3[2]) + 8
    W = math.ceil(right)
    H = 300
    if mono:
        f1 = f2 = f3 = mono
        div = mono
        line = mono
        icon = icona_linea(mono, tema_nome, 30, pid=pid + "i")
        grads = ""
    else:
        f1, f2, f3 = f"url(#{pid}w)", f"url(#{pid}o)", t["tag"]
        div, line = f"url(#{pid}d)", t["tagline"]
        icon = icona_cristallo(tema_nome, pid=pid + "i")
        grads = (
            f'<linearGradient id="{pid}w" gradientUnits="userSpaceOnUse" x1="{x}" y1="{base - ch}" x2="{x + w1}" y2="{base}">{stops(t["word"])}</linearGradient>'
            f'<linearGradient id="{pid}o" gradientUnits="userSpaceOnUse" x1="{b2[0]}" y1="{b2[1]}" x2="{b2[2]}" y2="{b2[3]}">{stops(t["os"])}</linearGradient>'
            f'<linearGradient id="{pid}d" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{t["divider"]}" stop-opacity="0"/>'
            f'<stop offset=".5" stop-color="{t["divider"]}"/><stop offset="1" stop-color="{t["divider"]}" stop-opacity="0"/></linearGradient>'
        )
    inner = icon.split(">", 1)[1].rsplit("</svg>", 1)[0]  # l'icona dentro il logotipo
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">
  <defs>{grads}</defs>
  <svg x="0" y="0" width="{icon_size}" height="{icon_size}" viewBox="0 0 600 600">{inner}</svg>
  <path d="{d1}" fill="{f1}"/>
  <rect x="{xdiv:.2f}" y="{base - ch - 4:.2f}" width="2" height="{ch + 8:.2f}" fill="{div}"/>
  <path d="{d2}" fill="{f2}"/>
  <rect x="{x:.2f}" y="{tag_base - 5.5:.2f}" width="36" height="1" fill="{line}"/>
  <path d="{d3}" fill="{f3}"/>
</svg>"""


if __name__ == "__main__":
    files = {
        "ryzhukos-icona.svg": icona_cristallo("scuro"),
        "ryzhukos-icona-chiaro.svg": icona_cristallo("chiaro", pid="c"),
        "ryzhukos-icona-app.svg": icona_cristallo("scuro", sfondo=True, pid="a"),
        "ryzhukos-icona-linea.svg": icona_linea(None, "scuro", 30),
        "ryzhukos-favicon.svg": icona_linea(None, "scuro", 44, sfondo=True, pid="f"),
        "ryzhukos-logo-scuro.svg": logotipo("scuro"),
        "ryzhukos-logo-chiaro.svg": logotipo("chiaro", pid="k"),
        "ryzhukos-logo-scuro-en.svg": logotipo("scuro", "AGENT OPERATING SYSTEM", pid="e"),
        "ryzhukos-logo-mono-bianco.svg": logotipo("scuro", pid="mb", mono="#FFFFFF"),
        "ryzhukos-logo-mono-nero.svg": logotipo("chiaro", pid="mn", mono="#0A1220"),
    }
    for name, svg in files.items():
        open(os.path.join(OUT, name), "w", encoding="utf-8").write(svg)
    print("scritti:", len(files))
