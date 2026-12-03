#!/usr/bin/env python3
"""10MD module: RFQ package in industry format (Korean).
   python3 make_10md_rfq.py OUT_DIR
Writes
  10MD-C-003_concept_drawing.pdf  A3 landscape, 2 sheets, monochrome drafting conventions (KS/ISO: 3rd-angle,
                                  title block, revision block, parts list, zone border, section views with hatching,
                                  line types, reference dimensions in brackets, numbered general notes)
  10MD-C-003_concept_drawing.dxf  the same 2 sheets (R12, ANSI_949, 1 DXF unit = 0.1 mm of paper, i.e. the
                                  1:10 main view is true size in mm)
  10MD-S-001_technical_spec.pdf   A4 technical requirement specification (numbered clauses and tables)
Only the essential concept is fixed (user principle). Thicknesses, bolt positions, joining, seals, compensator
size/count are the manufacturer's design. Content: /home/sgwon/MD/design/10MD/10MD_SPEC.md (Rev.6) reduced.
"""
import math, os, subprocess, sys

OUT = sys.argv[1]; BUILD = os.path.join(OUT, '_build'); os.makedirs(BUILD, exist_ok=True)
FONT = 'NanumGothic'
DWG, SPEC, REV, DATE = '10MD-C-003', '10MD-S-001', 'A', '2026-11-23'

# ====================================================================== primitives (paper mm)
STY = {   # svg width, svg dash, dxf layer, dxf colour, dxf linetype
    'thick':   (0.50, None,                  'OUTLINE', 7, 'CONTINUOUS'),
    'thin':    (0.25, None,                  'THIN',    8, 'CONTINUOUS'),
    'hatch':   (0.13, None,                  'HATCH',   8, 'CONTINUOUS'),
    'hidden':  (0.25, '2,1',                 'HIDDEN',  2, 'DASHED'),
    'center':  (0.18, '8,1.2,1.5,1.2',       'CENTER',  1, 'CENTER'),
    'phantom': (0.25, '8,1.2,1.2,1.2,1.2,1.2', 'PHANTOM', 6, 'PHANTOM'),
    'dim':     (0.18, None,                  'DIM',     3, 'CONTINUOUS'),
    'cut':     (0.70, None,                  'CUT',     7, 'CONTINUOUS'),
    'border':  (0.70, None,                  'BORDER',  7, 'CONTINUOUS'),
    'frame':   (0.35, None,                  'TITLE',   7, 'CONTINUOUS'),
}

class Sheet:
    def __init__(s): s.p = []
    def line(s, x1, y1, x2, y2, st='thin'): s.p.append(('line', x1, y1, x2, y2, st))
    def poly(s, pts, st='thin', closed=True): s.p.append(('poly', pts, st, closed))
    def fill(s, pts): s.p.append(('fill', pts))
    def rect(s, x, y, w, h, st='thin', fill=None):
        pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
        if fill == 'black': s.fill(pts)
        s.poly(pts, st)
    def circle(s, cx, cy, r, st='thin', fill=None): s.p.append(('circle', cx, cy, r, st, fill))
    def text(s, x, y, t, h=2.5, al='L', bold=False, rot=0.0): s.p.append(('text', x, y, t, h, al, bold, rot))
    def shade(s, x, y, w, h): s.p.append(('shade', x, y, w, h))      # light grey header cell (SVG only)
    # --- drafting helpers
    def hatch_rect(s, x0, y0, x1, y1, sp=1.0):
        x0, x1 = sorted((x0, x1)); y0, y1 = sorted((y0, y1))
        k = x0 - (y1 - y0)
        while k < x1:
            pts = []
            for (xa, ya, xb, yb) in ((k, y1, k + (y1 - y0), y0),):
                # 45 deg line x = k + (y1 - y), clip to the rect
                t0 = max(0.0, (x0 - k) / (y1 - y0) if y1 > y0 else 0); t1 = min(1.0, (x1 - k) / (y1 - y0) if y1 > y0 else 1)
                if t0 < t1:
                    s.line(k + t0 * (y1 - y0), y1 - t0 * (y1 - y0), k + t1 * (y1 - y0), y1 - t1 * (y1 - y0), 'hatch')
            k += sp
    def arrow(s, x, y, dx, dy, L=2.5, W=0.85):
        n = math.hypot(dx, dy) or 1; ux, uy = dx / n, dy / n
        s.fill([(x, y), (x - ux * L - uy * W / 2, y - uy * L + ux * W / 2), (x - ux * L + uy * W / 2, y - uy * L - ux * W / 2)])
    def dim(s, x1, y1, x2, y2, off, t, ext=True, h=2.5):
        """Linear dimension between (x1,y1)-(x2,y2) (horizontal or vertical), dimension line offset 'off' (signed)."""
        if abs(y1 - y2) < 1e-6:                  # horizontal
            yd = y1 + off; sg = 1 if off > 0 else -1
            if ext:
                s.line(x1, y1 + sg * 1.0, x1, yd + sg * 1.5, 'dim'); s.line(x2, y2 + sg * 1.0, x2, yd + sg * 1.5, 'dim')
            s.line(x1, yd, x2, yd, 'dim'); s.arrow(x1, yd, -1, 0); s.arrow(x2, yd, 1, 0)
            s.text((x1 + x2) / 2, yd - 0.9, t, h, 'C')
        else:                                    # vertical
            xd = x1 + off; sg = 1 if off > 0 else -1
            if ext:
                s.line(x1 + sg * 1.0, y1, xd + sg * 1.5, y1, 'dim'); s.line(x2 + sg * 1.0, y2, xd + sg * 1.5, y2, 'dim')
            s.line(xd, y1, xd, y2, 'dim'); s.arrow(xd, y1, 0, -1 if y1 < y2 else 1); s.arrow(xd, y2, 0, 1 if y1 < y2 else -1)
            s.text(xd - 0.9, (y1 + y2) / 2, t, h, 'C', rot=90.0)
    def balloon(s, n, tx, ty, bx, by, r=3.2):
        dx, dy = tx - bx, ty - by; L = math.hypot(dx, dy) or 1
        s.line(bx + dx / L * r, by + dy / L * r, tx, ty, 'thin'); s.circle(tx, ty, 0.45, 'thin', 'black')
        s.circle(bx, by, r, 'thin', 'white'); s.text(bx, by + 1.25, str(n), 3.5, 'C')
    def leader(s, tx, ty, x, y, t, h=2.5, al='L'):
        s.line(x, y, tx, ty, 'thin'); s.arrow(tx, ty, tx - x, ty - y, 2.2, 0.75)
        w = tw(t, h); xe = x + (w + 1 if al == 'L' else -(w + 1))
        s.line(x, y, xe, y, 'thin'); s.text(x + (0.5 if al == 'L' else -0.5), y - 0.8, t, h, al)
    def cutting_plane(s, x1, y1, x2, y2, letter, adx, ady):
        """Cutting-plane line: chain line with thick ends, arrows (view direction adx, ady), letters."""
        s.line(x1, y1, x2, y2, 'center')
        for (xa, ya, xb, yb) in ((x1, y1, x1 + (x2 - x1) * 0.06, y1 + (y2 - y1) * 0.06), (x2, y2, x2 - (x2 - x1) * 0.06, y2 - (y2 - y1) * 0.06)):
            s.line(xa, ya, xb, yb, 'cut')
            s.line(xa, ya, xa + adx * 5, ya + ady * 5, 'thin'); s.arrow(xa + adx * 5, ya + ady * 5, adx, ady, 2.8, 1.0)
            s.text(xa + adx * 7.5, ya + ady * 7.5 + 1.6, letter, 4.0, 'C', bold=True)

def tw(t, h): return max(sum(0.95 if ord(c) > 0x1100 else 0.56 for c in line) for line in t.split('\n')) * h

# ====================================================================== model geometry (mm), schematic with exaggerated thin walls
ZC = 180.0
ZE = [96.7, 40.0, 0.0, -40.0, -90.0, -142.0]; RE = [0.0, 111.0, 130.0, 111.0, 42.25, 42.25]; ZO = [-40.0, 0.0, 0.0, 40.0, -142.0]
def rho(z):
    for i in range(5):
        if z > ZE[i] or z < ZE[i + 1]: continue
        if RE[i] == RE[i + 1]: return RE[i]
        a = ((ZE[i + 1] - ZE[i]) * (ZE[i + 1] + ZE[i] - 2 * ZO[i]) / (RE[i + 1] - RE[i]) + RE[i + 1] + RE[i]) / 2
        return a + math.sqrt(max((ZE[i] - ZO[i]) ** 2 + (RE[i] - a) ** 2 - (z - ZO[i]) ** 2, 0.0))
    return 0.0

