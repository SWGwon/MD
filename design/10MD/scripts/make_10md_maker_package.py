#!/usr/bin/env python3
"""10MD module: manufacturer package (Korean) = DXF drawing (CADian/AutoCAD, R12, mm 1:1) + 5-page A3 PDF.
   python3 make_10md_maker_package.py OUT_DIR [IMG_DIR]
IMG_DIR holds concept_exploded.png and concept_stack.png from build_10md_concept.py
(default: design/10MD/results/20261118_10md_concept).
One geometry definition per view feeds both outputs, so the DXF and the PDF cannot disagree.
Content follows /home/sgwon/MD/design/10MD/10MD_SPEC.md (Rev.6). Part numbers 1-16 are shared by all pages and the DXF.
"""
import math, os, shutil, subprocess, sys

OUT = sys.argv[1]
IMG = sys.argv[2] if len(sys.argv) > 2 else '/home/sgwon/MD/design/10MD/results/20261118_10md_concept'
BUILD = os.path.join(OUT, '_build')          # intermediates (SVG/PNG pages, images); OUT keeps only the deliverables
os.makedirs(BUILD, exist_ok=True)
for f in ('concept_exploded.png', 'concept_stack.png'):
    shutil.copy(os.path.join(IMG, f), os.path.join(BUILD, f))

DOC_NO, DOC_REV, DOC_DATE = '10MD-C-001', 'v1.0', '2026-11-20'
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

ZC = 180.0
# ================================================================== view 1: longitudinal section x = 0 (u = axis, v = height)
def long_section():
    V = View('long')
    V.region([(-995, 5), (995, 5), (995, 55), (1010, 55), (1010, 305), (995, 305), (995, 355), (-995, 355), (-995, 305),
              (-1010, 305), (-1010, 55), (-995, 55)], 'LS')
    for s in (1, -1):
        u0, u1 = sorted((s * 1010, s * 1400))
        V.region([(u0, 0), (u1, 0), (u1, 330), (u0, 330)], 'OIL')
    V.rect(-1410, 1410, -2, 0, 'SUS')                                              # 1 bottom of U channel
    V.rect(-1004, 1004, 360, 362, 'SUS')                                           # 2 target lid
    for s in (1, -1):
        u0, u1 = sorted((s * 1006, s * 1410)); V.rect(u0, u1, 360, 362, 'SUS')    # 3 chamber lids
        u0, u1 = sorted((s * 1400, s * 1410)); V.rect(u0, u1, 0, 360, 'SUS')      # 9 end plate
        u0, u1 = sorted((s * 1000, s * 1010))
        V.rect(u0, u1, 0, 40, 'SUS'); V.rect(u0, u1, 320, 360, 'SUS')             # 6 bulkhead (window Ø280)
        u0, u1 = sorted((s * 995, s * 1000))
        V.rect(u0, u1, 5, 55, 'PTFE'); V.rect(u0, u1, 305, 355, 'PTFE')           # 5 PTFE end plate (aperture Ø250)
        u0, u1 = sorted((s * 1010, s * 1030)); V.rect(u0, u1, 15, 345, 'ACRYLIC')   # 7 acrylic window Ø330
        u0, u1 = sorted((s * 1030, s * 1038))
        V.rect(u0, u1, 5, 35, 'SUS'); V.rect(u0, u1, 325, 355, 'SUS')              # 8 clamp ring
        for r in (150, 158):                                                       # double O-ring
            V.circle((s * 1010, ZC + r), 2.0, 'SEAL', True); V.circle((s * 1010, ZC - r), 2.0, 'SEAL', True)
        # 10 PMT cartridge
        apex = s * 1040
        pts = [(apex + s * (96.7 - z), ZC + rho(z)) for z in [96.7 - 1.0 * i for i in range(239)]]
        pts += [(apex + s * (96.7 - z), ZC - rho(z)) for z in [-142 + 1.0 * i for i in range(239)]]
        V.poly(pts, 'PMT')
        b0 = apex + s * 238.7
        u0, u1 = sorted((b0, b0 + s * 58)); V.rect(u0, u1, ZC - 40, ZC + 40, 'PMT')
        for sz in (1, -1):
            V.line((s * 1034, ZC + sz * 95), (s * 1410, ZC + sz * 95), 'FRAME')
            for (a_, b_, r0, r1) in ((1034, 1046, 136, 144), (1129.7, 1143.7, 131, 139), (1340.7, 1345.7, 22, 139)):
                u0, u1 = sorted((s * a_, s * b_))
                v0, v1 = sorted((ZC + sz * r0, ZC + sz * r1)); V.rect(u0, u1, v0, v1, 'FRAME')
        u0, u1 = sorted((s * 1410, s * 1418)); V.rect(u0, u1, 8, 352, 'SUS')       # hatch Ø344
        u0, u1 = sorted((s * 1418, s * 1440)); V.rect(u0, u1, ZC - 9, ZC + 9, 'PORT')   # 15 cable feedthrough
        # 11 corner bellows (x = ±138, behind the section): hidden outlines
        for zc in (318, 42):
            u0, u1 = sorted((s * 1045, s * 1340)); V.poly([(u0, zc - 40), (u1, zc - 40), (u1, zc + 40), (u0, zc + 40)], 'BELLOWS', True, False)
            u0, u1 = sorted((s * 1000, s * 1045)); V.poly([(u0, zc - 9), (u1, zc - 9), (u1, zc + 9), (u0, zc + 9)], 'BELLOWS', True, False)
        # 13 oil fill + vent cap (top), 14 oil drain (bottom)
        u0, u1 = sorted((s * 1410, s * 1450)); V.rect(u0, u1, 330, 340, 'PORT')
        u0, u1 = sorted((s * 1450, s * 1480)); V.rect(u0, u1, 322, 348, 'PORT')
        u0, u1 = sorted((s * 1410, s * 1450)); V.rect(u0, u1, 20, 30, 'PORT')
        u0, u1 = sorted((s * 890, s * 910)); V.rect(u0, u1, 362, 367, 'PORT')     # 12 LS fill/vent plug
    V.rect(-995, 995, 0, 5, 'PTFE'); V.rect(-995, 995, 355, 360, 'PTFE')          # 4 PTFE bottom / lid side
    V.line((-1460, ZC), (1460, ZC), 'CENTER')
    V.text((0, 240), 'Gd-LS (타깃, 모듈당 약 245 L)', 3.2, 'FLUID', 'C')
    for s in (1, -1):
        V.text((s * 1300, 345), 'N₂ 공간', 1.8, 'FLUID', 'C')
        V.text((s * 1210, 12), '미네랄 오일', 2.0, 'FLUID', 'C')
    V.dimh(-1000, 1000, -170, '2000 (고정, 격벽 LS면 사이)', ref=0)
    V.dimh(1010, 1410, -170, '약 400 (참고)', ref=0)
    V.dimh(-1410, -1010, -170, '약 400 (참고)', ref=0)
    V.dimh(-1410, 1410, -260, '약 2820 (참고, 제작사 확정)')
    V.dimv(0, 360, -1520, '360 (고정, 안쪽)', ref=-1410)
    for n, t, p in ((1, (-700, -1), (-700, -95)), (4, (-300, 2.5), (-300, -95)), (12, (-900, 365), (-900, 470)),
                    (2, (-450, 361), (-450, 470)), (3, (-1200, 361), (-1200, 470)), (5, (997.5, 330), (870, 470)),
                    (6, (1005, 345), (990, 560)), (8, (1034, 340), (1120, 470)), (11, (1200, 358), (1240, 560)),
                    (9, (1405, 300), (1380, 470)), (13, (1465, 345), (1560, 470)), (7, (1020, 30), (930, -95)),
                    (10, (1250, 180), (1250, -95)), (14, (1430, 25), (1500, -95)), (15, (1430, 180), (1600, 180))):
        V.balloon(n, t, p)
    return V

