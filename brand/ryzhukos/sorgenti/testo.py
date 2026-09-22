"""Testo trasformato in tracciati: il logo non deve dipendere dal font installato."""

import uharfbuzz as hb
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

FONTS = {700: "/tmp/font/SG700.ttf", 500: "/tmp/font/SG500.ttf"}
_cache = {}


def _load(weight):
    if weight not in _cache:
        path = FONTS[weight]
        face = hb.Face(hb.Blob.from_file_path(path))
        tt = TTFont(path)
        _cache[weight] = (face, hb.Font(face), tt, tt.getGlyphSet(), tt.getGlyphOrder())
    return _cache[weight]


def cap_height(weight, size):
    face, font, tt, gs, order = _load(weight)
    return tt["OS/2"].sCapHeight * size / face.upem


def shape(text, weight, size, tracking_em=0.0, x0=0.0, y0=0.0):
    """Ritorna (d, larghezza_avanzamento, bbox) con la linea di base a y0."""
    face, font, tt, gs, order = _load(weight)
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(font, buf, {"kern": True, "liga": True})
    s = size / face.upem
    x = x0
    parts = []
    bounds = BoundsPen(gs)
    infos, poss = buf.glyph_infos, buf.glyph_positions
    for i, (inf, pos) in enumerate(zip(infos, poss)):
        g = order[inf.codepoint]
        t = (s, 0, 0, -s, x + pos.x_offset * s, y0 - pos.y_offset * s)
        pen = SVGPathPen(gs)
        gs[g].draw(TransformPen(pen, t))
        parts.append(pen.getCommands())
        gs[g].draw(TransformPen(bounds, t))
        x += pos.x_advance * s + (tracking_em * size if i < len(infos) - 1 else 0)
    return " ".join(parts), x - x0, bounds.bounds


def shape_glyphs(text, weight, size, tracking_em=0.0, x0=0.0, y0=0.0):
    """Come shape(), ma un tracciato per lettera: serve per farle entrare una alla volta."""
    face, font, tt, gs, order = _load(weight)
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(font, buf, {"kern": True, "liga": True})
    s = size / face.upem
    x = x0
    out = []
    infos, poss = buf.glyph_infos, buf.glyph_positions
    for i, (inf, pos) in enumerate(zip(infos, poss)):
        gname = order[inf.codepoint]
        t = (s, 0, 0, -s, x + pos.x_offset * s, y0 - pos.y_offset * s)
        pen = SVGPathPen(gs)
        gs[gname].draw(TransformPen(pen, t))
        b = BoundsPen(gs)
        gs[gname].draw(TransformPen(b, t))
        d = pen.getCommands()
        if d:
            out.append((d, b.bounds))
        x += pos.x_advance * s + (tracking_em * size if i < len(infos) - 1 else 0)
    return out
