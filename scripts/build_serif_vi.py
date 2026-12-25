import sys, unicodedata as U
from fontTools.ttLib import TTFont
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.boundsPen import BoundsPen

A, B, OUT = TTFont(sys.argv[1]), TTFont(sys.argv[2]), sys.argv[3]
SRC = [(f, f.getGlyphSet(), f.getBestCmap()) for f in (A, B)]
VI = "ăâđêôơưàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ"
VI += VI.upper()

def rec(ch):
    for f, gs, cm in SRC:
        if ord(ch) in cm:
            p = DecomposingRecordingPen(gs); gs[cm[ord(ch)]].draw(p)
            return p, f["hmtx"][cm[ord(ch)]][0]
def box(p):
    b = BoundsPen(None); p.replay(b); return b.bounds
def place(pen, p, sx=1, sy=1, dx=0, dy=0): p.replay(TransformPen(pen, (sx, 0, 0, sy, dx, dy)))

UPM = A["head"].unitsPerEm; XH = box(rec("x")[0])[3]; CAP = box(rec("H")[0])[3]
def hook():
    from fontTools.pens.recordingPen import RecordingPen
    p = RecordingPen(); k = UPM / 1000; P = lambda *a: tuple((x * k, y * k) for x, y in a)
    p.moveTo(*P((0, 128))); p.qCurveTo(*P((22, 172), (84, 172))); p.qCurveTo(*P((156, 172), (156, 112))); p.qCurveTo(*P((156, 74), (116, 52)))
    p.qCurveTo(*P((92, 38), (92, 0))); p.lineTo(*P((64, 0))[0]) if False else p.lineTo(P((66, 0))[0]); p.qCurveTo(*P((66, 42), (88, 66))); p.qCurveTo(*P((106, 86), (106, 110)))
    p.qCurveTo(*P((106, 146), (70, 146))); p.qCurveTo(*P((40, 146), (22, 116))); p.closePath(); return p
MARK = {"\u0300": "à", "\u0301": "á", "\u0303": "ã"}
def mark(m, upper):
    if m == "\u0309": return hook()
    src = MARK[m]; f, gs, cm = SRC[0]
    code = ord(m)
    for f, gs, cm in SRC:
        if code in cm:
            p = DecomposingRecordingPen(gs); gs[cm[code]].draw(p)
            if p.value: return p
    raise SystemExit(f"thiếu dấu {src}")

glyf, hmtx, order = A["glyf"], A["hmtx"], A.getGlyphOrder()[:]
new = {}
for ch in VI:
    if ord(ch) in SRC[0][2]: continue
    d = U.normalize("NFD", ch); base, marks = d[0], list(d[1:]); up = ch.isupper(); pen = TTGlyphPen(None)
    horn = "\u031b" in marks; tone = next((m for m in marks if m in "\u0300\u0301\u0303\u0309"), None); dot = "\u0323" in marks
    shape = next((m for m in marks if m in "\u0302\u0306"), None)
    core = U.normalize("NFC", base + shape) if shape else base
    if tone and base == "i": core = "ı"
    got = rec(core)
    if got is None: raise SystemExit(f"thiếu {core!r}")
    p, w = got; place(pen, p); bp = box(rec("ı" if base == "i" and not dot else base)[0]); cx = (bp[0] + bp[2]) / 2
    if base == "i" and dot: cx = (box(rec("ı")[0])[0] + box(rec("ı")[0])[2]) / 2
    top = box(p)[3]
    if horn:
        q = rec("\u2019")[0]; b = box(q); s = .74; h = CAP if up else XH; inset = .055 * UPM if base in "oO" else .03 * UPM
        dx = bp[2] - inset - b[0] * s; dy = h + .055 * UPM - b[3] * s
        place(pen, q, s, s, dx, dy); w += int(.06 * UPM)
    if tone:
        q = mark(tone, up); b = box(q); s = .78 if shape else 1; mw = (b[2] - b[0]) * s; gap = .05 * UPM
        if shape == "\u0302" and tone != "\u0303":
            sb = top; x = cx + .1 * UPM; y = sb - .095 * UPM
            if up: y = sb - .1 * UPM
        elif shape: x = cx - mw / 2; y = top + .028 * UPM
        else: x = cx - mw / 2; y = max(top if base != "i" else XH, CAP if up else XH) + gap
        place(pen, q, s, s, x - b[0] * s, y - b[1] * s)
    if dot:
        q = rec(".")[0]; b = box(q); s = .92
        place(pen, q, s, s, cx - (b[0] + b[2]) / 2 * s, -.085 * UPM - b[3] * s)
    new[ch] = (pen.glyph(), w)
for i, (ch, (g, w)) in enumerate(new.items()):
    n = f"uni{ord(ch):04X}"
    g.recalcBounds(glyf); glyf.glyphs[n] = g; order.append(n); hmtx.metrics[n] = (int(w), g.xMin)
    for t in A["cmap"].tables:
        if t.isUnicode(): t.cmap[ord(ch)] = n
A.setGlyphOrder(order); glyf.glyphOrder = order; A["maxp"].numGlyphs = len(order)
top = max(glyf[f"uni{ord(c):04X}"].yMax for c in new); A["OS/2"].usWinAscent = max(A["OS/2"].usWinAscent, top)
for r in A["name"].names:
    if r.nameID in (1, 4, 16): r.string = "Instrument Serif Viet"
    if r.nameID == 6: r.string = "InstrumentSerifViet-Regular"
for t in ("GDEF",):
    if t in A: del A[t]
A.flavor = "woff2"; A.save(OUT); print(len(new), "chữ thêm")