# ================================================================== view 2: A-A section through the target (u = x, v = z)
def aa_section():
    V = View('aa')
    V.region([(-175, 5), (175, 5), (175, 353), (160, 353), (160, 355), (-160, 355), (-160, 353), (-175, 353)], 'LS')
    V.rect(-182, 182, -2, 0, 'SUS'); V.rect(-182, -180, 0, 360, 'SUS'); V.rect(180, 182, 0, 360, 'SUS')
    V.rect(-182, 182, 360, 362, 'SUS')                                             # 2 lid
    for s in (1, -1):
        u0, u1 = sorted((s * 160, s * 180)); V.rect(u0, u1, 358, 360, 'SUS')       # 16 inward ledge
        V.line((s * 170, 355), (s * 170, 366), 'SEAL')                              # bolt
        V.rect(s * 170 - 5, s * 170 + 5, 362, 366, 'SUS')
        u0, u1 = sorted((s * 175, s * 180)); V.rect(u0, u1, 5, 358, 'PTFE')        # 4 side PTFE
        u0, u1 = sorted((s * 160, s * 175)); V.rect(u0, u1, 353, 358, 'PTFE')      # PTFE under the ledge
    V.rect(-180, 180, 0, 5, 'PTFE'); V.rect(-160, 160, 355, 360, 'PTFE')
    V.line((0, -30), (0, 392), 'CENTER')
    V.text((0, 175), 'Gd-LS', 3.0, 'FLUID', 'C')
    V.dimh(-180, 180, 420, '360 (고정, 안쪽)', ref=362)
    V.dimv(0, 360, 235, '360 (고정, 안쪽)', ref=182)
    V.dimh(-182, 182, -70, '바깥 약 370 이하 (목표)', ref=-2)
    V.note((170, 359), (60, 300), '턱 폭 약 20 (참고)', 2.2, 'R')
    V.note((177.5, 120), (110, 60), 'PTFE 두께 = 제작사 (얇을수록 좋음)', 2.2, 'R')
    for n, t, p in ((1, (181, 300), (300, 300)), (2, (-60, 361), (-60, 470)), (4, (-177.5, 120), (-290, 120)),
                    (16, (-170, 359), (-290, 400))):
        V.balloon(n, t, p)
    return V