def model_long():
    """Longitudinal section A-A (x = 0). u along the axis, v up. Items: (kind, ...)"""
    M = []
    R = lambda u0, u1, v0, v1, k: M.append(('rect', min(u0, u1), max(u0, u1), min(v0, v1), max(v0, v1), k))
    L = lambda p, q, st: M.append(('line', p, q, st))
    R(-1454, 1454, -10, 0, 'black')                                   # 1 body bottom (exaggerated)
    R(-997, 997, 360, 370, 'black')                                   # 2 target lid
    for s in (1, -1):
        R(s * 1003, s * 1454, 360, 370, 'black')                      # 3 chamber lids
        R(s * 1434, s * 1454, 0, 360, 'hatch')                        # 11 end plate (chamber 400 = window oil face 1034 .. 1434)
        R(s * 1000, s * 1016, 0, 55, 'hatch'); R(s * 1000, s * 1016, 305, 360, 'hatch')   # 5 bulkhead with window opening
        R(s * 1016, s * 1034, 40, 320, 'glass')                       # 6 window
        R(s * 992, s * 1000, 8, 60, 'white'); R(s * 992, s * 1000, 300, 352, 'white')     # 4 PTFE on bulkhead face
        apex = s * 1045                                               # 7 PMT (phantom) + cartridge
        pts = [(apex + s * (96.7 - z), ZC + rho(z)) for z in [96.7 - 2.0 * i for i in range(120)]]
        pts += [(apex + s * (96.7 - z), ZC - rho(z)) for z in [-142 + 2.0 * i for i in range(120)]]
        M.append(('poly', pts, 'phantom', True))
        b0 = apex + s * 238.7; R(b0, b0 + s * 50, ZC - 38, ZC + 38, 'phantomrect')
        R(s * 1454, s * 1466, 20, 340, 'hatch')                       # hatch plate of the cartridge
        for sz in (1, -1): L((s * 1040, ZC + sz * 140), (s * 1454, ZC + sz * 140), 'thin')   # cartridge frame (schematic)
        R(s * 1466, s * 1482, ZC - 8, ZC + 8, 'outline')              # cable feedthrough
        # 8 bellows (behind the section plane): hidden convolution outline, neck through the bulkhead
        for vc in (318, 42):
            u0, u1 = sorted((s * 1065, s * 1335)); n = 14
            for edge in (vc + 32, vc - 32):
                d = 6 if edge > vc else -6
                pts = []
                for k in range(n + 1):
                    uu = u0 + (u1 - u0) * k / n; pts.append((uu, edge));
                    if k < n: pts.append((uu + (u1 - u0) / n / 2, edge - d))
                M.append(('poly', pts, 'hidden', False))
            L((u0, vc - 32), (u0, vc + 32), 'hidden'); L((u1, vc - 32), (u1, vc + 32), 'hidden')
            n0, n1 = sorted((s * 1000, s * 1065)); L((n0, vc - 8), (n1, vc - 8), 'hidden'); L((n0, vc + 8), (n1, vc + 8), 'hidden')
        R(s * 1454, s * 1479, 326, 338, 'outline'); R(s * 1454, s * 1479, 22, 34, 'outline')   # 10 oil ports
        R(s * 890, s * 910, 370, 377, 'outline')                      # 9 fill/vent plug
    R(-992, 992, 0, 8, 'white'); R(-992, 992, 352, 360, 'white')       # 4 PTFE bottom / lid side
    L((-1500, ZC), (1500, ZC), 'center')
    return M

def model_bb():
    M = []
    R = lambda u0, u1, v0, v1, k: M.append(('rect', u0, u1, v0, v1, k))
    R(-188, 188, -8, 0, 'black'); R(-188, -180, 0, 360, 'black'); R(180, 188, 0, 360, 'black')   # 1
    R(-188, 188, 362, 370, 'black')                                                              # 2 (separate part)
    R(-180, 180, 0, 6, 'white'); R(-180, 180, 354, 360, 'white')
    R(-180, -174, 6, 354, 'white'); R(174, 180, 6, 354, 'white')                                 # 4
    M.append(('line', (0, -30), (0, 395), 'center')); M.append(('line', (-215, ZC), (215, ZC), 'center'))
    return M

def model_end():
    M = []
    M.append(('rect', -188, 188, -8, 370, 'outline'))
    M.append(('circle', (0, ZC), 165, 'thick')); M.append(('circle', (0, ZC), 127, 'phantom'))
    M.append(('circle', (0, ZC), 10, 'thick'))
    for su in (1, -1):
        for sv in (1, -1): M.append(('circle', (su * 138, ZC + sv * 138), 40, 'hidden'))
    M.append(('circle', (155, 332), 8, 'thick')); M.append(('circle', (-155, 28), 8, 'thick'))
    M.append(('line', (-215, ZC), (215, ZC), 'center')); M.append(('line', (0, -30), (0, 395), 'center'))
    return M

def place(S, M, ox, oy, sc, clip=None):
    """Draw model items on sheet S: x = ox + u*sc, y = oy - v*sc. clip = (x0, y0, x1, y1) in paper mm."""
    X = lambda u: ox + u * sc; Y = lambda v: oy - v * sc
    def cseg(p, q):
        if clip is None: return p, q
        (x0, y0), (x1, y1) = p, q; t0, t1 = 0.0, 1.0; dx, dy = x1 - x0, y1 - y0
        for pp, qq in ((-dx, x0 - clip[0]), (dx, clip[2] - x0), (-dy, y0 - clip[1]), (dy, clip[3] - y0)):
            if pp == 0:
                if qq < 0: return None
                continue
            r = qq / pp
            if pp < 0: t0 = max(t0, r)
            else: t1 = min(t1, r)
            if t0 > t1: return None
        return (x0 + t0 * dx, y0 + t0 * dy), (x0 + t1 * dx, y0 + t1 * dy)
    def segs(pts, st, closed):
        n = len(pts)
        for i in range(n if closed else n - 1):
            c = cseg(pts[i], pts[(i + 1) % n])
            if c: S.line(c[0][0], c[0][1], c[1][0], c[1][1], st)
    for it in M:
        k = it[0]
        if k == 'rect':
            _, u0, u1, v0, v1, kind = it
            x0, x1 = sorted((X(u0), X(u1))); y0, y1 = sorted((Y(v0), Y(v1)))
            if clip:
                if x1 < clip[0] or x0 > clip[2] or y1 < clip[1] or y0 > clip[3]: continue
                x0, x1 = max(x0, clip[0]), min(x1, clip[2]); y0, y1 = max(y0, clip[1]), min(y1, clip[3])
            pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
            if kind == 'black': S.fill(pts); S.poly(pts, 'thin')
            elif kind == 'hatch': S.hatch_rect(x0, y0, x1, y1, 0.9 if sc < 0.15 else 1.2); S.poly(pts, 'thick')
            elif kind == 'white': S.poly(pts, 'thin')
            elif kind == 'glass':
                S.poly(pts, 'thick')
                for f in (0.35, 0.45, 0.55):
                    yy = y0 + (y1 - y0) * f; S.line(x0 + (x1 - x0) * 0.2, yy, x1 - (x1 - x0) * 0.2, yy - (x1 - x0) * 0.6, 'thin')
            elif kind == 'phantomrect': segs(pts, 'phantom', True)
            else: S.poly(pts, 'thick' if kind == 'outline' else 'thin')
        elif k == 'line':
            _, p, q, st = it; segs([(X(p[0]), Y(p[1])), (X(q[0]), Y(q[1]))], st, False)
        elif k == 'poly':
            _, pts, st, closed = it; segs([(X(u), Y(v)) for u, v in pts], st, closed)
        elif k == 'circle':
            _, c, r, st = it
            if clip is None: S.circle(X(c[0]), Y(c[1]), r * sc, st)
    return X, Y

