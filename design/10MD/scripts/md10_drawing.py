"""Shared drawing toolkit for the 10MD manufacturer documents (SVG/PDF pages + DXF R12 for CADian/AutoCAD).
Extracted from make_10md_maker_package.py; used by make_10md_maker_minimal.py."""
import math, os, subprocess

FONT = 'NanumGothic'
# ------------------------------------------------------------------ layers: (DXF colour, DXF linetype, SVG stroke, SVG fill)
LAYERS = {
    'SUS':     (8,   'CONTINUOUS', '#333333', '#c9ced6'),
    'PTFE':    (4,   'CONTINUOUS', '#7a8a99', '#ffffff'),
    'ACRYLIC': (5,   'CONTINUOUS', '#2b6cb0', '#bfe6f6'),
    'PMT':     (251, 'CONTINUOUS', '#222222', '#555a61'),
    'FRAME':   (30,  'CONTINUOUS', '#a8661a', '#d9a35a'),
    'BELLOWS': (6,   'DASHED',     '#7d4fb3', None),
    'PORT':    (3,   'CONTINUOUS', '#1f6fd1', '#9cc3f2'),
    'SEAL':    (1,   'CONTINUOUS', '#000000', '#000000'),
    'HIDDEN':  (8,   'DASHED',     '#777777', None),
    'CENTER':  (1,   'CENTER',     '#c0392b', None),
    'DIM':     (2,   'CONTINUOUS', '#111111', None),
    'TEXT':    (7,   'CONTINUOUS', '#111111', None),
    'BALLOON': (1,   'CONTINUOUS', '#c0392b', None),
    'FLUID':   (7,   'CONTINUOUS', '#1f4e8c', None),
    'BORDER':  (7,   'CONTINUOUS', '#111111', None),
}
REGION = {'LS': '#d3e5f8', 'OIL': '#fbf0c9', 'N2': '#ffffff'}

class View:
    """Primitives in model mm: u to the right, v up."""
    def __init__(s, name): s.name = name; s.items = []
    def rect(s, u0, u1, v0, v1, layer, fill=True):
        s.items.append(('poly', [(u0, v0), (u1, v0), (u1, v1), (u0, v1)], layer, True, fill))
    def poly(s, pts, layer, closed=True, fill=True): s.items.append(('poly', pts, layer, closed, fill))
    def line(s, p, q, layer): s.items.append(('line', p, q, layer))
    def circle(s, c, r, layer, fill=False): s.items.append(('circle', c, r, layer, fill))
    def region(s, pts, kind): s.items.append(('region', pts, kind))
    def text(s, p, t, size, layer='TEXT', align='L'): s.items.append(('text', p, t, size, layer, align))
    def dimh(s, u0, u1, v, t, ref=None): s.items.append(('dimh', u0, u1, v, t, ref))
    def dimv(s, v0, v1, u, t, ref=None): s.items.append(('dimv', v0, v1, u, t, ref))
    def balloon(s, n, target, pos): s.items.append(('balloon', n, target, pos))
    def note(s, target, pos, t, size=2.4, align='L'): s.items.append(('note', target, pos, t, size, align))

# ------------------------------------------------------------------ R7081 silhouette
ZE = [96.7, 40.0, 0.0, -40.0, -90.0, -142.0]; RE = [0.0, 111.0, 130.0, 111.0, 42.25, 42.25]; ZO = [-40.0, 0.0, 0.0, 40.0, -142.0]
def rho(z):
    for i in range(5):
        if z > ZE[i] or z < ZE[i + 1]: continue
        if RE[i] == RE[i + 1]: return RE[i]
        a = ((ZE[i + 1] - ZE[i]) * (ZE[i + 1] + ZE[i] - 2 * ZO[i]) / (RE[i + 1] - RE[i]) + RE[i + 1] + RE[i]) / 2
        return a + math.sqrt(max((ZE[i] - ZO[i]) ** 2 + (RE[i] - a) ** 2 - (z - ZO[i]) ** 2, 0.0))
    return 0.0

