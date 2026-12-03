#!/usr/bin/env python3
"""10MD module: MINIMAL concept package for the manufacturer (user principle: only the essential concept;
SUS/PTFE/acrylic thickness, bolt positions, joining, seals, compensator type etc. are the manufacturer's design).
   python3 make_10md_maker_minimal.py OUT_DIR
Writes OUT/10MD_concept_min_v1.pdf (2 A3 pages) and OUT/10MD_concept_min_v1.dxf (R12, ANSI_949, mm 1:1).
Intermediates go to OUT/_build. Content follows /home/sgwon/MD/design/10MD/10MD_SPEC.md (Rev.6), reduced to fixed
conditions and prohibitions only. The 5-page package (make_10md_maker_package.py) is supplementary material.
"""
import math, os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from md10_drawing import View, Page, draw_view, DXF, dxf_view, rho, PLOT

OUT = sys.argv[1]; BUILD = os.path.join(OUT, '_build'); os.makedirs(BUILD, exist_ok=True)
DOC, REV, DATE, CAD = '10MD-C-002', '최소 개념 v1.0', '2026-11-23', '10MD_concept_min_v1.dxf'
ZC = 180.0

PARTS = [
    (1, 'SUS 본체 (관)', '바닥·옆·끝이 한 몸체인 밀봉 용기. 모듈마다 독립'),
    (2, '타깃 뚜껑', 'PMT 챔버 뚜껑과 분리'),
    (3, 'PMT 챔버 뚜껑 (×2)', '타깃 뚜껑과 분리'),
    (4, 'PTFE 반사판', 'Gd-LS가 닿는 모든 면, SUS에 밀착'),
    (5, '격벽 (×2)', '타깃(Gd-LS)과 PMT 챔버(오일)를 나누는 벽'),
    (6, '아크릴 창 (×2)', 'PMT 앞. 두 액체 사이 유일한 씰 부위'),
    (7, 'PMT 카트리지 (×2)', '해치 + 10" PMT, 통째로 넣고 뺌'),
    (8, 'LS 팽창 보상기', '모듈 안. 방식·위치·개수는 제작사'),
    (9, 'LS 충전/벤트 플러그', '타깃 뚜껑. 쌓기 전 1회'),
    (10, '오일 포트', '끝면. 충전·배수·통기'),
    (11, '끝판 (×2)', 'PMT 카트리지가 드나드는 구멍'),
]