# ================================================================== view 3: end face from outside (end B; u = -x, v = z)
def end_face():
    V = View('end')
    V.rect(-182, 182, -2, 362, 'SUS')
    V.circle((0, ZC), 172, 'SUS', True)                                            # hatch (part of 10)
    for k in range(12):
        a = math.radians(15 + 30 * k); V.circle((164 * math.cos(a), ZC + 164 * math.sin(a)), 4, 'SEAL', True)
    V.circle((0, ZC), 12, 'PORT', True)                                            # 15
    V.circle((0, ZC), 127, 'HIDDEN')                                               # PMT behind
    for su in (1, -1):
        for sv in (1, -1): V.circle((su * 138, ZC + sv * 138), 40, 'BELLOWS')       # 11 (hidden)
    V.circle((155, 335), 7, 'PORT', True); V.circle((155, 335), 16, 'PORT')         # 13 (x = -155)
    V.circle((-155, 25), 7, 'PORT', True)                                          # 14 (x = +155)
    V.line((-210, ZC), (210, ZC), 'CENTER'); V.line((0, -30), (0, 390), 'CENTER')
    V.dimh(-182, 182, -70, '약 364 (참고)', ref=-2)
    V.note((0, ZC - 172), (-60, -40), '해치 지름 약 344 (참고)', 2.2, 'R')
    V.note((-90, ZC - 90), (-120, 420), 'PMT 지름 253 (R7081, 점선)', 2.2, 'R')
    for n, t, p in ((9, (-170, 330), (-290, 330)), (10, (60, 60), (60, -110)), (13, (155, 335), (290, 380)),
                    (14, (-155, 25), (-290, 25)), (15, (0, ZC + 12), (290, 230)), (11, (138, 42), (290, 60))):
        V.balloon(n, t, p)
    return V

# ================================================================== view 4: end detail (crop of view 1 around end B + seal details)
def end_detail():
    V0 = long_section(); V = View('detail')
    U0, U1, W0, W1 = 950.0, 1490.0, -20.0, 380.0
    def inside(p): return U0 <= p[0] <= U1 and W0 <= p[1] <= W1
    def clip(p, q):
        (x0, y0), (x1, y1) = p, q; t0, t1 = 0.0, 1.0; dx, dy = x1 - x0, y1 - y0
        for pp, qq in ((-dx, x0 - U0), (dx, U1 - x0), (-dy, y0 - W0), (dy, W1 - y0)):
            if pp == 0:
                if qq < 0: return None
                continue
            r = qq / pp
            if pp < 0: t0 = max(t0, r)
            else: t1 = min(t1, r)
            if t0 > t1: return None
        return (x0 + t0 * dx, y0 + t0 * dy), (x0 + t1 * dx, y0 + t1 * dy)
    for it in V0.items:
        k = it[0]
        if k in ('poly', 'region'):
            pts = it[1]
            if all(inside(p) for p in pts): V.items.append(it); continue
            if k == 'region':
                cl = [(min(max(x, U0), U1), min(max(y, W0), W1)) for x, y in pts]
                V.items.append(('region', cl, it[2])); continue
            n = len(pts); closed = it[3]
            for i in range(n if closed else n - 1):
                c = clip(pts[i], pts[(i + 1) % n])
                if c: V.items.append(('line', c[0], c[1], it[2]))
        elif k == 'line':
            c = clip(it[1], it[2])
            if c: V.items.append(('line', c[0], c[1], it[3]))
        elif k == 'circle' and inside(it[1]): V.items.append(it)
    V.text((1210, 12), '미네랄 오일', 2.4, 'FLUID', 'C'); V.text((975, 175), 'Gd-LS', 2.6, 'FLUID', 'C')
    V.text((1300, 345), 'N₂ 공간 (약 30 mm)', 2.2, 'FLUID', 'C')
    NOTES = [((1010, 338), '이중 O-ring + 사이 누설 확인 포트\n(두 액체 사이 유일한 씰)'),
             ((1034, 345), '창 고정 링: 완충 패드로 고르게 누름,\n금속 스톱으로 과압축 방지'),
             ((1020, 250), '아크릴 창: 구멍 없음, 응력 제거,\n반지름 방향 열팽창 여유 약 0.2 mm'),
             ((1200, 358), '모서리 벨로즈 (단면 뒤, 점선): 안 LS · 밖 오일,\n목관을 격벽에 용접 (씰 없음)'),
             ((1340, 318), '벨로즈 끝 캡: 공기빼기 마개 + 가이드\n(운송 진동 대비)'),
             ((1480, 335), '통기 캡: 건조제 + 넘침 방지 밸브 (오일 쪽만)'),
             ((1040, 180), 'PMT 면과 창 사이 오일 틈 약 10 mm\n(접촉·예압 없음)'),
             ((1040, 320), '카트리지 앞쪽 가이드 링이 고정 링 안쪽에\n끼워져 지지 (외팔보 금지)'),
             ((1440, 180), '케이블 관통: 오일 밀봉'),
             ((1414, 60), '해치: 오일 아래 유일한 탈착 씰 (O-ring)')]
    for k, (t, txt) in enumerate(NOTES):
        V.note(t, (1510, 385 - k * 42), txt, 2.6, 'L')
    for n, t, p in ((5, (997.5, 330), (965, 405)), (6, (1005, 50), (985, -55)), (7, (1020, 100), (1025, -55)),
                    (8, (1034, 20), (1065, -55)), (10, (1250, 180), (1250, -55)), (11, (1150, 300), (1150, -55)),
                    (9, (1405, 250), (1395, -55)), (13, (1465, 335), (1465, 405)), (14, (1430, 25), (1440, -55))):
        V.balloon(n, t, p)
    return V

VIEWS = {'long': long_section(), 'aa': aa_section(), 'end': end_face(), 'detail': end_detail()}

