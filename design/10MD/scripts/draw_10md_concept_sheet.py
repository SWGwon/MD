#!/usr/bin/env python3
"""10MD module concept sheet for the manufacturer (A3, 2 pages, Korean).
   python3 draw_10md_concept_sheet.py OUT_DIR
Needs OUT_DIR/concept_exploded.png and concept_stack.png from build_10md_concept.py.
Mineral-oil PMT chambers, LS fill plugs on the lid, welded end plates with round PMT hatches.
Writes concept_p1.svg, concept_p2.svg, 10md_concept_sheet.pdf, concept_p1.png, concept_p2.png.
Only the essential concept is fixed here; joining, thicknesses, seals are the manufacturer's call."""
import math, os, subprocess, sys

OUT = sys.argv[1]
FONT = 'NanumGothic'
DK, GR, LG = '#222', '#666', '#999'
SUSF, LSF, PTF, ACRF, PMTF, PORTC, CALC, RED = '#c9ced6', '#d3e5f8', '#ffffff', '#bfe6f6', '#555a61', '#2a74d6', '#8a5cc2', '#c0392b'

def esc(s): return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')

class Sheet:
    def __init__(s): s.e = []
    def add(s, x): s.e.append(x)
    def text(s, x, y, t, size=3.0, anchor='start', weight='normal', color=DK):
        lines = t.split('\n')
        sp = ''.join(f'<tspan x="{x:.2f}" dy="{0 if i == 0 else size * 1.3:.2f}">{esc(l)}</tspan>' for i, l in enumerate(lines))
        s.add(f'<text x="{x:.2f}" y="{y:.2f}" font-family="{FONT}" font-size="{size}" text-anchor="{anchor}" font-weight="{weight}" fill="{color}">{sp}</text>')
    def line(s, x1, y1, x2, y2, w=0.25, color=DK, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ''
        s.add(f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" stroke="{color}" stroke-width="{w}"{d}/>')
    def rect(s, x, y, w, h, fill='none', stroke=DK, sw=0.25, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ''
        s.add(f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}/>')
    def circle(s, cx, cy, r, fill='none', stroke=DK, sw=0.25, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ''
        s.add(f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r:.2f}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}/>')
    def poly(s, pts, fill='none', stroke=DK, sw=0.25):
        p = ' '.join(f'{x:.2f},{y:.2f}' for x, y in pts)
        s.add(f'<polygon points="{p}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')
    def callout(s, tx, ty, x, y, t, size=2.8, anchor='start', color=DK):
        s.text(tx, ty, t, size, anchor, color=color)
        w = sum(0.95 if ord(c) > 0x1100 else 0.55 for c in t.split('\n')[0]) * size   # rough text width
        lx = tx - 1 if anchor == 'start' else tx + 1
        if anchor == 'start' and x > tx + w: lx = tx + w + 1
        if anchor == 'end' and x < tx - w: lx = tx - w - 1
        if anchor == 'middle': lx = tx
        ly = ty - size * 0.35 if anchor != 'middle' else (ty + 1 if y > ty else ty - size)
        s.line(lx, ly, x, y, 0.2, GR); s.circle(x, y, 0.5, GR, 'none', 0)
    def dim_h(s, x1, x2, y, t, size=2.8, ext=None):
        if ext is not None:
            s.line(x1, ext, x1, y + 1, 0.15, GR); s.line(x2, ext, x2, y + 1, 0.15, GR)
        s.line(x1, y, x2, y, 0.2, DK)
        for xa, d in ((x1, 1), (x2, -1)):
            s.poly([(xa, y), (xa + d * 1.6, y - 0.6), (xa + d * 1.6, y + 0.6)], DK, DK, 0.1)
        s.text((x1 + x2) / 2, y - 1, t, size, 'middle')
    def dim_v(s, x, y1, y2, t, size=2.8, ext=None, side=-1):
        if ext is not None:
            s.line(ext, y1, x - side * 1, y1, 0.15, GR); s.line(ext, y2, x - side * 1, y2, 0.15, GR)
        s.line(x, y1, x, y2, 0.2, DK)
        for ya, d in ((y1, 1), (y2, -1)):
            s.poly([(x, ya), (x - 0.6, ya + d * 1.6), (x + 0.6, ya + d * 1.6)], DK, DK, 0.1)
        xm, ym = x + side * 1.2, (y1 + y2) / 2
        s.add(f'<text x="{xm:.2f}" y="{ym:.2f}" font-family="{FONT}" font-size="{size}" text-anchor="middle" fill="{DK}" transform="rotate(-90 {xm:.2f} {ym:.2f})">{esc(t)}</text>')
    def image(s, href, x, y, w, h):
        s.add(f'<image href="{href}" x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" preserveAspectRatio="xMidYMid meet"/>')
    def frame(s, title, page):
        s.rect(8, 8, 404, 281, 'none', DK, 0.5)
        s.text(14, 19, title, 6.0, weight='bold')
        s.text(14, 26, '제작 의뢰용 개념도. 아래 "고정 조건"만 지켜 주시고, 세부 설계(용접, 두께, 씰, 고정 방식)는 제작사 제안을 따릅니다.', 3.0, color=GR)
        s.rect(318, 12, 90, 16, 'none', DK, 0.3)
        s.text(321, 17.5, 'MD 차세대 검출기 · 10MD 모듈', 2.8)
        s.text(321, 22.2, '개념 Rev.6 · 2026-11-20', 2.8)
        s.text(321, 26.4, f'{page}/2 · 단위 mm · 축척 표기 외 비례 아님', 2.3, color=GR)
    def svg(s):
        return ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="420mm" height="297mm" viewBox="0 0 420 297">'
                '<rect width="420" height="297" fill="white"/>' + '\n'.join(s.e) + '</svg>')

# R7081 silhouette (RAT profile): r(z), z from apex 96.7 to neck end -142
ZE = [96.7, 40.0, 0.0, -40.0, -90.0, -142.0]; RE = [0.0, 111.0, 130.0, 111.0, 42.25, 42.25]; ZO = [-40.0, 0.0, 0.0, 40.0, -142.0]
def rho(z):
    for i in range(5):
        if z > ZE[i] or z < ZE[i + 1]: continue
        if RE[i] == RE[i + 1]: return RE[i]
        a = ((ZE[i + 1] - ZE[i]) * (ZE[i + 1] + ZE[i] - 2 * ZO[i]) / (RE[i + 1] - RE[i]) + RE[i + 1] + RE[i]) / 2
        return a + math.sqrt(max((ZE[i] - ZO[i]) ** 2 + (RE[i] - a) ** 2 - (z - ZO[i]) ** 2, 0.0))
    return 0.0

# ====================================================================== page 1: drawings
p = Sheet(); p.frame('10MD 검출기 모듈 개념도', 1)
# ---------------- long section 1:10
S1 = 0.1; X0 = 30.0; YB = 108.0
def X(y): return X0 + (y + 1410) * S1
def Y(z): return YB - z * S1
p.text(14, 40, '① 길이방향 단면 (1:10)', 3.6, weight='bold')
# shell
p.rect(X(-1410), Y(362), 2820 * S1, 364 * S1, SUSF, DK, 0.35)
p.rect(X(-1400), Y(360), 2800 * S1, 360 * S1, 'white', DK, 0.15)
# Gd-LS target
p.rect(X(-1000), Y(360), 2000 * S1, 360 * S1, LSF, 'none', 0)
for z0 in (0, 355):  # PTFE bottom / lid
    p.rect(X(-1000), Y(z0 + 5), 2000 * S1, 5 * S1, PTF, LG, 0.12)
OILF = '#fbf0c9'
for s in (1, -1):
    # mineral-oil PMT chamber (small N2 space at the top)
    p.rect(min(X(s * 1010), X(s * 1400)), Y(332), 390 * S1, 332 * S1, OILF, 'none', 0)
    yb = 1000 if s > 0 else -1010
    p.rect(X(yb), Y(360), 10 * S1, (360 - 320) * S1, SUSF, DK, 0.2)               # welded SUS bulkhead (above window)
    p.rect(X(yb), Y(40), 10 * S1, 40 * S1, SUSF, DK, 0.2)                         # (below window)
    ya = 1010 if s > 0 else -1030
    p.rect(X(ya), Y(345), 20 * S1, 330 * S1, ACRF, DK, 0.2)                       # round acrylic window (no holes)
    ym = 995 if s > 0 else -1000
    p.rect(X(ym), Y(355), 5 * S1, (355 - 305) * S1, PTF, LG, 0.12)               # PTFE mask (above aperture)
    p.rect(X(ym), Y(55), 5 * S1, 50 * S1, PTF, LG, 0.12)                          # PTFE mask (below)
    # LS expansion bag in the oil, linked to the target through the separator
    # corner metal bellows (x = +-138, behind the section plane): top pair and bottom pair, drawn as outlines
    for zc in (318, 42):
        y0b, y1b = s * 1045, s * 1340
        xa, xb = min(X(y0b), X(y1b)), max(X(y0b), X(y1b))
        p.rect(min(X(s * 1000), X(s * 1045)), Y(zc + 9), 4.5, 18 * S1, '#d9cdea', CALC, 0.1)
        n_ = 16
        for k in range(n_):
            x0_ = xa + (xb - xa) * k / n_; x1_ = xa + (xb - xa) * (k + 0.5) / n_; x2_ = xa + (xb - xa) * (k + 1) / n_
            p.add(f'<polyline points="{x0_:.2f},{Y(zc+40):.2f} {x1_:.2f},{Y(zc+31):.2f} {x2_:.2f},{Y(zc+40):.2f}" fill="none" stroke="{CALC}" stroke-width="0.18"/>')
            p.add(f'<polyline points="{x0_:.2f},{Y(zc-40):.2f} {x1_:.2f},{Y(zc-31):.2f} {x2_:.2f},{Y(zc-40):.2f}" fill="none" stroke="{CALC}" stroke-width="0.18"/>')
        p.line(xa, Y(zc + 40), xa, Y(zc - 40), 0.25, CALC); p.line(xb, Y(zc + 40), xb, Y(zc - 40), 0.25, CALC)
    # PMT immersed in oil
    apex = 1040 if s > 0 else -1040
    pts = [(X(apex + s * (96.7 - z)), Y(180 + rho(z))) for z in [96.7 - 1.0 * i for i in range(0, 239)]]
    pts += [(X(apex + s * (96.7 - z)), Y(180 - rho(z))) for z in [-142 + 1.0 * i for i in range(0, 239)]]
    p.poly(pts, PMTF, DK, 0.15)
    b0 = apex + s * (96.7 + 142)
    p.rect(min(X(b0), X(b0 + s * 58)), Y(220), 58 * S1, 40 * S1, '#333', DK, 0.15)
    # window clamp ring (fixed; its bore guides the cartridge front)
    for sz in (1, -1):
        p.rect(min(X(s * 1030), X(s * 1038)), min(Y(180 + sz * 145), Y(180 + sz * 175)), 8 * S1, 30 * S1, SUSF, DK, 0.15)
    # PMT cartridge frame: rods from the hatch, front guide ring, equator ring, rear plate
    FR = '#c98a2e'; yeq = apex + s * 96.7; yb = apex + s * (96.7 + 200)
    for sz in (1, -1):
        p.line(X(s * 1034), Y(180 + sz * 95), X(s * 1410), Y(180 + sz * 95), 0.45, FR)
        for (ya_, yb_, r0, r1) in ((s * 1034, s * 1046, 136, 144), (yeq - 7, yeq + 7, 131, 139), (yb + s * 4, yb + s * 9, 22, 139)):
            p.rect(min(X(ya_), X(yb_)), min(Y(180 + sz * r0), Y(180 + sz * r1)), abs(yb_ - ya_) * S1, (r1 - r0) * S1, FR, DK, 0.1)
    # welded end plate + round PMT hatch + oil ports
    ye = 1400 if s > 0 else -1410
    p.rect(X(ye), Y(360), 10 * S1, 360 * S1, SUSF, DK, 0.2)
    p.rect(X(1410) if s > 0 else X(-1418), Y(352), 8 * S1, 344 * S1, '#9aa1ab', DK, 0.2)
    for z in (25, 335):
        p.line(X(s * 1410), Y(z), X(s * 1450), Y(z), 0.6, PORTC)
# oil vent cap on the top oil port (both ends)
for s in (1, -1):
    p.rect(min(X(s * 1445), X(s * 1475)), Y(335) - 1.6, 3.0, 3.2, '#dfe6f2', DK, 0.15)
# lids: target lid (bolted) and separate chamber lids; gaps at the bulkheads
for yy in (-1005, 1005): p.rect(X(yy) - 0.35, Y(362) - 0.2, 0.7, 2 * S1 + 0.4, 'white', 'none', 0)
for k in range(20): p.line(X(-950 + 100 * k), Y(362) - 0.9, X(-950 + 100 * k), Y(360), 0.25, DK)
# LS fill plugs on the target lid
for yy in (-900, 900): p.rect(X(yy) - 1.4, Y(362) - 0.6, 2.8, 0.6, '#333', DK, 0.1)
p.text(X(0), Y(180) + 1, 'Gd-LS 타깃 (모듈당 약 245 L)', 3.4, 'middle', color='#1f4e8c')
p.text(X(1210), Y(15), '미네랄 오일', 2.4, 'middle', color='#8a6d00')
p.text(X(-1210), Y(15), '미네랄 오일', 2.4, 'middle', color='#8a6d00')
# callouts
p.callout(X(-1300), 47, X(-1250), Y(361), '챔버 뚜껑 (타깃 뚜껑과 분리)', anchor='start')
p.callout(X(-200), 61, X(-100), Y(362.5), '타깃 뚜껑: 볼트 체결, 씰은 타깃 둘레만 (LS↔오일 경계를 지나지 않음)', anchor='start')
p.callout(X(-1100), 54, X(-900), Y(362.5), 'LS 충전/벤트 플러그 (뚜껑, 볼트 머리 높이 이하): 쌓기 전 1회', anchor='start')
p.callout(X(-750), 128, X(-300), Y(2.5), 'PTFE 반사판: Gd-LS 모든 면, SUS에 밀착, 기계적 고정', anchor='start')
p.callout(X(200), 47, X(1005), Y(340), '용접 SUS 격벽 (타깃 ↔ 오일 챔버, 관통은 벨로즈 목관 용접부만)', anchor='start')
p.callout(X(450), 128, X(1020), Y(80), '원형 아크릴 창 (구멍 없음, 이중 O-ring) + 고정 링', anchor='start')
p.callout(X(750), 54, X(1300), Y(352), 'N₂ 공간 약 30 mm + 통기 캡 (오일 면 ±10 mm)', anchor='start')
p.callout(X(200), 134, X(1270), Y(275), 'PMT 카트리지: 해치 + 프레임 + 10" PMT 일체, 통째로 삽입 (PMT와 창 사이 오일 틈, 접촉 없음)', anchor='start')
p.callout(X(-1350), 128, X(-1414), Y(250), '용접 끝판 + 카트리지 해치 (O-ring)', anchor='start')
p.callout(X(-800), 134, X(-1440), Y(25), '오일 충전(위, 통기 캡: 건조제·넘침 방지)·배수(아래), 케이블 관통: 끝면', anchor='start')
p.callout(X(-1400), 61, X(-1200), Y(330), 'LS 보상 벨로즈: 오일 챔버 네 모서리, 저강성 금속 벨로즈 4개/끝 (안 LS · 밖 오일, 격벽에 용접)', anchor='start', color=CALC)
# dimensions
p.dim_h(X(-1000), X(1000), 118, '2,000  (Gd-LS 타깃, 격벽 사이)', ext=Y(0) + 0.5)
p.dim_h(X(1010), X(1410), 118, '약 400 (PMT+베이스에 맞춤)', 2.4, ext=Y(0) + 0.5)
p.dim_h(X(-1410), X(-1010), 118, '약 400', 2.4, ext=Y(0) + 0.5)
p.dim_h(X(-1410), X(1410), 124, '전체 약 2,800 (제작사 확정)', ext=None)
p.dim_v(X(-1410) - 5, Y(360), Y(0), '360 (안쪽)', 2.6, ext=X(-1410) - 0.5)

# ---------------- cross-section A-A 1:5
S2 = 0.2; CX = 357.0; YB2 = 126.0
def XA(x): return CX + x * S2
def YA(z): return YB2 - z * S2
p.text(318, 40, '② A–A 단면, 타깃 (1:5)', 3.6, weight='bold')
p.rect(XA(-182), YA(362), 364 * S2, 364 * S2, SUSF, DK, 0.35)
p.rect(XA(-180), YA(360), 360 * S2, 360 * S2, LSF, DK, 0.15)
p.rect(XA(-180), YA(5), 360 * S2, 5 * S2, PTF, LG, 0.12); p.rect(XA(-160), YA(360), 320 * S2, 5 * S2, PTF, LG, 0.12)
for sx in (1, -1):
    p.rect(XA(160) if sx > 0 else XA(-180), YA(360), 20 * S2, 2 * S2, SUSF, DK, 0.15)        # inward ledge
    p.line(XA(sx * 170), YA(364), XA(sx * 170), YA(357), 0.35, DK)                           # bolt
    p.line(XA(160) if sx > 0 else XA(-180), YA(360), XA(180) if sx > 0 else XA(-160), YA(360), 0.25, '#000')
p.rect(XA(-180), YA(358), 5 * S2, 353 * S2, PTF, LG, 0.12); p.rect(XA(175), YA(358), 5 * S2, 353 * S2, PTF, LG, 0.12)
p.dim_h(XA(-180), XA(180), YA(362) - 4, '360 (안쪽)', 2.6, ext=YA(362) - 0.5)
p.callout(XA(60), YA(300), XA(170), YA(361), '안쪽 턱 + 볼트 (뚜껑 체결)', 2.4, 'end')
p.dim_v(XA(182) + 5, YA(360), YA(0), '360 (안쪽)', 2.6, ext=XA(182) + 0.5, side=1)
p.text(CX, YA(180), 'Gd-LS', 3.0, 'middle', color='#1f4e8c')
p.callout(XA(-120), YA(-20), XA(-178), YA(60), 'PTFE (두께: 제작사, 얇을수록 유리)', 2.4)
p.callout(XA(-120), YA(-38), XA(-181), YA(-1.5), 'SUS 벽 (두께: 제작사)', 2.4)
p.text(320, YA(-62), '뚜껑 체결용 절곡은 안쪽으로 (또는 최소) → 4×4로 붙여 쌓음', 2.6, color=RED)

# ---------------- end face 1:5 (end B, seen from outside: screen right = -x)
YB3 = 245.0
def XE(x): return CX - x * S2
def YE(z): return YB3 - z * S2
p.text(318, 160, '③ 끝면, 바깥에서 (1:5) · 양 끝 동일', 3.6, weight='bold')
p.rect(XE(182), YE(362), 364 * S2, 364 * S2, SUSF, DK, 0.35)
p.circle(CX, YE(180), 172 * S2, '#9aa1ab', DK, 0.25)
p.circle(CX, YE(180), 127 * S2, 'none', DK, 0.15, '0.8,0.5')
p.circle(CX, YE(180), 1.6, '#333', DK, 0.1)
for k in range(12):
    a = math.radians(15 + 30 * k); p.circle(CX + 164 * S2 * math.cos(a), YE(180) + 164 * S2 * math.sin(a), 0.4, '#555', 'none', 0)
for sx in (1, -1):
    for sz in (1, -1):
        p.circle(XE(sx * 138), YE(180 + sz * 138), 40 * S2, 'none', CALC, 0.2, '0.8,0.5')
for (x, z, lab, col) in ((-155, 335, 'O', PORTC), (155, 25, 'D', PORTC)):
    p.circle(XE(x), YE(z), 1.3, col, DK, 0.1)
    p.text(XE(x) + (2.2 if x < 0 else -2.2), YE(z) + 1.0, lab, 2.4, 'start' if x < 0 else 'end', 'bold')
p.text(CX, YE(-14), 'O 오일 충전 + 통기 캡 · D 오일 배수 · 중앙: PMT 케이블 · 보라 점선: 안쪽 모서리 벨로즈', 2.3, 'middle', color=GR)
p.text(CX, YE(-30), '끝판은 용접, 원형 해치(점선: 10" PMT)만 탈착. 포트 위치·규격은 예시', 2.3, 'middle', color=GR)

# ---------------- exploded iso (also used for the stand-alone exploded-view PDF)
EXPL = [((850, 190), (1000, 70), '타깃 뚜껑 (볼트 체결)'), ((1210, 285), (1380, 150), 'LS 충전/벤트 플러그'),
        ((330, 265), (120, 170), '챔버 뚜껑 (분리)'), ((1350, 540), (1560, 420), '챔버 뚜껑 (분리)'),
        ((600, 290), (60, 330), 'PTFE (뚜껑 쪽)'), ((800, 700), (600, 1050), 'SUS U채널 (안쪽 PTFE)'),
        ((1262, 690), (950, 1110), 'SUS 격벽 + 아크릴 창'),
        ((1640, 840), (1430, 1160), 'PMT 카트리지: 해치 + 프레임 + PMT 일체'), ((1395, 930), (1100, 1200), '오일 포트'), ((1370, 690), (1600, 600), 'LS 보상 벨로즈 4개/끝 (모서리)'), ((1520, 708), (1640, 690), '통기 캡 (오일)'),
        ((1890, 920), (1790, 1215), '해치 (O-ring)')]
def exploded(sh, IX, IY, IW, size):
    IH = IW * 1500 / 2400
    sh.image('concept_exploded.png', IX, IY, IW, IH)
    f = IW / 2000.0  # displayed-image px (2000 wide) -> mm
    for (u, v), (tu, tv), t in EXPL:
        sh.callout(IX + tu * f, IY + tv * f, IX + u * f, IY + v * f, t, size)
p.text(14, 146, '④ 분해 투시도', 3.6, weight='bold')
exploded(p, 30.0, 150.0, 215.0, 2.8)

# ====================================================================== page 2: requirements
q = Sheet(); q.frame('10MD 모듈 요구사항', 2)
q.image('concept_stack.png', 290, 34, 118, 92)
q.text(349, 126, '16개 모듈을 4×4로 붙여 쌓음 (컨테이너 수송)', 2.6, 'middle', color=GR)

def block(sh, x, y, title, items, w=280, size=3.0, color=DK):
    sh.text(x, y, title, 3.8, weight='bold', color=color)
    y += 6
    for num, head, body in items:
        sh.text(x, y, f'{num}', size, weight='bold')
        sh.text(x + 6, y, head, size, weight='bold')
        y += size * 1.35
        for line in body:
            sh.text(x + 6, y, line, size * 0.92, color='#333'); y += size * 1.25
        y += 1.2
    return y

A = [
    ('A1', '수량과 구성', ['최종 16개 (예비 협의). 1개씩 순차 제작해 늘려 가므로 모듈 하나만으로도 운용·운송 가능할 것.',
                         '모듈마다 독립된 밀봉 SUS 용기, 모듈끼리 액체를 공유하지 않음. 모듈 바깥에 따로 붙는 장치 없음.']),
    ('A2', '타깃 크기', ['Gd-LS 구역 안쪽 단면 360 × 360 mm (SUS 안쪽 기준), 길이 2,000 mm (양 끝 격벽 사이).']),
    ('A3', '쌓기', ['16개를 4×4로 맞대어 쌓으므로 외곽 단면은 가능한 작게 (목표 약 370 × 370 이하). 뚜껑 체결용 절곡은',
                   '안쪽(턱)으로 하거나 바깥 돌출을 최소화 (돌출 시 폭 명시). 쌓기 하중이 뚜껑판이 아닌 측벽으로 전달될 것.']),
    ('A4', '셀 사이 물질 최소화', ['모듈 사이의 SUS 벽 + PTFE 두께가 검출 효율을 직접 낮춤 (PTFE 1 mm당 약 2.5 % 손실).',
                                  'PTFE 판과 SUS 사이에 틈·액체층이 없을 것 (판 뒤 LS층은 효율 약 10 % 손실).']),
    ('A5', 'PTFE 반사판', ['Gd-LS가 닿는 모든 면 (바닥·측면·뚜껑·끝면)에 PTFE 판. 끝면은 PMT 빛 구멍 (Ø 약 250) 만 비움.',
                          '볼트 등 기계적 고정 (접착제 금지). 벽을 관통하는 볼트 구멍은 피할 것 (예: 스터드 용접).']),
    ('A6', '끝 구조 (오일 챔버)', ['타깃과 PMT 챔버 사이는 관에 용접한 SUS 격벽. 아크릴은 격벽의 PMT 창에만 O-ring으로 장착 (아크릴 관통 금지).',
                      '아크릴 고정: SUS 고정 링 + 완충 패드로 고르게 누르고 금속 스톱으로 과압축 방지, 응력 제거, 열팽창 여유, 진동 시 덜컹거림 없음.',
                      '두 액체 사이 씰은 아크릴 창 씰 하나뿐: 이중 O-ring + 사이 누설 확인 포트. 챔버는 미네랄 오일 + 위쪽 N₂ 공간.',
                      '10" PMT (Hamamatsu R7081) 끝마다 1개, 오일에 잠김 (베이스 오일 호환). 끝판은 용접, 원형 해치만 탈착.',
                      'PMT는 해치에 붙은 프레임에 고정한 "카트리지"로 통째로 넣고 뺀다. 앞쪽은 창 고정 링 안쪽에 끼워 지지 (외팔보 금지).',
                      'PMT 면과 아크릴 창 사이는 오일 틈 (접촉·예압 불필요). PMT 자기 차폐 (뮤메탈 등)는 카트리지에 포함.',
                      '오일 아래의 탈착 씰은 해치 하나뿐일 것. 운송 진동을 포함해 오일 누설 없을 것.',
                      '뚜껑은 타깃용과 PMT 챔버용으로 분리. 타깃 뚜껑의 씰은 타깃 둘레만 돌고 LS↔오일 경계를 지나지 않을 것.']),
    ('A7', '서비스', ['Gd-LS: 타깃 뚜껑에 충전/벤트 플러그 2개. 높이는 뚜껑 볼트 머리 이하, 운송 진동에 풀리지 않을 것 (기계적 잠금),',
                     '누설·공기 유입 없을 것 (이중 밀봉 권장). 쌓기 전 1회 충전 후 밀봉 (용접 밀봉 금지). LS는 기체와 닿지 않음.',
                     'Gd-LS는 밀봉 (기체층 없음). 열팽창 (LS 온도 ±10 K, 모듈당 약 4.3 L 변화)은 모듈마다 자체 완결된 보상기가 받는다:',
                     '모듈 외곽 안 (예: 오일 챔버 안), LS 쪽은 금속 (고무 불가), 씰 없이 용접, LS 0 ~ +5 kPa, 전체 행정에서 압력 변화 4 kPa 이하.',
                     '참고안: 오일 챔버 네 모서리에 저강성 금속 벨로즈 (지름 약 80, 개당 약 0.1 N/mm 이하) 4개/끝, 안 LS · 밖 오일, 목관을 격벽에 용접.',
                     '충전 순서: 오일 챔버가 빈 상태에서 LS 먼저 → 벨로즈를 충전 온도에 맞는 행정 위치로 잡고 공기빼기 → 약간 가압해 막음 → 오일.',
                     '오일 챔버: 위쪽 N₂ 공간 (약 30 mm) + 오일 충전 포트의 수동 통기 캡 (건조제, 넘침 방지). 배수 포트, PMT 케이블 관통.',
                     '모듈에 교정용 관통부 없음 (외부 선원으로 교정).']),
    ('A8', '접액 재질', ['Gd-LS 쪽: SUS304/316L, PTFE, PMMA. 오일 쪽: 미네랄 오일 호환 재질.',
                      '개스킷·씰 포함 모든 접액 재질은 Gd-LS (LAB 기반)·미네랄 오일과 장기 호환일 것 (선정은 제작사, 재질명 제출).']),
    ('A9', '운송 조건', ['LS와 오일을 채운 상태로 트럭 + 컨테이너 수송 (컨테이너 온도 제어). 노면 진동, 제동 약 0.8 g (길이 방향),',
                        '수직 충격 약 2 g 에서 누설·변형 없을 것.']),
]
y = block(q, 14, 40, 'A. 고정 조건 (변경 시 협의)', A, size=3.5, color='#1f4e8c')

B = [
    ('B1', '구조', ['SUS 두께, 뚜껑 체결 (볼트 간격, 개스킷, 절곡 형상), 챔버 뚜껑 방식, 용접 방법·순서, 쌓기 프레임·운송 고정.']),
    ('B2', 'PTFE', ['두께 (참고: 3–5 mm, 얇을수록 유리), 분할·이음, 고정 간격, 열팽창 대응.']),
    ('B3', '끝 구조', ['아크릴 두께와 씰, 해치 씰 구조, 카트리지 프레임 구조·가이드·PMT 고정,',
                     '챔버 길이 (PMT+베이스 실측 기준), N₂ 공간 크기.']),
    ('B4', '서비스', ['플러그·포트 위치와 규격, LS 보상기 형식·개수·크기·가이드 (표준품 권장), 통기 캡 형식, N₂ 공간 크기.']),
]
y2 = block(q, 14, y + 4, 'B. 제작사 결정 (제안 요청)', B, size=3.5, color='#7a4b00')

C = [
    ('C1', '시험', ['타깃 (벨로즈 포함)·오일 챔버 각각 He 누설 시험 (격벽 O-ring 사이 포트 포함),', '벨로즈 행정·압력 확인, 해치 씰 압력 시험.']),
    ('C2', '청결', ['탈지·세척 후 밀봉 출하 (LS 오염 방지). PTFE·아크릴 표면 손상 없을 것.']),
    ('C3', '제출물', ['제작 도면, 모듈 무게 (참고: LS·오일 충전 시 약 450 kg), 재질 성적서, 시험 결과.']),
]
block(q, 290, 140, 'C. 검수·제출', C, color='#2e6b2e', size=3.0)
q.text(290, 200, '참고 값', 3.8, weight='bold')
for i, t in enumerate(['Gd-LS 약 245 L/모듈, 밀도 0.86 g/cm³', 'LS 열팽창 약 0.2 L/K/모듈', 'LS 부피 변화 약 4.3 L/모듈 (20 K 범위) → 끝마다 ±1.1 L', '  → 지름 80 벨로즈 4개/끝이면 행정 약 ±7 cm', '미네랄 오일 약 42 L/챔버 (약 36 kg), 팽창 약 0.03 L/K',
                       '제동 시 격벽·창 압력차 약 15 kPa (0.8 g × 2 m)', '목표 반사율: PTFE, LS 속 0.95 수준']):
    q.text(290, 207 + i * 4.8, '· ' + t, 3.0, color='#333')

# ====================================================================== stand-alone exploded view
e = Sheet()
e.rect(8, 8, 404, 281, 'none', DK, 0.5)
e.text(14, 20, '10MD 모듈 분해 투시도', 6.0, weight='bold')
e.text(14, 27, '뚜껑 3장 (타깃 1 + 챔버 2)을 들어 올리고, B 끝의 PMT 카트리지를 빼낸 모습. A 끝도 같은 구조. 세부는 제작사 결정.', 3.0, color=GR)
e.text(410, 20, '개념 Rev.6 · 2026-11-20', 2.8, 'end', color=GR)
exploded(e, 20.0, 40.0, 380.0, 4.2)

for name, sh in (('concept_p1', p), ('concept_p2', q), ('exploded_view', e)):
    with open(os.path.join(OUT, name + '.svg'), 'w') as fh: fh.write(sh.svg())
    subprocess.run(['rsvg-convert', '-f', 'png', '-d', '150', '-p', '150', '-o', os.path.join(OUT, name + '.png'), os.path.join(OUT, name + '.svg')], check=True)
subprocess.run(['rsvg-convert', '-f', 'pdf', '-o', os.path.join(OUT, '10md_concept_sheet.pdf'),
                os.path.join(OUT, 'concept_p1.svg'), os.path.join(OUT, 'concept_p2.svg')], check=True)
subprocess.run(['rsvg-convert', '-f', 'pdf', '-o', os.path.join(OUT, '10md_exploded_view.pdf'), os.path.join(OUT, 'exploded_view.svg')], check=True)
print('wrote', OUT)