# ====================================================================== sheet frame, title block, parts list
def frame(S, sheet_no, sheet_tot, title2):
    S.rect(10, 10, 400, 277, 'border')
    for i in range(8):                                             # zone marks
        x = 10 + 50 * i
        if i: S.line(x, 10, x, 14, 'thin'); S.line(x, 283, x, 287, 'thin')
        S.text(x + 25, 13.3, str(i + 1), 2.5, 'C'); S.text(x + 25, 286.3, str(i + 1), 2.5, 'C')
    for j, L in enumerate('ABCD'):
        y = 10 + 69.25 * j
        if j: S.line(10, y, 14, y, 'thin'); S.line(406, y, 410, y, 'thin')
        S.text(12, y + 35.6, L, 2.5, 'C'); S.text(408, y + 35.6, L, 2.5, 'C')
    S.rect(14, 14, 392, 269, 'thin')
    # title block (bottom right) 180 x 34
    x0, y0 = 226.0, 249.0
    S.rect(x0, y0, 180, 34, 'frame')
    S.line(x0 + 50, y0, x0 + 50, y0 + 34, 'frame')
    for k, lab in enumerate(('작성', '검토', '승인')):
        yy = y0 + 34 / 3 * k
        if k: S.line(x0, yy, x0 + 50, yy, 'frame')
        S.text(x0 + 2, yy + 4.2, lab, 2.4); S.line(x0 + 12, yy, x0 + 12, yy + 34 / 3, 'thin'); S.line(x0 + 34, yy, x0 + 34, yy + 34 / 3, 'thin')
        S.text(x0 + 35, yy + 4.2, '날짜', 1.8)
    S.line(x0 + 50, y0 + 14, x0 + 180, y0 + 14, 'frame'); S.line(x0 + 50, y0 + 24, x0 + 180, y0 + 24, 'frame')
    S.text(x0 + 52, y0 + 3.6, '도면명', 1.9); S.text(x0 + 115, y0 + 8.3, '10MD 검출기 모듈 개념도', 4.6, 'C', bold=True)
    S.text(x0 + 115, y0 + 12.6, title2, 2.6, 'C')
    cells = [(50, 106, '도면 번호', DWG), (106, 124, '개정', REV), (124, 146, '장', f'{sheet_no} / {sheet_tot}'), (146, 180, '용지', 'A3')]
    for a, b, lab, val in cells:
        S.line(x0 + a, y0 + 14, x0 + a, y0 + 24, 'thin'); S.text(x0 + a + 1.5, y0 + 17.0, lab, 1.9); S.text(x0 + (a + b) / 2, y0 + 22.2, val, 3.2, 'C', bold=(lab == '도면 번호'))
    cells = [(50, 92, '척도', '1:10 (표기 외)'), (92, 128, '투상법', ''), (128, 146, '단위', 'mm'), (146, 180, '일반 공차', '제작사 제안')]
    for a, b, lab, val in cells:
        S.line(x0 + a, y0 + 24, x0 + a, y0 + 34, 'thin'); S.text(x0 + a + 1.5, y0 + 27.0, lab, 1.9)
        if val: S.text(x0 + (a + b) / 2, y0 + 32.2, val, 2.7, 'C')
    # 3rd-angle symbol + text
    sx, sy = x0 + 100, y0 + 30.5
    S.poly([(sx, sy - 2.6), (sx + 7, sy - 1.5), (sx + 7, sy + 1.5), (sx, sy + 2.6)], 'thin')
    S.line(sx - 1, sy, sx + 8, sy, 'center')
    S.circle(sx + 13, sy, 2.6, 'thin'); S.circle(sx + 13, sy, 1.5, 'thin')
    S.text(sx + 19, sy + 0.9, '3각법', 2.3)
    # status stamp
    S.rect(x0, y0 - 9, 180, 7, 'frame'); S.text(x0 + 90, y0 - 4.2, '견적 요청용 개념도 · 제작 도면 아님 · 상세 설계는 제작사 (주기 1, 2)', 2.8, 'C', bold=True)

PARTS = [  # no, name, qty, material, remark
    (1, '본체 (관)', '1', 'SUS304 / SUS316L', '두께·형상 제작사'),
    (2, '타깃 뚜껑', '1', 'SUS304 / SUS316L', '체결 제작사, 주기 6'),
    (3, 'PMT 챔버 뚜껑', '2', 'SUS304 / SUS316L', '주기 6'),
    (4, '반사판', '1식', 'PTFE', '두께 최소, 주기 4'),
    (5, '격벽', '2', 'SUS304 / SUS316L', '용접, 주기 7'),
    (6, '창', '2', 'PMMA (아크릴)', '관통 가공 금지, 주기 7'),
    (7, 'PMT 카트리지', '2', '—', '해치 일체, PMT R7081, 주기 8'),
    (8, '팽창 보상 벨로즈', '(8)', '금속', '수량·규격 제작사, 주기 9'),
    (9, '충전/벤트 플러그', '2', 'SUS304 / SUS316L', '주기 10'),
    (10, '오일 포트', '1식', 'SUS304 / SUS316L', '충전·배수·통기, 주기 8'),
    (11, '끝판', '2', 'SUS304 / SUS316L', '용접'),
]
def parts_list(S, x0=226.0, ybot=240.0, rh=6.0):
    cols = [(0, 10, '번호'), (10, 52, '명칭'), (52, 64, '수량'), (64, 104, '재질'), (104, 180, '비고')]
    S.rect(x0, ybot - rh, 180, rh, 'frame')
    for a, b, lab in cols:
        if a: S.line(x0 + a, ybot - rh * (len(PARTS) + 1), x0 + a, ybot, 'thin')
        S.text(x0 + (a + b) / 2, ybot - 1.9, lab, 2.6, 'C', bold=True)
    for i, (n, name, q, mat, rem) in enumerate(PARTS):
        yb = ybot - rh * (i + 1)
        S.line(x0, yb - rh, x0 + 180, yb - rh, 'thin')
        for (a, b, _), val in zip(cols, (str(n), name, q, mat, rem)):
            S.text(x0 + (a + b) / 2 if a in (0, 52) else x0 + a + 1.5, yb - 1.9, val, 2.5, 'C' if a in (0, 52) else 'L')
    S.poly([(x0, ybot - rh * (len(PARTS) + 1)), (x0 + 180, ybot - rh * (len(PARTS) + 1)), (x0 + 180, ybot), (x0, ybot)], 'frame')
    S.text(x0 + 180, ybot - rh * (len(PARTS) + 1) - 1.5, '수량의 괄호 = 참고', 2.0, 'R')

def revision_block(S, x0, y0):
    S.rect(x0, y0, 180, 12, 'frame'); S.line(x0, y0 + 6, x0 + 180, y0 + 6, 'thin')
    for a in (12, 120, 150): S.line(x0 + a, y0, x0 + a, y0 + 12, 'thin')
    for a, b, t in ((0, 12, '개정'), (12, 120, '내용'), (120, 150, '날짜'), (150, 180, '승인')): S.text(x0 + (a + b) / 2, y0 + 4.4, t, 2.4, 'C', bold=True)
    for a, b, t in ((0, 12, 'A'), (12, 120, '최초 발행 (견적 요청용)'), (120, 150, DATE), (150, 180, '')): S.text(x0 + (a + b) / 2, y0 + 10.4, t, 2.4, 'C')

# ====================================================================== sheet 1: views
S1 = Sheet(); frame(S1, 1, 2, '단면 A–A · 단면 B–B · 끝면 · 상세 C')
# main view: section A-A 1:10
SC1 = 0.1; OX1 = 20 + 1454 * SC1; OY1 = 80.0
place(S1, model_long(), OX1, OY1, SC1)
X1 = lambda u: OX1 + u * SC1; Y1 = lambda v: OY1 - v * SC1
S1.text(X1(0), 30.0, '단면 A–A   1:10', 4.0, 'C', bold=True)
S1.text(X1(0), Y1(250), 'Gd-LS 충전부', 2.8, 'C')
S1.text(X1(-1210), Y1(-60), '미네랄 오일 충전부', 2.2, 'C'); S1.text(X1(1210), Y1(-60), '미네랄 오일 충전부', 2.2, 'C')
S1.dim(X1(-1000), Y1(0), X1(1000), Y1(0), 13, '2000')
S1.dim(X1(1034), Y1(0), X1(1434), Y1(0), 13, '400 (주기 3)')
S1.dim(X1(-1454), Y1(0), X1(1454), Y1(0), 21, '(약 2900)')
S1.cutting_plane(X1(500), Y1(410), X1(500), Y1(-45), 'B', -1, 0)
S1.circle(X1(1240), Y1(180), 26, 'thin'); S1.text(X1(1240) + 18, Y1(180) - 21, 'C', 4.0, 'C', bold=True)
for n, (tu, tv), (bx, by) in ((1, (-700, -5), (X1(-700), 104)), (4, (-300, 4), (X1(-300), 104)), (2, (-450, 365), (X1(-450), 42)),
                              (3, (-1200, 365), (X1(-1200), 42)), (9, (-900, 373), (X1(-900), 42)), (6, (-1025, 200), (X1(-1025) - 6, 104)),
                              (5, (-1008, 340), (X1(-1080), 42)), (8, (-1200, 350), (X1(-1300), 42)), (11, (-1444, 300), (X1(-1444), 42)),
                              (7, (-1250, 180), (X1(-1250), 104)), (10, (-1466, 28), (X1(-1450), 104))):
    S1.balloon(n, X1(tu), Y1(tv), bx, by)