# ================================================================== SVG / PDF
def esc(t): return t.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
def tw(t, size): return max(sum(0.95 if ord(c) > 0x1100 else 0.55 for c in line) for line in t.split('\n')) * size

class Page:
    def __init__(s, title, no, total=1, doc='', rev='', date='', cad=''):
        s.e = []; s.no = no
        s.rect(8, 8, 404, 281, 'none', '#111', 0.5)
        s.text(14, 19, title, 6.0, weight='bold')
        s.rect(306, 10, 102, 19, 'none', '#111', 0.3)
        s.text(309, 15, f'10MD 검출기 모듈 개념도 · 도면 {doc}', 2.6)
        s.text(309, 20, f'{rev} · {date} · 단위 mm', 2.6)
        s.text(309, 25.5, f'{no}/{total} 쪽 · CAD 파일: {cad}', 2.2, color='#555')
    def add(s, x): s.e.append(x)
    def text(s, x, y, t, size=3.0, anchor='start', weight='normal', color='#111'):
        sp = ''.join(f'<tspan x="{x:.2f}" dy="{0 if i == 0 else size * 1.3:.2f}">{esc(l)}</tspan>' for i, l in enumerate(t.split('\n')))
        s.add(f'<text x="{x:.2f}" y="{y:.2f}" font-family="{FONT}" font-size="{size}" text-anchor="{anchor}" font-weight="{weight}" fill="{color}">{sp}</text>')
    def rect(s, x, y, w, h, fill='none', stroke='#111', sw=0.25, dash=None, rx=0):
        d = f' stroke-dasharray="{dash}"' if dash else ''
        s.add(f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}/>')
    def line(s, x1, y1, x2, y2, sw=0.25, color='#111', dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ''
        s.add(f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" stroke="{color}" stroke-width="{sw}"{d}/>')
    def circle(s, cx, cy, r, fill='none', stroke='#111', sw=0.25, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ''
        s.add(f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r:.2f}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}/>')
    def poly(s, pts, fill='none', stroke='#111', sw=0.25, closed=True, dash=None):
        p = ' '.join(f'{x:.2f},{y:.2f}' for x, y in pts); tag = 'polygon' if closed else 'polyline'
        d = f' stroke-dasharray="{dash}"' if dash else ''
        s.add(f'<{tag} points="{p}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}/>')
    def image(s, href, x, y, w, h): s.add(f'<image href="{href}" x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}"/>')
    def balloon(s, n, tx, ty, bx, by, r=2.6):
        dx, dy = tx - bx, ty - by; L = math.hypot(dx, dy) or 1
        s.line(bx + dx / L * r, by + dy / L * r, tx, ty, 0.2, '#c0392b'); s.circle(tx, ty, 0.5, '#c0392b', 'none', 0)
        s.circle(bx, by, r, 'white', '#c0392b', 0.35); s.text(bx, by + 1.05, str(n), 2.9, 'middle', 'bold', '#c0392b')
    def svg(s): return ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="420mm" height="297mm" '
                        'viewBox="0 0 420 297"><rect width="420" height="297" fill="white"/>' + '\n'.join(s.e) + '</svg>')

def draw_view(P, V, x0, y0, sc):
    """Model (u, v) -> page (x0 + u*sc, y0 - v*sc). sc = page mm per model mm."""
    X = lambda u: x0 + u * sc; Y = lambda v: y0 - v * sc
    for it in V.items:
        if it[0] == 'region': P.poly([(X(u), Y(v)) for u, v in it[1]], REGION[it[2]], 'none', 0)
    for it in V.items:
        k = it[0]
        if k == 'poly':
            _, pts, lay, closed, fill = it; c, lt, st, fl = LAYERS[lay]
            P.poly([(X(u), Y(v)) for u, v in pts], fl if (fill and fl) else 'none', st, 0.18 if lay != 'BELLOWS' else 0.25,
                   closed, '1.0,0.6' if lt == 'DASHED' else None)
        elif k == 'line':
            _, p, q, lay = it; c, lt, st, fl = LAYERS[lay]
            dash = '1.0,0.6' if lt == 'DASHED' else ('3,0.8,0.6,0.8' if lt == 'CENTER' else None)
            P.line(X(p[0]), Y(p[1]), X(q[0]), Y(q[1]), 0.35 if lay == 'FRAME' else 0.15, st, dash)
        elif k == 'circle':
            _, cc, r, lay, fill = it; c, lt, st, fl = LAYERS[lay]
            P.circle(X(cc[0]), Y(cc[1]), r * sc, fl if (fill and fl) else 'none', st, 0.2, '1.0,0.6' if lt == 'DASHED' else None)
        elif k == 'text':
            _, p, t, size, lay, al = it
            P.text(X(p[0]), Y(p[1]), t, size, {'L': 'start', 'C': 'middle', 'R': 'end'}[al], color=LAYERS[lay][2])
        elif k in ('dimh', 'dimv'):
            if k == 'dimh':
                _, u0, u1, v, t, ref = it; xa, xb, yy = X(u0), X(u1), Y(v)
                if ref is not None:
                    P.line(xa, Y(ref), xa, yy + 1, 0.12, '#555'); P.line(xb, Y(ref), xb, yy + 1, 0.12, '#555')
                P.line(xa, yy, xb, yy, 0.18)
                for xx, d in ((xa, 1), (xb, -1)): P.poly([(xx, yy), (xx + d * 1.6, yy - 0.55), (xx + d * 1.6, yy + 0.55)], '#111', '#111', 0.1)
                P.text((xa + xb) / 2, yy - 1.0, t, 2.5, 'middle')
            else:
                _, v0, v1, u, t, ref = it; ya, yb, xx = Y(v0), Y(v1), X(u)
                if ref is not None:
                    P.line(X(ref), ya, xx - 1, ya, 0.12, '#555'); P.line(X(ref), yb, xx - 1, yb, 0.12, '#555')
                P.line(xx, ya, xx, yb, 0.18)
                for yv, d in ((ya, -1), (yb, 1)): P.poly([(xx, yv), (xx - 0.55, yv + d * 1.6), (xx + 0.55, yv + d * 1.6)], '#111', '#111', 0.1)
                P.add(f'<text x="{xx - 1.2:.2f}" y="{(ya + yb) / 2:.2f}" font-family="{FONT}" font-size="2.5" text-anchor="middle" '
                      f'transform="rotate(-90 {xx - 1.2:.2f} {(ya + yb) / 2:.2f})">{esc(t)}</text>')
        elif k == 'balloon':
            _, n, t, p = it; P.balloon(n, X(t[0]), Y(t[1]), X(p[0]), Y(p[1]))
        elif k == 'note':
            _, t, p, txt, size, al = it
            P.text(X(p[0]), Y(p[1]), txt, size, 'start' if al == 'L' else 'end', color='#222')
            w = tw(txt, size); xs = X(p[0]) - 0.8 if al == 'L' else X(p[0]) + 0.8
            if al == 'L' and X(t[0]) > X(p[0]) + w: xs = X(p[0]) + w + 0.8
            P.line(xs, Y(p[1]) - size * 0.35, X(t[0]), Y(t[1]), 0.15, '#666'); P.circle(X(t[0]), Y(t[1]), 0.4, '#666', 'none', 0)

# ================================================================== DXF (R12, ANSI_949, mm 1:1)
PLOT = 0.1   # DXF annotations sized for a 1:10 plot (paper mm / PLOT = model mm)
SUBST = {'₂': '2', '–': '-', '—': '-', '≈': '약', '“': '"', '”': '"', '’': "'", '‘': "'"}
def dxf_str(t):
    out = []
    for ch in t:
        if ch == '±': out.append('%%p'); continue
        if ch == '°': out.append('%%d'); continue
        if ch == 'Ø': out.append('%%c'); continue
        ch = SUBST.get(ch, ch)
        try: ch.encode('cp949'); out.append(ch)
        except UnicodeEncodeError: out.append('?')
    return ''.join(out)

class DXF:
    def __init__(s): s.ents = []; s.ext = [1e9, 1e9, -1e9, -1e9]
    def _x(s, x, y):
        s.ext[0] = min(s.ext[0], x); s.ext[1] = min(s.ext[1], y); s.ext[2] = max(s.ext[2], x); s.ext[3] = max(s.ext[3], y)
    def g(s, *pairs):
        for c, v in pairs: s.ents.append(f'{c}\n{v}')
    def line(s, p, q, lay):
        s._x(*p); s._x(*q); s.g((0, 'LINE'), (8, lay), (10, f'{p[0]:.3f}'), (20, f'{p[1]:.3f}'), (30, '0.0'), (11, f'{q[0]:.3f}'), (21, f'{q[1]:.3f}'), (31, '0.0'))
    def circle(s, c, r, lay):
        s._x(c[0] - r, c[1] - r); s._x(c[0] + r, c[1] + r)
        s.g((0, 'CIRCLE'), (8, lay), (10, f'{c[0]:.3f}'), (20, f'{c[1]:.3f}'), (30, '0.0'), (40, f'{r:.3f}'))
    def solid(s, a, b, c, lay):
        s.g((0, 'SOLID'), (8, lay), (10, f'{a[0]:.3f}'), (20, f'{a[1]:.3f}'), (30, '0.0'), (11, f'{b[0]:.3f}'), (21, f'{b[1]:.3f}'), (31, '0.0'),
            (12, f'{c[0]:.3f}'), (22, f'{c[1]:.3f}'), (32, '0.0'), (13, f'{c[0]:.3f}'), (23, f'{c[1]:.3f}'), (33, '0.0'))
    def text(s, p, t, h, lay='TEXT', al='L', rot=0.0):
        for i, line in enumerate(t.split('\n')):
            q = (p[0], p[1] - i * h * 1.5); s._x(*q)
            hal = {'L': 0, 'C': 1, 'R': 2}[al]
            s.g((0, 'TEXT'), (8, lay), (10, f'{q[0]:.3f}'), (20, f'{q[1]:.3f}'), (30, '0.0'), (40, f'{h:.3f}'), (1, dxf_str(line)), (50, f'{rot:.1f}'), (7, 'KOR'))
            if hal: s.g((72, hal), (11, f'{q[0]:.3f}'), (21, f'{q[1]:.3f}'), (31, '0.0'))
    def write(s, fn):
        L = []
        def g(c, v): L.append(f'{c}\n{v}')
        g(0, 'SECTION'); g(2, 'HEADER')
        g(9, '$ACADVER'); g(1, 'AC1009'); g(9, '$DWGCODEPAGE'); g(3, 'ANSI_949')
        g(9, '$INSBASE'); g(10, '0.0'); g(20, '0.0'); g(30, '0.0')
        g(9, '$EXTMIN'); g(10, f'{s.ext[0]:.3f}'); g(20, f'{s.ext[1]:.3f}'); g(30, '0.0')
        g(9, '$EXTMAX'); g(10, f'{s.ext[2]:.3f}'); g(20, f'{s.ext[3]:.3f}'); g(30, '0.0')
        g(9, '$LTSCALE'); g(40, '10.0'); g(9, '$MEASUREMENT'); g(70, 1)
        g(0, 'ENDSEC')
        g(0, 'SECTION'); g(2, 'TABLES')
        g(0, 'TABLE'); g(2, 'LTYPE'); g(70, 3)
        for name, desc, pat in (('CONTINUOUS', 'Solid line', []), ('DASHED', '__ __ __', [6.0, -3.0]), ('CENTER', '____ _ ____', [12.0, -3.0, 3.0, -3.0])):
            g(0, 'LTYPE'); g(2, name); g(70, 0); g(3, desc); g(72, 65); g(73, len(pat)); g(40, f'{sum(abs(x) for x in pat):.1f}')
            for x in pat: g(49, f'{x:.1f}')
        g(0, 'ENDTAB')
        g(0, 'TABLE'); g(2, 'LAYER'); g(70, len(LAYERS) + 1)
        g(0, 'LAYER'); g(2, '0'); g(70, 0); g(62, 7); g(6, 'CONTINUOUS')
        for name, (col, lt, _, _) in LAYERS.items():
            g(0, 'LAYER'); g(2, name); g(70, 0); g(62, col); g(6, lt)
        g(0, 'ENDTAB')
        g(0, 'TABLE'); g(2, 'STYLE'); g(70, 1)
        g(0, 'STYLE'); g(2, 'KOR'); g(70, 0); g(40, '0.0'); g(41, '1.0'); g(50, '0.0'); g(71, 0); g(42, '2.5'); g(3, 'malgun.ttf'); g(4, '')
        g(0, 'ENDTAB')
        g(0, 'ENDSEC')
        g(0, 'SECTION'); g(2, 'ENTITIES'); L.extend(s.ents); g(0, 'ENDSEC'); g(0, 'EOF')
        with open(fn, 'w', encoding='cp949', newline='\r\n') as fh: fh.write('\n'.join(L) + '\n')

def dxf_view(D, V, ox, oy):
    P = lambda p: (p[0] + ox, p[1] + oy); h = lambda paper: paper / PLOT
    for it in V.items:
        k = it[0]
        if k == 'poly':
            _, pts, lay, closed, fill = it; n = len(pts)
            for i in range(n if closed else n - 1): D.line(P(pts[i]), P(pts[(i + 1) % n]), lay)
        elif k == 'line': D.line(P(it[1]), P(it[2]), it[3])
        elif k == 'circle': D.circle(P(it[1]), it[2], it[3])
        elif k == 'text': D.text(P(it[1]), it[2], h(it[3]) * 0.8, it[4], it[5])
        elif k in ('dimh', 'dimv'):
            a = h(1.6); w = h(0.55)
            if k == 'dimh':
                _, u0, u1, v, t, ref = it
                if ref is not None: D.line(P((u0, ref)), P((u0, v - h(1))), 'DIM'); D.line(P((u1, ref)), P((u1, v - h(1))), 'DIM')
                D.line(P((u0, v)), P((u1, v)), 'DIM')
                D.solid(P((u0, v)), P((u0 + a, v + w)), P((u0 + a, v - w)), 'DIM'); D.solid(P((u1, v)), P((u1 - a, v + w)), P((u1 - a, v - w)), 'DIM')
                D.text(P(((u0 + u1) / 2, v + h(1.0))), t, h(2.2), 'DIM', 'C')
            else:
                _, v0, v1, u, t, ref = it
                if ref is not None: D.line(P((ref, v0)), P((u + h(1), v0)), 'DIM'); D.line(P((ref, v1)), P((u + h(1), v1)), 'DIM')
                D.line(P((u, v0)), P((u, v1)), 'DIM')
                D.solid(P((u, v0)), P((u - w, v0 + a)), P((u + w, v0 + a)), 'DIM'); D.solid(P((u, v1)), P((u - w, v1 - a)), P((u + w, v1 - a)), 'DIM')
                D.text(P((u - h(1.2), (v0 + v1) / 2)), t, h(2.2), 'DIM', 'C', 90.0)
        elif k == 'balloon':
            _, n, t, p = it; r = h(2.6)
            dx, dy = t[0] - p[0], t[1] - p[1]; Ln = math.hypot(dx, dy) or 1
            D.line(P((p[0] + dx / Ln * r, p[1] + dy / Ln * r)), P(t), 'BALLOON'); D.circle(P(p), r, 'BALLOON')
            D.text(P((p[0], p[1] - h(1.1))), str(n), h(2.6), 'BALLOON', 'C')
        elif k == 'note':
            _, t, p, txt, size, al = it
            D.text(P(p), txt, h(size) * 0.9, 'TEXT', al); D.line(P(p), P(t), 'TEXT')