PARTS = [
    (1, 'SUS 본체 (U채널)', '바닥과 양 옆이 한 몸체. 바깥 돌출 없이 맞대어 쌓음'),
    (2, '타깃 뚜껑', '볼트 체결. 씰 루프는 타깃 둘레만 (LS↔오일 경계를 지나지 않음)'),
    (3, '챔버 뚜껑 (×2)', '타깃 뚜껑과 분리. 방식은 제작사'),
    (4, 'PTFE 반사판', 'LS가 닿는 바닥·옆·뚜껑 (턱 아랫면 포함). SUS에 밀착, 기계적 고정'),
    (5, 'PTFE 끝판 (×2)', '격벽의 LS 쪽 면. PMT 빛 구멍 지름 약 250만 비움'),
    (6, 'SUS 격벽 (×2)', '관에 용접. 타깃(LS)과 PMT 챔버(오일)를 나눔. 창 구멍'),
    (7, '아크릴 창 (×2)', '원형, 지름 약 330. 구멍 없음. 이중 O-ring으로 밀봉'),
    (8, '창 고정 링 (×2)', '아크릴을 고르게 누름 + PMT 카트리지 앞쪽 가이드'),
    (9, '끝판 (×2)', '관에 용접. 카트리지 해치 구멍'),
    (10, 'PMT 카트리지 (×2)', '해치 + 프레임 + 10" PMT (R7081) + 케이블, 통째로 넣고 뺌'),
    (11, 'LS 보상 벨로즈 (4개/끝)', '저강성 금속. 안 LS · 밖 오일. LS 열팽창을 받음'),
    (12, 'LS 충전/벤트 플러그 (×2)', '타깃 뚜껑. 쌓기 전 1회 사용 후 밀봉'),
    (13, '오일 충전 포트 + 통기 캡 (×2)', '끝면 위. 건조제 + 넘침 방지'),
    (14, '오일 배수 포트 (×2)', '끝면 아래. 평소 막음, PMT 교체 때 사용'),
    (15, '케이블 관통 (×2)', '해치 중앙. 오일 밀봉'),
    (16, '안쪽 턱 + 볼트', '뚜껑 체결용 절곡은 안쪽으로 (바깥 돌출 최소)'),
]

# ================================================================== SVG / PDF
def esc(t): return t.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
def tw(t, size): return max(sum(0.95 if ord(c) > 0x1100 else 0.55 for c in line) for line in t.split('\n')) * size

class Page:
    def __init__(s, title, no):
        s.e = []; s.no = no
        s.rect(8, 8, 404, 281, 'none', '#111', 0.5)
        s.text(14, 19, title, 6.0, weight='bold')
        s.rect(306, 10, 102, 19, 'none', '#111', 0.3)
        s.text(309, 15, f'10MD 검출기 모듈 개념도 · 도면 {DOC_NO}', 2.6)
        s.text(309, 20, f'{DOC_REV} · {DOC_DATE} · 단위 mm', 2.6)
        s.text(309, 25.5, f'{no}/5 쪽 · CAD 파일: 10MD_concept_v1.dxf (CADian/AutoCAD)', 2.2, color='#555')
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