# section B-B 1:5
SC2 = 0.2; OX2, OY2 = 72.0, 208.0
place(S1, model_bb(), OX2, OY2, SC2)
X2 = lambda u: OX2 + u * SC2; Y2 = lambda v: OY2 - v * SC2
S1.text(OX2, 117.0, '단면 B–B   1:5', 4.0, 'C', bold=True)
S1.text(X2(0), Y2(240), 'Gd-LS 충전부', 2.6, 'C')
S1.dim(X2(-180), Y2(360), X2(180), Y2(360), -10, '360')
S1.dim(X2(180), Y2(0), X2(180), Y2(360), 13, '360')
S1.dim(X2(-188), Y2(-8), X2(188), Y2(-8), 8, '(약 370 이하)')
S1.text(X2(-188), 223.0, '벽·반사판 두께는 과장 표시', 2.2, 'L')
for n, (tu, tv), (bx, by) in ((1, (184, 300), (X2(250), Y2(300))), (2, (-60, 366), (X2(-60), 133)), (4, (-177, 200), (X2(-245), Y2(200)))):
    S1.balloon(n, X2(tu), Y2(tv), bx, by)
# end view (from +y), 1:5
OX3, OY3 = 168.0, 208.0
place(S1, model_end(), OX3, OY3, SC2)
X3 = lambda u: OX3 + u * SC2; Y3 = lambda v: OY3 - v * SC2
S1.text(OX3, 117.0, '끝면 (바깥에서 본 B 끝)   1:5', 4.0, 'C', bold=True)
S1.cutting_plane(X3(0), Y3(400), X3(0), Y3(-40), 'A', -1, 0)
for n, (tu, tv), (bx, by) in ((11, (-176, 200), (X3(-250), Y3(250))), (7, (60, 60), (X3(245), Y3(40))), (10, (155, 332), (X3(245), Y3(350))),
                              (10, (-155, 28), (X3(-250), Y3(20))), (8, (138, 42), (X3(245), Y3(140)))):
    S1.balloon(n, X3(tu), Y3(tv), bx, by)
S1.leader(X3(0), Y3(ZC - 10), X3(60), Y3(-75), 'PMT 케이블 관통', 2.3, 'L')
# view-direction arrow D on the main view
# detail C 1:5
SC4 = 0.2; CL = (316.0, 36.0, 404.0, 122.0)
OX4 = 316.0 - 1004 * SC4; OY4 = 36.0 + 385 * SC4
place(S1, model_long(), OX4, OY4, SC4, clip=CL)
S1.rect(CL[0], CL[1], CL[2] - CL[0], CL[3] - CL[1], 'thin')
X4 = lambda u: OX4 + u * SC4; Y4 = lambda v: OY4 - v * SC4
S1.text((CL[0] + CL[2]) / 2, 30.0, '상세 C   1:5', 4.0, 'C', bold=True)
for n, (tu, tv), (bx, by) in ((5, (1008, 340), (X4(1008), 128)), (6, (1025, 100), (X4(1060), 128)), (8, (1200, 350), (X4(1180), 128)),
                              (7, (1200, 180), (X4(1260), 128)), (11, (1444, 100), (X4(1340), 128))):
    S1.balloon(n, X4(tu), Y4(tv), bx, by, 2.8)
S1.text(CL[0], 138, '숨은선: 단면 뒤의 벨로즈 (배치 참고)\n가상선: PMT (R7081)', 2.3, 'L')
parts_list(S1)
revision_block(S1, 226.0, 146.0)
S1.text(16, 228.0, '주기 (전체는 2매)', 3.2, bold=True)
for i, t in enumerate(['1. 견적 요청용 개념도이며 제작 도면이 아니다. 제작 도면은 제작사가 작성하고 발주자 승인 후 제작한다.',
                       '2. 단위 mm. 괄호 치수는 참고 치수. 표기 없는 두께·체결 위치·용접·밀봉 사양은 제작사 설계. 벽·반사판 두께는 과장 표시.',
                       '3. 필수 치수: Gd-LS 충전부 내측 360 × 360, 길이 2000 (양 격벽 사이). PMT 챔버 400 (창 오일 쪽 면 ~ 끝판 안쪽 면, PMT+베이스 실측으로 최종 확인).',
                       '4. ~ 11. 2매 참조. 기술 요구사항: 기술 요구사양서 ' + SPEC + '.']):
    S1.text(16, 234.5 + i * 5.0, t, 2.5)

# ====================================================================== sheet 2: general notes + design conditions + stacking
S2 = Sheet(); frame(S2, 2, 2, '주기 · 설계 조건 · 적층 개념')
S2.text(18, 26.0, '주기', 4.4, bold=True)
NOTES = [
    '견적 요청용 개념도이며 제작 도면이 아니다. 제작 도면과 계산서는 제작사가 작성하고 발주자 승인 후 제작한다.',
    '단위 mm. 괄호 치수는 참고 치수. 표기 없는 두께, 체결 위치·개수, 용접, 밀봉 사양, 보상기 규격은 제작사가 설계한다. 벽·반사판 두께는 과장 표시.',
    '필수 치수: Gd-LS 충전부 내측 360 × 360, 길이 2000 (양 격벽 사이). PMT 챔버 길이 400 (창의 오일 쪽 면 ~ 끝판 안쪽 면, R7081 + 오일용 베이스 기준, 실측으로 최종 확인). 공차는 제작사가 제안한다. 수량 16대, 1대씩 순차 제작 (첫 1대는 시제품).',
    '반사판 (4): Gd-LS가 닿는 모든 면에 PTFE. 본체에 밀착 (틈·액층 없음), 기계적 고정, 창 앞 약 Ø250만 개방. 두께는 최소로 한다 (두께 1 mm당 검출 효율 약 2.5 % 저하).',
    '각 모듈은 독립 밀봉 용기이며 단독으로 운용·운송할 수 있어야 한다. 4×4 밀착 적층: 외곽 돌출 최소, 적층 하중은 측벽이 지지한다.',
    '타깃 뚜껑 (2)과 PMT 챔버 뚜껑 (3)은 분리한다. 타깃 뚜껑 밀봉부는 Gd-LS / 오일 경계를 통과하지 않는다.',
    '격벽 (5)·창 (6): Gd-LS / 오일 사이 밀봉은 창 1개소로 하며 누설을 감지할 수 있어야 한다. 창 관통 가공 금지.',
    'PMT 챔버는 미네랄 오일 충전. PMT (7)는 해치와 일체로 탈착 (카트리지), 오일 침지, 자기 차폐 포함. 오일부 탈착 밀봉은 해치 1개소. 오일 팽창 처리 방식은 제작사.',
    '벨로즈 (8): Gd-LS 열팽창 보상 (LS 온도 기준 ±10 K, 모듈당 약 ±2 L). 금속제 (고무 불가), 용접 접합, Gd-LS 압력 0 ~ +5 kPa. 배치는 참고, 수량·규격은 제작사.',
    'Gd-LS는 기체와 접촉하지 않는다. 충전/벤트 플러그 (9)는 적층 전 1회 사용. 진공 충전, 충전 후 용접 밀봉, Gd-LS 접액부의 접착제·고무 사용 금지.',
    'Gd-LS·오일 충전 상태로 트럭 운송: 제동 0.8 g, 수직 2 g에서 누설·변형·공기 유입 없을 것. 접액 재질은 Gd-LS (LAB 기반)·미네랄 오일과 장기 호환.',
]
y = 34.0
def wrap(t, width, h):
    out, cur = [], ''
    for word in t.split(' '):
        cand = (cur + ' ' + word).strip()
        if tw(cand, h) > width and cur: out.append(cur); cur = word
        else: cur = cand
    if cur: out.append(cur)
    return out
for i, t in enumerate(NOTES):
    lines = wrap(t, 186, 2.7)
    S2.text(18, y, f'{i + 1}.', 2.7)
    for ln in lines: S2.text(25, y, ln, 2.7); y += 4.3
    y += 1.4