# ---------------------------------------------------------------- views (schematic; only the fixed dimensions are given)
def long_section():
    V = View('long')
    V.region([(-1000, 0), (1000, 0), (1000, 360), (-1000, 360)], 'LS')
    for s in (1, -1):
        u0, u1 = sorted((s * 1010, s * 1400)); V.region([(u0, 0), (u1, 0), (u1, 360), (u0, 360)], 'OIL')
    V.rect(-1410, 1410, -4, 0, 'SUS')                                              # 1
    V.rect(-1004, 1004, 360, 364, 'SUS')                                           # 2
    for s in (1, -1):
        u0, u1 = sorted((s * 1006, s * 1410)); V.rect(u0, u1, 360, 364, 'SUS')    # 3
        u0, u1 = sorted((s * 1400, s * 1410)); V.rect(u0, u1, 0, 360, 'SUS')      # 11
        u0, u1 = sorted((s * 1000, s * 1010))
        V.rect(u0, u1, 0, 45, 'SUS'); V.rect(u0, u1, 315, 360, 'SUS')             # 5 with window opening
        V.rect(u0, u1, 45, 315, 'ACRYLIC')                                        # 6 (schematic)
        u0, u1 = sorted((s * 994, s * 1000))
        V.rect(u0, u1, 6, 55, 'PTFE'); V.rect(u0, u1, 305, 354, 'PTFE')
        apex = s * 1030                                                           # 7 PMT + hatch, one cartridge
        pts = [(apex + s * (96.7 - z), ZC + rho(z)) for z in [96.7 - 2.0 * i for i in range(120)]]
        pts += [(apex + s * (96.7 - z), ZC - rho(z)) for z in [-142 + 2.0 * i for i in range(120)]]
        V.poly(pts, 'PMT')
        b0 = apex + s * 238.7; u0, u1 = sorted((b0, b0 + s * 58)); V.rect(u0, u1, ZC - 40, ZC + 40, 'PMT')
        u0, u1 = sorted((s * 1410, s * 1418)); V.rect(u0, u1, 20, 340, 'SUS')
        for sz in (1, -1): V.line((s * 1040, ZC + sz * 140), (s * 1410, ZC + sz * 140), 'FRAME')
        u0, u1 = sorted((s * 1022, s * 1426))
        V.poly([(u0, 25), (u1, 25), (u1, 335), (u0, 335)], 'HIDDEN', True, False)  # cartridge envelope
        # 8 LS compensator: concept block in the oil chamber, linked to the target
        u0, u1 = sorted((s * 1120, s * 1330)); V.poly([(u0, 300), (u1, 300), (u1, 345), (u0, 345)], 'BELLOWS', True, False)
        u0, u1 = sorted((s * 1000, s * 1120)); V.line((u0 if s > 0 else u1, 330), (u1 if s > 0 else u0, 330), 'BELLOWS')
        # 10 oil ports
        for v in (330, 30):
            u0, u1 = sorted((s * 1410, s * 1450)); V.rect(u0, u1, v - 6, v + 6, 'PORT')
        u0, u1 = sorted((s * 890, s * 910)); V.rect(u0, u1, 364, 370, 'PORT')     # 9
    V.rect(-994, 994, 0, 6, 'PTFE'); V.rect(-994, 994, 354, 360, 'PTFE')          # 4
    V.line((-1460, ZC), (1460, ZC), 'CENTER')
    V.text((0, 240), 'Gd-LS (기체층 없이 가득)', 3.2, 'FLUID', 'C')
    for s in (1, -1): V.text((s * 1210, 12), '미네랄 오일', 2.2, 'FLUID', 'C')
    V.dimh(-1000, 1000, -150, '2000 (고정, 양 격벽 사이)', ref=0)
    V.dimh(1010, 1410, -150, 'PMT + 베이스에 맞춤 (제작사)', ref=0)
    V.dimv(0, 360, -1520, '360 (고정, 안쪽)', ref=-1410)
    for n, t, p in ((1, (-700, -2), (-700, -90)), (4, (-300, 3), (-300, -90)), (2, (-450, 362), (-450, 470)),
                    (3, (-1200, 362), (-1200, 470)), (9, (-900, 367), (-900, 470)), (5, (1005, 340), (960, 470)),
                    (6, (1005, 200), (1060, 470)), (8, (1225, 345), (1225, 470)), (11, (1405, 200), (1380, 470)),
                    (10, (1450, 330), (1530, 470)), (7, (1250, 180), (1250, -90))):
        V.balloon(n, t, p)
    return V

def aa_section():
    V = View('aa')
    V.region([(-174, 6), (174, 6), (174, 354), (-174, 354)], 'LS')
    V.rect(-184, 184, -4, 0, 'SUS'); V.rect(-184, -180, 0, 360, 'SUS'); V.rect(180, 184, 0, 360, 'SUS')
    V.rect(-184, 184, 361, 365, 'SUS')
    V.rect(-180, 180, 0, 6, 'PTFE'); V.rect(-180, 180, 354, 360, 'PTFE')
    for s in (1, -1):
        u0, u1 = sorted((s * 174, s * 180)); V.rect(u0, u1, 6, 354, 'PTFE')
    V.line((0, -30), (0, 392), 'CENTER')
    V.text((0, 175), 'Gd-LS', 3.0, 'FLUID', 'C')
    V.dimh(-180, 180, 430, '360 (고정, 안쪽)', ref=365)
    V.dimv(0, 360, 245, '360 (고정, 안쪽)', ref=184)
    V.note((-182, 40), (-150, -80), 'SUS·PTFE 두께, 뚜껑 체결 방식·위치 = 제작사', 2.3, 'L')
    for n, t, p in ((1, (182, 300), (300, 300)), (2, (-60, 363), (-60, 470)), (4, (-177, 120), (-300, 120))):
        V.balloon(n, t, p)
    return V