def legend(P, x, y):
    items = [('#c9ced6', 'SUS'), ('#ffffff', 'PTFE 반사판'), ('#bfe6f6', '아크릴'), ('#d3e5f8', 'Gd-LS'), ('#fbf0c9', '미네랄 오일'),
             ('#555a61', 'PMT'), ('#d9a35a', '카트리지 프레임'), ('#9cc3f2', '포트·관통')]
    for i, (c, t) in enumerate(items):
        xx = x + (i % 4) * 26; yy = y + (i // 4) * 5
        P.rect(xx, yy - 2.4, 4, 2.8, c, '#555', 0.15); P.text(xx + 5, yy, t, 2.3)
    P.line(x + 104, y - 1, x + 110, y - 1, 0.3, '#7d4fb3', '1.0,0.6'); P.text(x + 111, y, '벨로즈 (단면 뒤)', 2.3)
    P.circle(x + 106, y + 4, 2.0, 'white', '#c0392b', 0.3); P.text(x + 106, y + 4.8, '1', 2.2, 'middle', 'bold', '#c0392b')
    P.text(x + 111, y + 5, '부품 번호 (1쪽 표)', 2.3)

# ---------------------------------------------------------------- page 1: overview
p1 = Page('10MD 검출기 모듈 개념도: 개요와 부품 번호', 1)
p1.text(14, 27, '목적: Gd-LS 액체섬광 검출기 모듈 1개의 구조 개념. 1개씩 순차 제작해 최종 16개를 4×4로 쌓아 컨테이너로 운송한다.', 3.0, color='#333')
p1.text(14, 32, '이 문서는 "무엇을 지켜야 하는가"만 정한다. 용접, 두께, 씰·개스킷 재질, 체결 상세는 제작사가 정해 제안한다.', 3.0, color='#333')
IX, IY, IW = 14.0, 40.0, 250.0; IH = IW * 1500 / 2400
p1.image('concept_exploded.png', IX, IY, IW, IH)
f = IW / 2000.0
for n, (tu, tv), (bu, bv) in ((2, (850, 215), (980, 95)), (12, (1210, 285), (1330, 175)), (3, (370, 268), (230, 190)), (3, (1350, 560), (1560, 470)),
                              (4, (700, 300), (560, 390)), (1, (800, 650), (640, 900)), (6, (1240, 715), (1060, 1050)), (7, (1275, 690), (1150, 1090)),
                              (11, (1370, 700), (1560, 620)), (13, (1522, 708), (1650, 690)), (9, (1440, 800), (1640, 790)), (14, (1395, 935), (1300, 1120)),
                              (10, (1690, 900), (1560, 1130)), (15, (1882, 962), (1930, 1120))):
    p1.balloon(n, IX + tu * f, IY + tv * f, IX + bu * f, IY + bv * f, 3.0)
p1.text(IX, IY + IH + 4, '분해 투시도: 뚜껑 3장을 들어 올리고 B 끝의 PMT 카트리지(10)를 빼낸 모습. A 끝도 같은 구조 (좌우 대칭).', 2.6, color='#444')
p1.text(IX, IY + IH + 9, '보이지 않는 부품: 5 PTFE 끝판, 8 창 고정 링, 16 안쪽 턱 → 2쪽 단면과 3쪽 상세 참조.', 2.6, color='#444')
tx, ty = 272.0, 42.0
p1.text(tx, ty, '부품 번호', 4.2, weight='bold')
for i, (n, name, fn) in enumerate(PARTS):
    yy = ty + 7 + i * 9.2
    p1.circle(tx + 2.6, yy - 1.0, 2.4, 'white', '#c0392b', 0.3); p1.text(tx + 2.6, yy - 0.1, str(n), 2.6, 'middle', 'bold', '#c0392b')
    p1.text(tx + 7, yy, name, 2.9, weight='bold'); p1.text(tx + 7, yy + 4.0, fn, 2.3, color='#333')
p1.image('concept_stack.png', 14, 222, 70, 54)
p1.text(88, 232, '쌓기와 운송', 3.4, weight='bold')
for i, t in enumerate(['· 최종 16개를 4×4로 맞대어 쌓는다 (모듈끼리 액체 공유 없음, 모듈마다 독립 밀봉).',
                       '· 1개씩 순차 제작·증설 → 모듈 하나만으로 운용·운송 가능, 모듈 바깥에 따로 붙는 장치 없음.',
                       '· LS와 오일을 채운 상태로 트럭 + 온도 제어 컨테이너로 운송. LS 온도 범위 ±10 K 가정.',
                       '· 표기: (고정) = 반드시 지킬 값 · (참고) = 예시·권장 · (제작사) = 제작사가 정해 알려 줄 값.']):
    p1.text(88, 239 + i * 6, t, 2.7, color='#222')

# ---------------------------------------------------------------- page 2: drawings
p2 = Page('도면: 길이방향 단면 · A–A 단면 · 끝면', 2)
p2.text(14, 38, '① 길이방향 단면 x = 0 (1:10). 양 끝 대칭, A 끝은 B 끝의 거울상.', 3.4, weight='bold')
draw_view(p2, VIEWS['long'], 30.0 + 1410 * 0.1 + 17, 112.0, 0.1)
p2.text(14, 165, '② A–A 단면, 타깃 부분 (1:5)', 3.4, weight='bold')
draw_view(p2, VIEWS['aa'], 105.0, 262.0, 0.2)
p2.text(214, 165, '③ 끝면, 바깥에서 본 B 끝 (1:5). 점선 = 안쪽 부품', 3.4, weight='bold')
draw_view(p2, VIEWS['end'], 300.0, 262.0, 0.2)
legend(p2, 150, 46)

# ---------------------------------------------------------------- page 3: end detail
p3 = Page('상세: PMT 챔버 쪽 끝 (B 끝, 1:2)', 3)
p3.text(14, 34, '길이방향 단면 x = 0의 B 끝 확대. 격벽(6) 왼쪽은 Gd-LS 타깃, 오른쪽은 미네랄 오일 PMT 챔버. A 끝도 같다.', 3.0, color='#333')
draw_view(p3, VIEWS['detail'], 16.0 - 950 * 0.5, 248.0, 0.5)
legend(p3, 16, 283)

# ---------------------------------------------------------------- page 4: requirements
p4 = Page('요구 조건: 고정 · 제작사 결정 · 금지', 4)
REQ = [
    ('전체', '1 · 16',
     ['최종 16개, 1개씩 순차 제작·증설. 모듈 하나만으로 운용·운송 가능, 바깥에 붙는 장치 없음. 모듈끼리 액체 공유 없음.',
      '4×4로 맞대어 쌓음: 외곽 약 370 × 370 이하 (목표). 쌓기 하중은 측벽이 받음 (뚜껑판 아님).',
      'LS·오일을 채운 상태로 운송: 제동 약 0.8 g (길이 방향), 수직 약 2 g에서 누설·변형·공기 유입 없음. LS 온도 범위 ±10 K.'],
     'SUS 두께, 용접 방법·순서, 쌓기 프레임·운송 고정.',
     '모듈끼리 액체 공유. 옆·위·아래로 바깥 플랜지 돌출 (불가피하면 폭을 명시해 협의).'),
    ('타깃 (Gd-LS)', '2 · 4 · 5 · 12 · 16',
     ['안쪽 단면 360 × 360 (SUS 안쪽), 길이 2000 (양 격벽 LS면 사이). Gd-LS는 기체층 없이 가득 채움.',
      'PTFE: LS가 닿는 모든 면 (바닥·옆·뚜껑·턱 아랫면·격벽 면). 격벽 면은 PMT 빛 구멍 지름 약 250만 비움.',
      'PTFE와 SUS 사이 틈·액체층 없음, 기계적 고정. 셀 사이 물질은 최소 (PTFE 1 mm당 검출 효율 약 2.5% 손실).',
      '타깃 뚜껑 씰 루프는 타깃 둘레만. LS 플러그 2개: 높이 ≤ 뚜껑 볼트 머리, 풀림 방지, 누설·공기 유입 없음, 쌓기 전 1회.'],
     'PTFE 두께 (참고 3–5 mm, 얇을수록 좋음)·분할·고정 간격·열팽창 대응, 뚜껑 볼트 간격·개스킷·턱 형상, 플러그 규격.',
     '접착제. 벽을 관통하는 볼트 구멍. LS를 채운 뒤 용접으로 밀봉. 타깃 진공 충전 (2 mm 벽 좌굴).'),
    ('격벽 · 아크릴 창', '6 · 7 · 8',
     ['격벽은 관에 용접. 아크릴은 원형 창 (지름 약 330, 두께 20 이상 참고)만, 오일 쪽 면에 장착.',
      'LS↔오일 사이 씰은 창 씰 하나: 이중 O-ring + 사이 누설 확인 포트. 격벽 관통은 벨로즈 목관 용접부만.',
      '창 고정: 고정 링 + 완충 패드 (고른 압력) + 금속 스톱 (과압축 방지). 아크릴 응력 제거, 반지름 열팽창 여유 약 0.2 mm.',
      '하중 최대 약 1 kN (LS 5 kPa + 제동 15 kPa). 운송 진동에 덜컹거림 없음.'],
     '아크릴 두께, O-ring 규격, 볼트 수, 누설 확인 포트 경로.',
     '아크릴에 구멍. 격벽에 씰(O-ring)로 막는 관통부.'),
    ('PMT 챔버 (오일)', '3 · 9 · 10 · 13 · 14 · 15',
     ['미네랄 오일을 채움. 10" PMT (Hamamatsu R7081) 끝마다 1개, 오일에 잠김 (베이스 오일 호환). 자기 차폐 (뮤메탈 등) 포함.',
      '끝판은 용접. 오일 아래의 탈착 씰은 해치 하나뿐. PMT는 카트리지 (해치 + 프레임 + PMT + 케이블)로 통째로 넣고 뺌.',
      '카트리지 앞쪽은 창 고정 링 안쪽 가이드로 지지 (외팔보 금지). PMT 면과 창 사이 오일 틈, 접촉·예압 없음.',
      'N₂ 공간 약 30 mm + 오일 충전 포트에 통기 캡 (건조제, 넘침 방지). 천장에 기체 갇힘 없음. 아래에 배수 포트.'],
     '챔버 길이 (PMT + 베이스 실측), 카트리지 프레임·가이드·PMT 고정, 해치 씰, 통기 캡 형식.',
     '끝판 전체를 볼트 뚜껑으로 (누유 취약). 챔버 윗면을 열어 PMT 교체 (쌓으면 접근 불가).'),
    ('LS 보상 벨로즈', '11',
     ['모듈 안 자체 완결. LS 쪽은 금속, 씰 없이 용접. ±10 K 전체에서 LS 압력 0 ~ +5 kPa (음압 없음).',
      '보상기 강성: 전체 행정에서 LS 압력 변화 4 kPa 이하. 운송 진동 대비 가이드·스톱, 끝 캡에 공기빼기 마개.',
      '참고안: 오일 챔버 네 모서리에 지름 약 80 저강성 금속 벨로즈 4개/끝, 행정 약 ±7 cm, 개당 약 0.1 N/mm 이하.'],
     '형식·개수·크기 (표준품 권장), 챔버 길이 연장 여부.',
     '고무 (바이톤 포함) 벨로즈: 오일 속 산소가 투과해 몇 달 안에 LS 열화. 모듈 바깥 보상 장치.'),
    ('재질', '전체',
     ['LS 접액: SUS304/316L, PTFE, PMMA (아크릴), 금속 벨로즈. 오일 접액: 미네랄 오일 호환.',
      '개스킷·씰 포함 모든 접액 재질은 Gd-LS (LAB 기반)·미네랄 오일과 장기 호환. 재질명 제출.'],
     '개스킷·씰 재질 선정.',
     'LS 쪽 고무 부품 (O-ring 등 씰 제외 시 협의).'),
]
y = 38.0
for title, nums, fixed, maker, ban in REQ:
    p4.rect(14, y - 4.2, 392, 5.6, '#eef2f8', 'none', 0)
    p4.text(16, y, title, 3.4, weight='bold'); p4.text(80, y, f'부품 {nums}', 2.6, color='#c0392b')
    y += 5.6
    p4.text(16, y, '고정', 2.6, weight='bold', color='#1f4e8c')
    for t in fixed: p4.text(30, y, t, 2.6); y += 4.1
    p4.text(16, y, '제작사', 2.6, weight='bold', color='#7a4b00'); p4.text(30, y, maker, 2.6); y += 4.1
    p4.text(16, y, '금지', 2.6, weight='bold', color='#c0392b'); p4.text(30, y, ban, 2.6); y += 6.0

# ---------------------------------------------------------------- page 5: operation, procedures, inspection
p5 = Page('작동 원리 · 충전과 교체 순서 · 검수 · 참고 값', 5)
p5.text(14, 38, 'LS 열팽창이 처리되는 길', 3.8, weight='bold')
bx, by = 14.0, 44.0
p5.rect(bx, by, 70, 38, '#d3e5f8', '#333', 0.6); p5.text(bx + 35, by + 20, 'Gd-LS 타깃', 3.2, 'middle', color='#1f4e8c')
p5.text(bx + 35, by + 25, '항상 꽉 참, 기체 없음', 2.4, 'middle', color='#1f4e8c')
p5.rect(bx + 70, by, 3, 38, '#c9ced6', '#333', 0.3)
p5.rect(bx + 73, by + 7, 60, 31, '#fbf0c9', 'none', 0); p5.rect(bx + 73, by, 60, 7, 'white', 'none', 0)
p5.line(bx + 73, by + 7, bx + 133, by + 7, 0.4, '#b08a1e'); p5.rect(bx + 73, by, 60, 38, 'none', '#333', 0.6)
p5.text(bx + 103, by + 5, 'N₂ 공간', 2.3, 'middle', color='#666'); p5.text(bx + 103, by + 35, '미네랄 오일', 2.4, 'middle', color='#8a6d00')
p5.rect(bx + 73, by + 10, 42, 8, '#e8dcf5', '#7d4fb3', 0.4, rx=2); p5.text(bx + 94, by + 15.4, '벨로즈 (안 LS)', 2.3, 'middle', color='#5b3a8a')
p5.line(bx + 66, by + 14, bx + 73, by + 14, 0.8, '#7d4fb3')
p5.line(bx + 128, by, bx + 128, by - 5, 0.8, '#333'); p5.text(bx + 130, by - 4, '통기 캡', 2.3)
for i, t in enumerate(['1. 더우면 LS가 늘어난다 (±10 K에서 모듈당 약 ±2 L).',
                       '2. 늘어난 LS는 격벽에 용접된 목관을 지나 벨로즈 안으로 → 벨로즈가 늘어난다.',
                       '3. 늘어난 벨로즈가 오일을 밀어 오일 면이 N₂ 공간에서 오른다 (약 ±10 mm).',
                       '4. 밀려난 기체는 통기 캡으로 나가 압력은 대기압 근처. LS 압력 = 대기압 + 벨로즈 스프링 (0 ~ +5 kPa).',
                       '5. 추우면 반대로 움직이고 타깃은 계속 꽉 찬다. LS는 기체·공기와 어디서도 닿지 않는다.']):
    p5.text(152, 48 + i * 6, t, 2.7)
p5.text(14, 98, 'LS 충전 순서 (모듈마다, 쌓기 전)', 3.8, weight='bold')
for i, t in enumerate(['1. PMT 카트리지를 빼고 오일 챔버가 빈 상태에서 LS를 먼저 채운다 (타깃 진공 충전 금지).',
                       '2. 각 벨로즈를 충전 온도에 맞는 행정 위치에 간격 블록으로 잡는다 (예: 운용 범위 중간 온도면 행정 중간).',
                       '3. 벨로즈 끝 캡의 공기빼기 마개로 공기를 뺀다. 타깃 최고점의 벤트 플러그로 공기를 뺀다.',
                       '4. 약간 가압 (0 ~ +5 kPa 안)한 상태로 LS 플러그를 막고 간격 블록을 뺀다.',
                       '5. 카트리지를 넣고 해치를 닫은 뒤 오일을 채운다 (N₂ 공간 약 30 mm 남김). 통기 캡 장착.']):
    p5.text(16, 105 + i * 5.6, t, 2.7)
p5.text(14, 138, 'PMT 교체 순서', 3.8, weight='bold')
p5.text(16, 145, '오일 배수 포트(14)로 오일을 뺀다 → 해치를 푼다 → 카트리지(10)를 통째로 빼서 PMT 교체 → 다시 넣고 해치 체결 → 오일 충전.', 2.7)
p5.text(16, 150.6, 'LS 쪽은 건드리지 않는다. 챔버 안에서 손으로 하는 작업이 없도록 카트리지를 설계할 것.', 2.7)
p5.text(14, 163, '검수와 제출', 3.8, weight='bold')
for i, t in enumerate(['· 타깃 (벨로즈 포함)과 오일 챔버 각각 He 누설 시험. 창 이중 O-ring 사이 포트 포함. 해치 씰 압력 시험.',
                       '· 벨로즈 행정과 LS 압력 확인 (0 ~ +5 kPa, 행정 전체 변화 4 kPa 이하). 치수 검사.',
                       '· 탈지·세척 후 밀봉 출하 (LS 오염 방지). PTFE·아크릴 표면 손상 없을 것.',
                       '· 제출: 제작 도면, 모듈 무게 (참고: LS·오일 충전 시 약 450 kg), 재질명·성적서, 벨로즈 사양, 시험 결과.',
                       '· 첫 모듈은 시제품: LS·오일을 채우고 온도를 바꿔 LS 압력, 벨로즈 행정, 오일 면, 벽 변형을 함께 측정.']):
    p5.text(16, 170 + i * 5.6, t, 2.7)
p5.text(220, 98, '참고 값', 3.8, weight='bold')
for i, t in enumerate(['Gd-LS 약 245 L/모듈, 밀도 0.86 g/cm³', 'LS 열팽창 약 0.2 L/K/모듈 → ±10 K에서 약 ±2.2 L',
                       '끝마다 ±1.1 L → 지름 80 벨로즈 4개면 행정 약 ±7 cm', '미네랄 오일 약 42 L/챔버 (약 36 kg)',
                       '제동 시 격벽·창 압력차 약 15 kPa (0.8 g × 2 m)', '목표 반사율: PTFE, LS 속 약 0.95',
                       '모듈 무게 (LS·오일 충전) 약 450 kg']):
    p5.text(222, 105 + i * 5.6, '· ' + t, 2.7)
p5.text(220, 150, '용어', 3.8, weight='bold')
for i, t in enumerate(['Gd-LS: 가돌리늄을 넣은 액체섬광체 (LAB 기반). 타깃 액체.', 'LAB: 선형 알킬벤젠 (LS의 용매).',
                       'PTFE: 테플론. 빛 반사판.', 'PMT: 광전자증배관. R7081 = 하마마쓰 10인치.',
                       '카트리지: 해치에 PMT와 프레임을 붙인 한 덩어리.', '격벽: 타깃과 PMT 챔버를 나누는 용접 SUS 판.',
                       '통기 캡: 건조제 + 넘침 방지 밸브가 든 숨구멍 마개.']):
    p5.text(222, 157 + i * 5.6, '· ' + t, 2.7)

pages = [p1, p2, p3, p4, p5]
svgs = []
for i, P in enumerate(pages, 1):
    fn = os.path.join(BUILD, f'page{i}.svg'); open(fn, 'w').write(P.svg()); svgs.append(fn)
    subprocess.run(['rsvg-convert', '-f', 'png', '-d', '150', '-p', '150', '-o', os.path.join(BUILD, f'page{i}.png'), fn], check=True)
subprocess.run(['rsvg-convert', '-f', 'pdf', '-o', os.path.join(OUT, '10MD_concept_v1.pdf')] + svgs, check=True)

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

D = DXF()
H = lambda paper: paper / PLOT
D.text((-1600, 900), '10MD 검출기 모듈 개념도 (제작 의뢰용)', H(6))
D.text((-1600, 820), f'도면 {DOC_NO}  {DOC_REV}  {DOC_DATE}   단위 mm, 형상 1:1 (문자 크기는 1:10 출력 기준)', H(3))
D.text((-1600, 770), '설명서 PDF: 10MD_concept_v1.pdf (부품 번호·요구 조건·충전 순서). 이 DXF와 같은 형상 정의에서 생성.', H(3))
D.text((-1600, 720), '레이어: SUS, PTFE, ACRYLIC, PMT, FRAME(카트리지), BELLOWS(점선, 단면 뒤), PORT, SEAL, HIDDEN, CENTER, DIM, TEXT, BALLOON, FLUID', H(2.5))
D.text((-1600, 650), '① 길이방향 단면 x = 0 (양 끝 대칭)', H(4))
dxf_view(D, VIEWS['long'], 0, 0)
D.text((2050, 650), '② A-A 단면 (타깃)', H(4)); dxf_view(D, VIEWS['aa'], 2400, 0)
D.text((3050, 650), '③ 끝면 (바깥에서, B 끝)', H(4)); dxf_view(D, VIEWS['end'], 3400, 0)
D.text((-1600, -420), '부품 번호', H(4))
for i, (n, name, fn) in enumerate(PARTS):
    yy = -500 - i * 70
    D.circle((-1570, yy + 10), H(2.4), 'BALLOON'); D.text((-1570, yy - 1), str(n), H(2.4), 'BALLOON', 'C')
    D.text((-1520, yy), f'{name}: {fn}', H(2.4))
D.text((1100, -420), '핵심 고정 조건 (전체 내용은 PDF 4쪽)', H(4))
for i, t in enumerate(['타깃 안쪽 360 x 360, 길이 2000 (격벽 LS면 사이). Gd-LS 기체층 없음.',
                       'PTFE: LS 닿는 모든 면, SUS에 밀착, 기계적 고정 (접착제 금지).',
                       '타깃 뚜껑 씰은 타깃 둘레만. 뚜껑 체결 절곡은 안쪽 (바깥 돌출 최소).',
                       '격벽 용접, 아크릴 원형 창 (구멍 금지), 이중 O-ring + 누설 확인 포트.',
                       'PMT 챔버: 미네랄 오일, 끝판 용접, 해치 카트리지로 PMT 통째 교체.',
                       'LS 보상: 모듈 안 금속 벨로즈, LS 0~+5 kPa, 행정 전체 변화 4 kPa 이하.',
                       '오일: N2 공간 약 30 mm + 통기 캡 (건조제, 넘침 방지).',
                       '운송: LS·오일 충전, 제동 0.8 g, 수직 2 g, LS 온도 %%p10 K.',
                       '금지: 고무 벨로즈 (LS 쪽), 타깃 진공 충전, 충전 후 용접 밀봉.']):
    D.text((1100, -500 - i * 70), '- ' + t, H(2.4))
D.write(os.path.join(OUT, '10MD_concept_v1.dxf'))
print('wrote', OUT)