# design conditions table
TX, TY = 18.0, y + 6
S2.text(TX, TY, '설계 조건', 4.4, bold=True)
ROWS = [('항목', '요구값', '구분'), ('Gd-LS 충전부 내측 치수', '360 × 360 × 2000 (격벽 사이)', '필수'), ('수량', '16대 (1대씩 순차 제작)', '필수'),
        ('PMT', 'Hamamatsu R7081 (10"), 양 끝 각 1개', '필수'), ('PMT 챔버 길이', '400 (창 오일 쪽 면 ~ 끝판 안쪽 면)', '필수 (잠정)'), ('LS 온도 범위', '기준 온도 ±10 K', '필수'),
        ('Gd-LS 압력', '0 ~ +5 kPa (게이지), 전 온도 범위', '필수'), ('운송 가속도', '제동 0.8 g, 수직 2 g (충전 상태)', '필수'),
        ('외곽 단면', '약 370 × 370 이하 (4×4 적층)', '목표'), ('Gd-LS 충전량', '약 245 L/대 (밀도 0.86)', '참고'),
        ('Gd-LS 열팽창', '약 0.2 L/K/대', '참고'), ('미네랄 오일 충전량', '약 40 L/챔버', '참고')]
cw = [(0, 46), (46, 152), (152, 186)]; rh = 5.6; ty = TY + 3
for r, row in enumerate(ROWS):
    yy = ty + r * rh
    if r == 0: S2.shade(TX, yy, 186, rh)
    S2.rect(TX, yy, 186, rh, 'thin')
    for (a, b), val in zip(cw, row):
        if a: S2.line(TX + a, yy, TX + a, yy + rh, 'thin')
        S2.text(TX + a + 1.5 if b - a > 40 else TX + (a + b) / 2, yy + 4.0, val, 2.6, 'L' if b - a > 40 else 'C', bold=(r == 0))
# stacking concept (right side)
GX, GY = 240.0, 40.0
S2.text(GX, 30.0, '적층 개념 (끝면 방향)   비례 무시', 3.6, bold=True)
for i in range(4):
    for j in range(4):
        x = GX + i * 22; yb = GY + j * 22
        S2.rect(x, yb, 21, 21, 'thick'); S2.circle(x + 10.5, yb + 10.5, 7, 'thin')
S2.text(GX + 44, GY + 95, '4 × 4 = 16대, 밀착 적층 (모듈끼리 액체 공유 없음)', 2.6, 'C')
S2.text(GX + 44, GY + 100, '각 모듈 끝면: PMT 해치, 오일 포트, 케이블 (서비스는 끝면만)', 2.6, 'C')
S2.line(GX + 92, GY, GX + 92, GY + 87, 'thin'); S2.text(GX + 95, GY + 45, '적층 하중:\n측벽 지지', 2.4)
yS = ty + len(ROWS) * rh + 10
S2.text(TX, yS, '범위 구분 (상세: ' + SPEC + ' 3장)', 4.0, bold=True)
for i, t in enumerate(['제작사: 상세 설계·제작 도면·계산서, 본체·뚜껑·반사판·격벽·창·카트리지 구조물·벨로즈·포트 제작, 시험·검사.',
                       '협의: PMT·Gd-LS·미네랄 오일의 공급과 충전 작업 주체, 적층 프레임·운송 고정.']):
    S2.text(TX, yS + 7 + i * 5.0, t, 2.7)
revision_block(S2, 226.0, 146.0)

# ====================================================================== render sheets (SVG -> PDF, DXF)
def esc(t): return t.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
def to_svg(S, w=420, h=297):
    e = [f'<rect width="{w}" height="{h}" fill="white"/>']
    for it in S.p:
        k = it[0]
        if k == 'shade':
            _, x, y, ww, hh = it; e.append(f'<rect x="{x:.2f}" y="{y:.2f}" width="{ww:.2f}" height="{hh:.2f}" fill="#e6e6e6"/>')
    for it in S.p:
        k = it[0]
        if k == 'fill':
            e.append('<polygon points="' + ' '.join(f'{x:.3f},{y:.3f}' for x, y in it[1]) + '" fill="black" stroke="none"/>')
        elif k == 'line':
            _, x1, y1, x2, y2, st = it; sw, da = STY[st][:2]
            d = f' stroke-dasharray="{da}"' if da else ''
            e.append(f'<line x1="{x1:.3f}" y1="{y1:.3f}" x2="{x2:.3f}" y2="{y2:.3f}" stroke="black" stroke-width="{sw}" stroke-linecap="round"{d}/>')
        elif k == 'poly':
            _, pts, st, closed = it; sw, da = STY[st][:2]; d = f' stroke-dasharray="{da}"' if da else ''
            tag = 'polygon' if closed else 'polyline'
            e.append(f'<{tag} points="' + ' '.join(f'{x:.3f},{y:.3f}' for x, y in pts) + f'" fill="none" stroke="black" stroke-width="{sw}"{d}/>')
        elif k == 'circle':
            _, cx, cy, r, st, fill = it; sw, da = STY[st][:2]; d = f' stroke-dasharray="{da}"' if da else ''
            f = {'black': 'black', 'white': 'white'}.get(fill, 'none')
            e.append(f'<circle cx="{cx:.3f}" cy="{cy:.3f}" r="{r:.3f}" fill="{f}" stroke="black" stroke-width="{sw}"{d}/>')
        elif k == 'text':
            _, x, y, t, hh, al, bold, rot = it
            anchor = {'L': 'start', 'C': 'middle', 'R': 'end'}[al]
            tr = f' transform="rotate({-rot:.1f} {x:.3f} {y:.3f})"' if rot else ''
            for i, ln in enumerate(t.split('\n')):
                e.append(f'<text x="{x:.3f}" y="{y + i * hh * 1.35:.3f}" font-family="{FONT}" font-size="{hh}" text-anchor="{anchor}" '
                         f'font-weight="{"bold" if bold else "normal"}" fill="black"{tr}>{esc(ln)}</text>')
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}mm" height="{h}mm" viewBox="0 0 {w} {h}">' + '\n'.join(e) + '</svg>'

svgs = []
for i, S in enumerate((S1, S2), 1):
    fn = os.path.join(BUILD, f'drawing_sheet{i}.svg'); open(fn, 'w').write(to_svg(S)); svgs.append(fn)
    subprocess.run(['rsvg-convert', '-f', 'png', '-d', '150', '-p', '150', '-o', os.path.join(BUILD, f'drawing_sheet{i}.png'), fn], check=True)
subprocess.run(['rsvg-convert', '-f', 'pdf', '-o', os.path.join(OUT, f'{DWG}_concept_drawing.pdf')] + svgs, check=True)