def end_face():
    V = View('end')
    V.rect(-184, 184, -4, 365, 'SUS')
    V.circle((0, ZC), 165, 'SUS', True)
    V.circle((0, ZC), 127, 'HIDDEN')
    V.circle((0, ZC), 12, 'PORT', True)
    V.circle((155, 330), 8, 'PORT', True); V.circle((-155, 30), 8, 'PORT', True)
    V.line((-210, ZC), (210, ZC), 'CENTER'); V.line((0, -30), (0, 392), 'CENTER')
    V.note((0, ZC + 12), (-60, 430), 'PMT 케이블 관통', 2.3, 'R')
    V.note((0, ZC - 127), (-60, -60), '점선: 10" PMT (R7081, 지름 253)', 2.3, 'R')
    for n, t, p in ((11, (-175, 300), (-300, 300)), (7, (60, 80), (300, 80)), (10, (155, 330), (300, 380)), (10, (-155, 30), (-300, 30))):
        V.balloon(n, t, p)
    return V

VIEWS = {'long': long_section(), 'aa': aa_section(), 'end': end_face()}

def legend(P, x, y):
    items = [('#c9ced6', 'SUS'), ('#ffffff', 'PTFE'), ('#bfe6f6', '아크릴'), ('#d3e5f8', 'Gd-LS'), ('#fbf0c9', '미네랄 오일'), ('#555a61', 'PMT')]
    for i, (c, t) in enumerate(items):
        P.rect(x + i * 22, y - 2.4, 4, 2.8, c, '#555', 0.15); P.text(x + i * 22 + 5, y, t, 2.3)
    P.line(x + 134, y - 1, x + 140, y - 1, 0.3, '#7d4fb3', '1.0,0.6'); P.text(x + 141, y, 'LS 보상기 (개념)', 2.3)
    P.line(x + 172, y - 1, x + 178, y - 1, 0.3, '#777777', '1.0,0.6'); P.text(x + 179, y, 'PMT 카트리지 범위', 2.3)

# ---------------------------------------------------------------- page 1: concept drawing
p1 = Page('10MD 검출기 모듈: 최소 개념도', 1, 2, DOC, REV, DATE, CAD)
p1.text(14, 27, '형상과 고정 치수만 정한다. 두께, 볼트·체결 위치, 용접, 씰, 보상기 방식, 포트 규격 등 실제 구현은 모두 제작사 설계에 맡긴다.', 3.0, color='#333')
p1.text(14, 40, '① 길이방향 단면 (개념, 비례 근사). 양 끝 대칭.', 3.4, weight='bold')
draw_view(p1, VIEWS['long'], 30.0 + 1410 * 0.1 + 17, 112.0, 0.1)
legend(p1, 150, 46)
p1.text(14, 168, '② 타깃 단면 (개념)', 3.4, weight='bold')
draw_view(p1, VIEWS['aa'], 100.0, 262.0, 0.2)
p1.text(170, 168, '③ 끝면, 바깥에서 (개념)', 3.4, weight='bold')
draw_view(p1, VIEWS['end'], 235.0, 262.0, 0.2)
tx, ty = 318.0, 172.0
p1.text(tx, ty, '부품', 3.6, weight='bold')
for i, (n, name, fn) in enumerate(PARTS):
    yy = ty + 6 + i * 9.4
    p1.circle(tx + 2.4, yy - 1.0, 2.2, 'white', '#c0392b', 0.3); p1.text(tx + 2.4, yy - 0.2, str(n), 2.4, 'middle', 'bold', '#c0392b')
    p1.text(tx + 6.5, yy, name, 2.7, weight='bold'); p1.text(tx + 6.5, yy + 3.8, fn, 2.2, color='#333')