# ---------------------------------------------------------------- DXF R12 (both sheets; 1 unit = 0.1 paper mm, y up)
SUBST = {'₂': '2', '–': '-', '—': '-', '≈': '약'}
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
def write_dxf(sheets, fn, k=10.0, gap=440.0):
    E = []; ext = [1e18, 1e18, -1e18, -1e18]
    def g(*pairs):
        for c, v in pairs: E.append(f'{c}\n{v}')
    def P(x, y, off):
        X, Y = (x + off) * k, (297.0 - y) * k
        ext[0] = min(ext[0], X); ext[1] = min(ext[1], Y); ext[2] = max(ext[2], X); ext[3] = max(ext[3], Y); return X, Y
    for si, S in enumerate(sheets):
        off = si * gap
        for it in S.p:
            kd = it[0]
            if kd == 'line':
                _, x1, y1, x2, y2, st = it; a = P(x1, y1, off); b = P(x2, y2, off)
                g((0, 'LINE'), (8, STY[st][2]), (10, f'{a[0]:.2f}'), (20, f'{a[1]:.2f}'), (30, '0'), (11, f'{b[0]:.2f}'), (21, f'{b[1]:.2f}'), (31, '0'))
            elif kd == 'poly':
                _, pts, st, closed = it; n = len(pts)
                for i in range(n if closed else n - 1):
                    a = P(*pts[i], off); b = P(*pts[(i + 1) % n], off)
                    g((0, 'LINE'), (8, STY[st][2]), (10, f'{a[0]:.2f}'), (20, f'{a[1]:.2f}'), (30, '0'), (11, f'{b[0]:.2f}'), (21, f'{b[1]:.2f}'), (31, '0'))
            elif kd == 'fill':
                pts = it[1]
                for i in range(1, len(pts) - 1):                      # fan of SOLID triangles
                    a = P(*pts[0], off); b = P(*pts[i], off); c = P(*pts[i + 1], off)
                    g((0, 'SOLID'), (8, 'FILL'), (10, f'{a[0]:.2f}'), (20, f'{a[1]:.2f}'), (30, '0'), (11, f'{b[0]:.2f}'), (21, f'{b[1]:.2f}'), (31, '0'),
                      (12, f'{c[0]:.2f}'), (22, f'{c[1]:.2f}'), (32, '0'), (13, f'{c[0]:.2f}'), (23, f'{c[1]:.2f}'), (33, '0'))
            elif kd == 'circle':
                _, cx, cy, r, st, fill = it; a = P(cx, cy, off)
                g((0, 'CIRCLE'), (8, STY[st][2]), (10, f'{a[0]:.2f}'), (20, f'{a[1]:.2f}'), (30, '0'), (40, f'{r * k:.2f}'))
            elif kd == 'text':
                _, x, y, t, hh, al, bold, rot = it
                for i, ln in enumerate(t.split('\n')):
                    a = P(x, y + i * hh * 1.35, off); hal = {'L': 0, 'C': 1, 'R': 2}[al]
                    g((0, 'TEXT'), (8, 'TEXT'), (10, f'{a[0]:.2f}'), (20, f'{a[1]:.2f}'), (30, '0'), (40, f'{hh * k * 0.82:.2f}'), (1, dxf_str(ln)), (50, f'{rot:.1f}'), (7, 'KOR'))
                    if hal: g((72, hal), (11, f'{a[0]:.2f}'), (21, f'{a[1]:.2f}'), (31, '0'))
    L = []
    def h(c, v): L.append(f'{c}\n{v}')
    h(0, 'SECTION'); h(2, 'HEADER'); h(9, '$ACADVER'); h(1, 'AC1009'); h(9, '$DWGCODEPAGE'); h(3, 'ANSI_949')
    h(9, '$EXTMIN'); h(10, f'{ext[0]:.2f}'); h(20, f'{ext[1]:.2f}'); h(30, '0'); h(9, '$EXTMAX'); h(10, f'{ext[2]:.2f}'); h(20, f'{ext[3]:.2f}'); h(30, '0')
    h(9, '$LTSCALE'); h(40, '1.0'); h(9, '$MEASUREMENT'); h(70, 1); h(0, 'ENDSEC')
    h(0, 'SECTION'); h(2, 'TABLES')
    LT = [('CONTINUOUS', 'Solid', []), ('DASHED', '__ __', [20.0, -10.0]), ('CENTER', '____ _ ____', [80.0, -12.0, 15.0, -12.0]),
          ('PHANTOM', '____ _ _ ____', [80.0, -12.0, 12.0, -12.0, 12.0, -12.0])]
    h(0, 'TABLE'); h(2, 'LTYPE'); h(70, len(LT))
    for name, desc, pat in LT:
        h(0, 'LTYPE'); h(2, name); h(70, 0); h(3, desc); h(72, 65); h(73, len(pat)); h(40, f'{sum(abs(x) for x in pat):.1f}')
        for x in pat: h(49, f'{x:.1f}')
    h(0, 'ENDTAB')
    lays = {v[2]: (v[3], v[4]) for v in STY.values()}; lays['TEXT'] = (7, 'CONTINUOUS'); lays['FILL'] = (7, 'CONTINUOUS')
    h(0, 'TABLE'); h(2, 'LAYER'); h(70, len(lays) + 1)
    h(0, 'LAYER'); h(2, '0'); h(70, 0); h(62, 7); h(6, 'CONTINUOUS')
    for name, (col, lt) in lays.items(): h(0, 'LAYER'); h(2, name); h(70, 0); h(62, col); h(6, lt)
    h(0, 'ENDTAB')
    h(0, 'TABLE'); h(2, 'STYLE'); h(70, 1)
    h(0, 'STYLE'); h(2, 'KOR'); h(70, 0); h(40, '0'); h(41, '1.0'); h(50, '0'); h(71, 0); h(42, '25'); h(3, 'malgun.ttf'); h(4, '')
    h(0, 'ENDTAB'); h(0, 'ENDSEC')
    h(0, 'SECTION'); h(2, 'ENTITIES'); L.extend(E); h(0, 'ENDSEC'); h(0, 'EOF')
    with open(fn, 'w', encoding='cp949', newline='\r\n') as fh: fh.write('\n'.join(L) + '\n')
write_dxf([S1, S2], os.path.join(OUT, f'{DWG}_concept_drawing.dxf'))

# ====================================================================== technical specification (A4 portrait)
class Doc:
    W, H, ML, MR, MT, MB = 210.0, 297.0, 22.0, 22.0, 30.0, 22.0
    def __init__(s): s.pages = []; s.new()
    def new(s):
        s.cur = Sheet(); s.pages.append(s.cur); s.y = s.MT
    def need(s, h):
        if s.y + h > s.H - s.MB: s.new()
    def para(s, t, h=3.1, indent=0.0, lead=5.0, bold=False, gap=1.2):
        lines = wrap(t, s.W - s.ML - s.MR - indent, h)
        for ln in lines:
            s.need(lead); s.cur.text(s.ML + indent, s.y + h, ln, h, 'L', bold); s.y += lead
        s.y += gap
    def head(s, t, lvl=1):
        h = {1: 4.4, 2: 3.5}[lvl]; s.need(h * 3.2 + 8)
        s.y += 3 if lvl == 1 else 1.5
        s.cur.text(s.ML, s.y + h, t, h, 'L', True); s.y += h + (3.2 if lvl == 1 else 2.2)
        if lvl == 1: s.cur.line(s.ML, s.y - 1.6, s.W - s.MR, s.y - 1.6, 'thin')
    def clause(s, num, t, h=3.1):
        lines = wrap(t, s.W - s.ML - s.MR - 13, h)
        s.need(5.0 * len(lines))
        s.cur.text(s.ML, s.y + h, num, h)
        for ln in lines: s.cur.text(s.ML + 13, s.y + h, ln, h); s.y += 5.0
        s.y += 1.0
    def table(s, cols, rows, h=2.8, head=True):
        """cols = [(title, width_mm, align)]; rows = list of tuples."""
        W = sum(c[1] for c in cols); x0 = s.ML
        def row_h(r): return max(len(wrap(str(v), c[1] - 3, h)) for v, c in zip(r, cols)) * 4.4 + 2.4
        def draw(r, is_head):
            rh = row_h(r); s.need(rh)
            if is_head: s.cur.shade(x0, s.y, W, rh)
            s.cur.rect(x0, s.y, W, rh, 'thin'); x = x0
            for v, (title, w, al) in zip(r, cols):
                if x > x0: s.cur.line(x, s.y, x, s.y + rh, 'thin')
                for k, ln in enumerate(wrap(str(v), w - 3, h)):
                    tx = x + 1.5 if al == 'L' else x + w / 2
                    s.cur.text(tx, s.y + 1.2 + h + k * 4.4, ln, h, 'L' if al == 'L' else 'C', is_head)
                x += w
            s.y += rh
        if head: draw([c[0] for c in cols], True)
        for r in rows:
            if s.y + row_h(r) > s.H - s.MB:
                s.new()
                if head: draw([c[0] for c in cols], True)
            draw(r, False)
        s.y += 4

D = Doc()
c = D.cur
# cover block
c.text(D.ML, 40, '10MD 검출기 모듈', 6.5, 'L', True); c.text(D.ML, 50, '제작 기술 요구사양서', 6.5, 'L', True)
c.text(D.ML, 58, '(견적 요청용)', 3.6)
D.y = 70
D.table([('항목', 40, 'L'), ('내용', 126, 'L')],
        [('문서 번호', SPEC), ('개정', f'{REV} ({DATE})'), ('관련 도면', f'{DWG} 10MD 검출기 모듈 개념도 (2매)'), ('문서 구분', '견적 요청 (RFQ) 기술 문서'),
         ('발행', '(발주자 기재)'), ('문의처', '(발주자 기재)')])
D.head('개정 이력', 2)
D.table([('개정', 16, 'C'), ('일자', 30, 'C'), ('내용', 120, 'L')], [('A', DATE, '최초 발행 (견적 요청용)')])
D.head('목차', 2)
for t in ['1. 일반', '2. 용어', '3. 공급 범위', '4. 설계 조건', '5. 기능 요구사항', '6. 재질', '7. 금지 사항', '8. 시험 및 검사', '9. 제출 자료', '10. 견적 요청 사항']:
    D.para(t, 3.1, 4, 4.8, gap=0)