# ---------------------------------------------------------------- page 2: requirements
p2 = Page('요구 조건', 2, 2, DOC, REV, DATE, CAD)
FIXED = [
    ('구성', ['최종 16개를 1개씩 순차 제작. 모듈마다 독립된 밀봉 용기로, 하나만으로도 운용·운송 가능. 모듈 바깥에 붙는 장치 없음.',
             '16개를 4×4로 맞대어 쌓는다: 옆·위·아래 바깥 돌출 최소, 쌓기 하중은 측벽이 받음.']),
    ('타깃', ['Gd-LS 구역 안쪽 360 × 360 mm, 길이 2000 mm (양 격벽 사이). Gd-LS는 기체층 없이 가득 채움.',
             '모듈 사이 물질 (벽 + 반사판)은 최소: 두꺼울수록 검출 효율이 떨어짐 (PTFE 1 mm당 약 2.5 %).']),
    ('반사판', ['Gd-LS가 닿는 모든 면에 PTFE. SUS에 밀착 (판 뒤에 틈·액체층 없음), 기계적 고정. PMT 앞 (지름 약 250)만 비움.']),
    ('뚜껑', ['타깃 뚜껑과 PMT 챔버 뚜껑은 분리. 타깃 뚜껑의 씰은 Gd-LS↔오일 경계를 지나지 않음.']),
    ('끝 구조', ['타깃과 PMT 챔버 사이 격벽 + PMT 앞 아크릴 창. Gd-LS↔오일 사이 씰은 창 하나뿐이며, 새면 감지할 수 있을 것.',
                'PMT 챔버는 미네랄 오일. 10" PMT (Hamamatsu R7081) 끝마다 1개, 오일에 잠기고 자기 차폐 포함.',
                'PMT는 해치째 통째로 넣고 빼는 카트리지. 오일 아래의 탈착 씰은 최소 (해치). 운송 중 PMT·카트리지 고정.']),
    ('열팽창', ['Gd-LS 온도 범위 ±10 K. Gd-LS 팽창 (모듈당 ±10 K에서 약 ±2 L)은 모듈 안 보상기가 받음.',
               'Gd-LS는 어디서도 기체와 닿지 않음. Gd-LS 압력은 범위 전체에서 0 ~ +5 kPa (음압 없음). 오일 팽창도 처리할 것.']),
    ('서비스', ['Gd-LS 충전·벤트는 쌓기 전 1회 (뚜껑 위, 쌓기에 방해 없는 높이, 운송 중 풀림·누설·공기 유입 없음).',
               '오일 충전·배수와 PMT 케이블은 끝면. 쌓은 뒤 손이 닿는 곳은 끝면뿐. 교정용 관통부 없음.']),
    ('운송', ['Gd-LS와 오일을 채운 상태로 트럭 + 온도 제어 컨테이너 운송. 제동 약 0.8 g, 수직 약 2 g에서 누설·변형·공기 유입 없음.']),
    ('재질', ['Gd-LS가 닿는 재질: SUS304/316L, PTFE, PMMA (그 외는 협의). 개스킷·씰을 포함한 모든 접액 재질은',
             'Gd-LS (LAB 기반)·미네랄 오일과 장기 호환일 것. 재질명 제출.']),
]
y = 40.0
p2.text(14, y, '고정 조건 (반드시 지킬 것)', 4.2, weight='bold', color='#1f4e8c'); y += 7
for head, lines in FIXED:
    p2.text(16, y, head, 3.0, weight='bold');
    for t in lines: p2.text(36, y, t, 2.9); y += 4.8
    y += 1.6
y += 3
p2.text(14, y, '금지', 4.2, weight='bold', color='#c0392b'); y += 7
for t in ['아크릴에 구멍 (관통부)', 'Gd-LS 쪽 고무 부품 (보상기 등. 산소가 투과해 몇 달 안에 Gd-LS 열화). 씰 재질은 협의',
          'Gd-LS 쪽 접착제', '타깃을 진공으로 만들어 충전 (얇은 벽 좌굴)', 'Gd-LS를 채운 뒤 용접으로 밀봉 (화재 위험)', '모듈끼리 액체 공유']:
    p2.text(16, y, '· ' + t, 2.9); y += 4.8
y += 4
p2.text(14, y, '제작사 결정 (제안 요청)', 4.2, weight='bold', color='#7a4b00'); y += 7
for t in ['위 "고정 조건"에 없는 모든 것. 예: SUS·PTFE·아크릴 두께, 볼트·체결 위치와 개수, 용접 방법, 씰·개스킷,',
          'Gd-LS 보상기의 방식·위치·개수, 오일 팽창 처리 방식, 플러그·포트 규격과 위치, PMT 챔버 길이, 카트리지 구조, 쌓기 프레임.']:
    p2.text(16, y, t, 2.9); y += 4.8