D.new()
D.head('1. 일반')
D.clause('1.1', '목적: 본 사양서는 10MD 검출기 모듈 (이하 "모듈")의 설계·제작에 대한 발주자의 필수 요구사항을 정한다. 제작사는 본 사양서와 도면 ' + DWG + '를 기준으로 상세 설계안과 견적을 제출한다.')
D.clause('1.2', '적용 범위: 모듈 16대. 1대씩 순차 제작·납품하며, 첫 1대는 시제품으로 성능을 확인한 뒤 후속 제작에 반영한다.')
D.clause('1.3', '설계 원칙: 본 사양서에 명시된 사항은 필수 요구사항이다. 명시되지 않은 사항 (재료 두께, 체결 위치와 개수, 용접, 밀봉 사양, 보상기 규격, 포트 규격 등)은 제작사가 설계하여 제안한다. 성능상 유리한 대안은 근거와 함께 제안할 수 있다.')
D.clause('1.4', '우선순위: 본 사양서와 도면이 상충하면 본 사양서를 우선한다. 불명확한 사항은 견적 전에 서면으로 질의한다.')
D.clause('1.5', '모듈의 개요: 모듈은 Gd-LS를 채운 직육면체 타깃과, 그 양 끝에 미네랄 오일을 채운 PMT 챔버로 구성된 독립 밀봉 용기이다. 16대를 4×4로 밀착 적층하여 컨테이너로 트럭 운송하며, 운송 중에도 액체가 채워져 있다.')
D.head('2. 용어')
D.table([('용어', 36, 'L'), ('정의', 130, 'L')],
        [('Gd-LS', '가돌리늄을 첨가한 액체섬광체. LAB (선형 알킬벤젠) 기반. 타깃에 채우는 액체'), ('타깃', 'Gd-LS를 채우는 모듈 중앙부 (도면의 Gd-LS 충전부)'),
         ('PMT 챔버', '모듈 양 끝의 미네랄 오일 충전부. PMT가 들어감'), ('격벽', '타깃과 PMT 챔버를 나누는 벽 (부품 5)'),
         ('창', '격벽의 PMT 앞에 설치하는 아크릴 판 (부품 6). Gd-LS와 오일 사이 유일한 밀봉 부위'),
         ('PMT 카트리지', '해치에 PMT를 고정한 일체형 조립품 (부품 7). 끝판의 구멍으로 통째로 탈착'),
         ('벨로즈', 'Gd-LS의 열팽창을 흡수하는 금속 신축 부재 (부품 8)'), ('접액부', 'Gd-LS 또는 미네랄 오일에 닿는 모든 표면과 부품'),
         ('필수 / 목표 / 참고', '필수 = 반드시 충족. 목표 = 충족이 원칙이나 불가하면 수치와 함께 협의. 참고 = 설계 참고용 값')])
D.head('3. 공급 범위')
D.table([('항목', 82, 'L'), ('제작사', 22, 'C'), ('발주자', 22, 'C'), ('비고', 40, 'L')],
        [('상세 설계, 제작 도면, 강도·압력 계산서', '●', '승인', ''), ('본체, 뚜껑, 반사판, 격벽, 창, 끝판, 포트, 플러그 (부품 1–6, 9–11)', '●', '', ''),
         ('PMT 카트리지 구조물 (해치, 프레임, 자기 차폐)', '●', '', 'PMT 본체 제외'), ('팽창 보상 벨로즈 (부품 8) 선정·설치', '●', '', '표준품 권장'),
         ('PMT (R7081), 베이스, 케이블', '협의', '협의', '공급 주체 협의'), ('Gd-LS, 미네랄 오일', '협의', '협의', '공급 주체 협의'),
         ('충전 작업 (Gd-LS, 오일)', '협의', '협의', '충전 절차서는 제작사 작성'), ('시험·검사 (8장)', '●', '입회', ''),
         ('적층 프레임, 운송 고정', '제안', '협의', '')])
D.head('4. 설계 조건')
D.table([('항목', 46, 'L'), ('요구값', 86, 'L'), ('구분', 16, 'C'), ('비고', 18, 'L')],
        [('Gd-LS 충전부 내측 치수', '360 × 360 mm, 길이 2000 mm (양 격벽 사이)', '필수', '공차 제안'),
         ('수량', '16대, 1대씩 순차 제작', '필수', ''), ('모듈 구성', '독립 밀봉 용기, 단독 운용·운송 가능, 모듈 외부 부속 장치 없음', '필수', ''),
         ('적층', '4×4 밀착 적층, 적층 하중은 측벽 지지', '필수', '4단'), ('외곽 단면', '약 370 × 370 mm 이하', '목표', '돌출 시 협의'),
         ('PMT', 'Hamamatsu R7081 (10인치), 양 끝 각 1개, 오일 침지', '필수', ''),
         ('PMT 챔버 길이', '400 mm (창의 오일 쪽 면 ~ 끝판 안쪽 면)', '필수', '잠정, 4.1 참조'), ('LS 온도 범위', '기준 온도 ±10 K (계절 변화 포함)', '필수', ''),
         ('Gd-LS 압력', '0 ~ +5 kPa (게이지), 전 온도 범위에서 음압 없음', '필수', ''),
         ('운송 가속도', '제동 0.8 g (길이 방향), 수직 2 g, 액체 충전 상태', '필수', ''), ('운송 환경', '트럭, 온도 제어 컨테이너', '참고', ''),
         ('모듈 전체 길이', '약 2900 mm (격벽·창·끝판 두께에 따라 변함)', '참고', ''),
         ('Gd-LS 충전량', '약 245 L/대, 밀도 0.86 g/cm³', '참고', ''), ('Gd-LS 열팽창', '약 0.2 L/K/대 (±10 K에서 약 ±2.2 L)', '참고', ''),
         ('미네랄 오일 충전량', '약 40 L/챔버', '참고', '챔버 길이에 따름'), ('모듈 질량 (충전)', '약 450 kg', '참고', '')])