y += 4
p2.text(14, y, '검수·제출', 4.2, weight='bold'); y += 7
for t in ['타깃과 오일 챔버 각각 He 누설 시험, 압력 시험, 세척 후 밀봉 출하. 제작 도면, 무게, 재질명, 시험 결과 제출.',
          '첫 모듈은 시제품: 채운 상태에서 온도를 바꿔 Gd-LS 압력과 보상기 동작을 함께 확인.',
          '참고: Gd-LS 약 245 L/모듈 (밀도 0.86), 열팽창 약 0.2 L/K/모듈. 미네랄 오일 약 40 L/챔버.']:
    p2.text(16, y, t, 2.9); y += 4.8

svgs = []
for i, P in enumerate((p1, p2), 1):
    fn = os.path.join(BUILD, f'min_page{i}.svg'); open(fn, 'w').write(P.svg()); svgs.append(fn)
    subprocess.run(['rsvg-convert', '-f', 'png', '-d', '150', '-p', '150', '-o', os.path.join(BUILD, f'min_page{i}.png'), fn], check=True)
subprocess.run(['rsvg-convert', '-f', 'pdf', '-o', os.path.join(OUT, '10MD_concept_min_v1.pdf')] + svgs, check=True)

# ---------------------------------------------------------------- DXF
D = DXF(); H = lambda paper: paper / PLOT
D.text((-1600, 900), '10MD 검출기 모듈 최소 개념도 (제작 의뢰용)', H(6))
D.text((-1600, 820), f'도면 {DOC}  {REV}  {DATE}   단위 mm. 형상은 개념(비례 근사), 고정 치수만 유효. 문자 크기는 1:10 출력 기준.', H(3))
D.text((-1600, 770), '두께, 볼트·체결 위치, 용접, 씰, 보상기 방식, 포트 규격 등은 제작사 설계. 요구 조건: 10MD_concept_min_v1.pdf 2쪽.', H(3))
D.text((-1600, 650), '① 길이방향 단면 (양 끝 대칭)', H(4)); dxf_view(D, VIEWS['long'], 0, 0)
D.text((2050, 650), '② 타깃 단면', H(4)); dxf_view(D, VIEWS['aa'], 2400, 0)
D.text((3050, 650), '③ 끝면 (바깥에서)', H(4)); dxf_view(D, VIEWS['end'], 3400, 0)
D.text((-1600, -420), '부품', H(4))
for i, (n, name, fn) in enumerate(PARTS):
    yy = -500 - i * 70
    D.circle((-1570, yy + 10), H(2.4), 'BALLOON'); D.text((-1570, yy - 1), str(n), H(2.4), 'BALLOON', 'C')
    D.text((-1520, yy), f'{name}: {fn}', H(2.4))
D.text((1100, -420), '고정 조건 요약 (전체는 PDF 2쪽)', H(4))
for i, t in enumerate(['타깃 안쪽 360 x 360, 길이 2000 (양 격벽 사이). Gd-LS 기체층 없음.',
                       'PTFE: Gd-LS 닿는 모든 면, SUS에 밀착, 기계적 고정.',
                       '타깃 뚜껑과 챔버 뚜껑 분리. 타깃 뚜껑 씰은 LS-오일 경계를 지나지 않음.',
                       '격벽 + 아크릴 창 (구멍 금지). LS-오일 씰은 창 하나, 누설 감지 가능.',
                       'PMT 챔버: 미네랄 오일, R7081, 해치째 탈착하는 카트리지.',
                       'LS %%p10 K, 모듈 안 보상기, LS 기체 비접촉, LS 0~+5 kPa.',
                       '운송: LS·오일 충전, 제동 0.8 g, 수직 2 g.',
                       '금지: 아크릴 구멍, LS 쪽 고무·접착제, 타깃 진공 충전, 충전 후 용접 밀봉.']):
    D.text((1100, -500 - i * 70), '- ' + t, H(2.4))
D.write(os.path.join(OUT, '10MD_concept_min_v1.dxf'))
print('wrote', OUT)