D.clause('4.1', 'PMT 챔버 길이 400 mm의 근거 (Hamamatsu 데이터시트 TPMH1376E 외형도): R7081 구 지름 Ø253 ± 5, 광음극 Ø220 min., 꼭지점 ~ 핀 끝 300 max. 여기에 창 ~ PMT 오일 틈 약 10, 오일용 포팅 베이스 약 40–50, 케이블 출구·카트리지 뒤판 약 30, 공차 10–20을 더한 값이다. 제작사는 발주자가 제공하는 PMT + 베이스 실측값으로 확인하고, 400 mm로 부족하면 편차로 제안한다.')
D.head('5. 기능 요구사항')
D.head('5.1 본체와 뚜껑', 2)
D.clause('5.1.1', '각 모듈은 독립된 밀봉 용기로 하며, 모듈 간 액체를 공유하지 않는다.')
D.clause('5.1.2', '타깃 뚜껑 (2)과 PMT 챔버 뚜껑 (3)은 분리한다. 타깃 뚜껑의 밀봉부는 Gd-LS와 오일의 경계를 통과하지 않아야 한다. 밀봉부 누설 시 Gd-LS와 오일이 섞이지 않아야 한다.')
D.clause('5.1.3', '외곽의 측면·상하면 돌출은 최소로 한다. 뚜껑 체결을 위한 절곡은 내측을 권장하며, 외측 돌출이 불가피하면 그 치수를 제안서에 명시한다.')
D.clause('5.1.4', '적층 하중 (상부 3대)은 측벽이 지지하며, 뚜껑판을 통해 액체에 하중이 전달되지 않아야 한다.')
D.head('5.2 반사판', 2)
D.clause('5.2.1', 'Gd-LS가 닿는 모든 면 (바닥, 측면, 뚜껑, 격벽 면)에 PTFE 반사판을 설치한다. 창 앞 약 Ø250 범위만 개방한다.')
D.clause('5.2.2', '반사판은 본체에 밀착하여 판 뒤에 틈이나 액층이 없어야 한다. 고정은 기계적 방법으로 하며 접착제는 사용하지 않는다. 벽을 관통하는 체결은 지양한다.')
D.clause('5.2.3', '반사판과 벽의 두께는 가능한 한 얇게 한다. 모듈 사이 물질의 두께는 검출 효율을 직접 낮춘다 (PTFE 1 mm당 약 2.5 %). Gd-LS 중 반사율 약 0.95 수준을 목표로 한다.')
D.head('5.3 격벽과 창', 2)
D.clause('5.3.1', '격벽 (5)은 본체에 용접한다. 창 (6)은 PMMA로 하며 관통 가공을 하지 않는다.')
D.clause('5.3.2', 'Gd-LS와 오일 사이의 밀봉은 창 1개소로 하며, 밀봉부의 누설을 외부에서 감지할 수 있어야 한다.')
D.clause('5.3.3', '창 고정은 응력 집중과 과압축이 없도록 하고, 온도 변화에 따른 팽창 차를 허용하며, 운송 진동에 이완되지 않아야 한다. 설계 차압: 운송 제동 시 약 15 kPa.')
D.head('5.4 PMT 챔버와 카트리지', 2)
D.clause('5.4.1', 'PMT 챔버에는 미네랄 오일을 채우고, PMT는 오일에 침지한다. PMT 자기 차폐를 포함한다.')
D.clause('5.4.2', 'PMT는 해치와 일체인 카트리지 (7)로 끝판의 구멍을 통해 탈착한다. 교체 시 챔버 내부 작업이 없어야 하며, Gd-LS 측은 개방하지 않는다.')
D.clause('5.4.3', '오일보다 아래의 탈착 밀봉은 해치 1개소로 한다. 끝판은 본체에 용접한다.')
D.clause('5.4.4', 'PMT와 카트리지는 운송 중 고정되어야 한다 (외팔보 지지 지양). PMT와 창 사이는 오일로 채우며 접촉·예압은 요구하지 않는다.')
D.clause('5.4.5', '오일 충전·배수 포트와 PMT 케이블 관통은 끝면에 둔다. 오일의 열팽창 처리 방식 (통기 등)은 제작사가 정하되, 운송 중 오일이 넘치지 않아야 한다. 오일은 공기와 접촉해도 된다.')
D.head('5.5 Gd-LS 팽창 보상', 2)
D.clause('5.5.1', 'Gd-LS의 열팽창은 모듈에 내장한 금속 벨로즈 (8)로 흡수한다. 모듈 외부의 보상 장치는 두지 않는다.')
D.clause('5.5.2', 'Gd-LS는 어디에서도 기체와 접촉하지 않는다. 벨로즈의 Gd-LS 측은 금속으로 하고, 접속은 용접으로 한다 (기계적 밀봉 없음).')
D.clause('5.5.3', '전 온도 범위 (±10 K)에서 Gd-LS 압력은 0 ~ +5 kPa로 한다. 이를 위해 벨로즈 전 행정에서의 압력 변화는 4 kPa 이하가 되도록 벨로즈 강성을 정한다.')
D.clause('5.5.4', '벨로즈는 운송 진동에 대비한 가이드·스톱과 내부 공기 배출 수단을 갖춘다.')
D.clause('5.5.5', '참고 배치: PMT 챔버 모서리 4개소, 끝마다 4개 (모듈당 8개), 외경 약 80 mm급, 행정 약 ±70 mm, 개당 강성 약 0.1 N/mm 이하. 수량·규격·배치는 제작사가 정한다.')
D.head('5.6 충전과 서비스', 2)
D.clause('5.6.1', 'Gd-LS 충전·벤트 플러그 (9) 2개를 타깃 뚜껑 상면에 둔다. 높이는 적층에 지장이 없어야 하며, 운송 중 풀림·누설·공기 유입이 없어야 한다. 적층 전 1회 사용한다.')
D.clause('5.6.2', 'Gd-LS 충전 시 벨로즈 위치를 충전 온도에 맞게 설정할 수 있어야 한다. 제작사는 충전 절차서를 작성한다.')
D.clause('5.6.3', '모듈에 교정 (선원 삽입)용 관통부는 두지 않는다.')
D.head('6. 재질')
D.table([('부위', 46, 'L'), ('요구', 120, 'L')],
        [('본체, 뚜껑, 격벽, 끝판, 포트', 'SUS304 또는 SUS316L'), ('반사판', 'PTFE'), ('창', 'PMMA (아크릴), 응력 제거품'),
         ('벨로즈', '금속 (Gd-LS 측). 재질은 제작사 제안'), ('개스킷, 씰, 그 외 접액 재질', 'Gd-LS (LAB 기반) 및 미네랄 오일과 장기 호환. 재질명 제출, 필요 시 침지 시험 자료 제출'),
         ('오일 접액부', '미네랄 오일 호환')])
D.head('7. 금지 사항')
for t in ['창의 관통 가공', 'Gd-LS 접액부의 고무 부품 (벨로즈 등). 산소가 투과하여 수개월 내 Gd-LS가 열화된다. 씰 재질은 협의', 'Gd-LS 접액부의 접착제',
          '타깃의 진공 충전 (얇은 벽의 좌굴)', 'Gd-LS 충전 후의 용접 밀봉 (화재 위험)', '모듈 간 액체 공유', 'Gd-LS와 기체의 접촉']:
    D.para('· ' + t, 3.1, 2, 5.0, gap=0.2)
D.head('8. 시험 및 검사')
D.table([('항목', 40, 'L'), ('대상', 40, 'L'), ('방법·기준', 64, 'L'), ('시점', 22, 'C')],
        [('치수 검사', 'Gd-LS 충전부 내측', '필수 치수 확인', '출하 전'), ('He 누설 시험', '타깃 (벨로즈 포함), 오일 챔버 각각', '기준은 제작사 제안', '출하 전'),
         ('압력 시험', '타깃, 오일 챔버', '시험 압력은 제작사 제안 (설계 압력 이상)', '출하 전'), ('창 밀봉 누설 감지 확인', '창 밀봉부', '감지 기능 확인', '출하 전'),
         ('벨로즈 특성', '벨로즈', '행정 대비 Gd-LS 압력 기록 (5.5.3 충족)', '출하 전'), ('세척', '접액부 전체', '탈지·세척 후 밀봉 출하', '출하 시'),
         ('온도 시험', '시제품 (첫 1대)', '충전 상태에서 온도 변화 시 Gd-LS 압력, 벨로즈 행정, 변형 측정', '시제품')])
D.head('9. 제출 자료')
D.table([('자료', 82, 'L'), ('견적 시', 28, 'C'), ('설계 승인 시', 28, 'C'), ('출하 시', 28, 'C')],
        [('설계 제안서 (구조, 두께, 체결, 밀봉, 벨로즈 개요)', '●', '', ''), ('견적 (1대 및 16대 단가, 시제품 비용), 일정', '●', '', ''),
         ('본 사양서 대비 편차 목록', '●', '●', ''), ('제작 도면, 강도·압력 계산서, 벨로즈 선정 근거', '', '●', ''), ('재질명, 재질 성적서', '', '●', '●'),
         ('충전 절차서, PMT 교체 절차서', '', '●', ''), ('시험 성적서, 모듈 질량', '', '', '●')])
D.head('10. 견적 요청 사항')
for t in ['10.1  9장의 견적 시 자료 일체.', '10.2  본 사양서의 각 조항에 대한 충족 여부와 편차 (편차가 있으면 사유와 대안).',
          '10.3  시제품 1대의 제작 기간과 이후 1대당 제작 기간.', '10.4  추가 정보가 필요한 사항의 질의 목록.']:
    D.para(t, 3.1, 0, 5.0, gap=0.4)
# header/footer on every page
NP = len(D.pages)
for i, P in enumerate(D.pages, 1):
    P.line(D.ML, 20, D.W - D.MR, 20, 'thin')
    P.text(D.ML, 17.5, '10MD 검출기 모듈 제작 기술 요구사양서', 2.6); P.text(D.W - D.MR, 17.5, f'{SPEC}  개정 {REV}', 2.6, 'R')
    P.line(D.ML, D.H - 15, D.W - D.MR, D.H - 15, 'thin')
    P.text(D.ML, D.H - 10.5, f'관련 도면 {DWG}', 2.4); P.text(D.W - D.MR, D.H - 10.5, f'{i} / {NP}', 2.4, 'R')
svgs = []
for i, P in enumerate(D.pages, 1):
    fn = os.path.join(BUILD, f'spec_p{i}.svg'); open(fn, 'w').write(to_svg(P, 210, 297)); svgs.append(fn)
    subprocess.run(['rsvg-convert', '-f', 'png', '-d', '120', '-p', '120', '-o', os.path.join(BUILD, f'spec_p{i}.png'), fn], check=True)
subprocess.run(['rsvg-convert', '-f', 'pdf', '-o', os.path.join(OUT, f'{SPEC}_technical_spec.pdf')] + svgs, check=True)
print('wrote', OUT, 'spec pages', NP)
