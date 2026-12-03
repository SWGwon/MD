#!/usr/bin/env python3
"""End-face service layout of the 4 x 4 MD array (10" R7081, 360 mm cells, PTFE liner A).

Writes SVG (editable) and PNG/PDF via rsvg-convert:
  OUT/end_face_array.{svg,png,pdf}   service end of the whole array + bolted end inset
  OUT/end_face_cell.{svg,png,pdf}    one cell's service end, dimensioned, + side schematic
Usage: draw_end_face_layout.py OUT_DIR

Assumptions (2026-11-17):
  * insertion option (a): one end of each module has the bolted square cover (frame
    flange 420 mm square) -> module pitch 424 mm; the other end (welded flange, flush
    with the 364 mm tube) is the SERVICE end drawn here, with 60 mm gaps between flanges.
  * the container is temperature controlled (20 +- 5 C, also in transport): each module
    has its own ~3 L FEP-bladder expansion can (no liquid shared between modules).
  * window stack as simulated (aperture r 125 -> light aperture r 124, 15 mm acrylic,
    3 mm gel, R7081); the acrylic lip is reduced r 172 -> 160 and the clamp ring is
    round (r 142-182) so that the top/bottom ports and the corners stay free.
"""
import math
import subprocess
import sys
from pathlib import Path

OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------- dimensions [mm]
P = 424.0          # module pitch (set by the 420 mm bolted frame flanges + 4 mm)
HO = 182.0         # tube / welded flange outer half width
H = 180.0          # tube inner half width
FR = 210.0         # bolted frame flange half width (other end)
R_AP = 124.0       # light aperture (PTFE collar)
R_BORE = 130.0     # flange bore
R_LIP = 160.0      # acrylic lip (was 172)
OR = (138.0, 150.0)  # window O-rings
R_CL_IN, R_CL_OUT = 142.0, 182.0  # round clamp ring
R_BOLT = 172.0     # 12 x M8 clamp bolts
BOLT_ANG = [15 + 30 * k for k in range(12)]
R_MU = 148.0       # mu-metal (behind)
R_PMT = 130.0      # R7081 equator (behind)
PORT_R = 172.0     # vent (top) / fill-drain (bottom) ports, 1/4" tube
BLAD_R = 60.0      # expansion can (FEP bladder) diameter 120 x 300 mm (3.4 L)
BLAD_OFF = 70.0    # bladder offset from the junction centre (left), calibration tube at the centre
CAL_R = 6.0        # dry calibration tube OD 12
GRID_W = 40.0      # end support grid bar in the 60 mm gap (+ 10 mm elastomer each side)
CONT = 2350.0      # container inner width (approx.)

FONT = "NanumGothic"
C = dict(ss="#9aa1aa", ss_d="#6f7781", acr="#d6eef6", ptfe="#ffffff", ls="#cfe3f7", red="#c0392b",
         blue="#1f5fa8", green="#2e8b57", orange="#e67e22", grid="#d9d4c7", pad="#7a6a55",
         dim="#444444", txt="#111111", sub="#555555", mu="#6aa84f", bl="#8e44ad")


class Svg:
    def __init__(self, w, h, scale, ox, oy):
        """Drawing coordinates in mm (y right, z up); (ox, oy) = px position of mm origin."""
        self.w, self.h, self.s, self.ox, self.oy = w, h, scale, ox, oy
        self.el = []

    def X(self, y): return self.ox + y * self.s
    def Y(self, z): return self.oy - z * self.s

    def add(self, s): self.el.append(s)

    def rect(self, y0, z0, y1, z1, fill="none", stroke="#000", sw=1.0, dash=None, op=1.0, rx=0):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(f'<rect x="{self.X(min(y0, y1)):.2f}" y="{self.Y(max(z0, z1)):.2f}" width="{abs(y1 - y0) * self.s:.2f}" '
                 f'height="{abs(z1 - z0) * self.s:.2f}" rx="{rx * self.s:.2f}" fill="{fill}" fill-opacity="{op}" stroke="{stroke}" stroke-width="{sw}"{d}/>')

    def circle(self, y, z, r, fill="none", stroke="#000", sw=1.0, dash=None, op=1.0):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(f'<circle cx="{self.X(y):.2f}" cy="{self.Y(z):.2f}" r="{r * self.s:.2f}" fill="{fill}" fill-opacity="{op}" '
                 f'stroke="{stroke}" stroke-width="{sw}"{d}/>')

    def annulus(self, y, z, r0, r1, fill, stroke="#000", sw=0.8):
        cx, cy, a, b = self.X(y), self.Y(z), r1 * self.s, r0 * self.s
        p = (f'M {cx + a:.2f} {cy:.2f} A {a:.2f} {a:.2f} 0 1 0 {cx - a:.2f} {cy:.2f} A {a:.2f} {a:.2f} 0 1 0 {cx + a:.2f} {cy:.2f} Z '
             f'M {cx + b:.2f} {cy:.2f} A {b:.2f} {b:.2f} 0 1 1 {cx - b:.2f} {cy:.2f} A {b:.2f} {b:.2f} 0 1 1 {cx + b:.2f} {cy:.2f} Z')
        self.add(f'<path d="{p}" fill="{fill}" fill-rule="evenodd" stroke="{stroke}" stroke-width="{sw}"/>')

    def line(self, pts, stroke="#000", sw=1.0, dash=None, marker=False):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        m = ' marker-end="url(#arr)"' if marker else ""
        ps = " ".join(f"{self.X(y):.2f},{self.Y(z):.2f}" for y, z in pts)
        self.add(f'<polyline points="{ps}" fill="none" stroke="{stroke}" stroke-width="{sw}"{d}{m}/>')

    def poly(self, pts, fill, stroke="#000", sw=1.0, op=1.0):
        ps = " ".join(f"{self.X(y):.2f},{self.Y(z):.2f}" for y, z in pts)
        self.add(f'<polygon points="{ps}" fill="{fill}" fill-opacity="{op}" stroke="{stroke}" stroke-width="{sw}"/>')

    def text(self, y, z, s, size=13, color=None, anchor="start", weight="normal", px=False):
        x, yy = (y, z) if px else (self.X(y), self.Y(z))
        lines = s.split("\n")
        for i, ln in enumerate(lines):
            self.add(f'<text x="{x:.2f}" y="{yy + i * size * 1.25:.2f}" font-family="{FONT}" font-size="{size}" '
                     f'font-weight="{weight}" fill="{color or C["txt"]}" text-anchor="{anchor}">{ln}</text>')

    def callout(self, target, at, s, size=12, color=None):
        """Leader from the label position `at` (mm) to `target` (mm)."""
        anchor = "end" if at[0] < target[0] else "start"
        self.line([at, target], stroke="#555", sw=0.8)
        self.circle(*target, 1.6 / self.s * 1.0 + 0.0, fill="#555", stroke="none")
        dx = -4 if anchor == "end" else 4
        self.text(self.X(at[0]) + dx, self.Y(at[1]) + size * 0.35, s, size, color, anchor, px=True)

    def dim(self, a, b, label, off=(0, 0), size=11):
        """Dimension line between points a and b (mm), label at the middle shifted by off (mm)."""
        self.line([a, b], stroke=C["dim"], sw=0.8)
        for p_, q_ in ((a, b), (b, a)):
            ang = math.atan2(q_[1] - p_[1], q_[0] - p_[0])
            L = 7 / self.s
            for da in (0.35, -0.35):
                self.line([p_, (p_[0] + L * math.cos(ang + da), p_[1] + L * math.sin(ang + da))], stroke=C["dim"], sw=0.8)
        m = ((a[0] + b[0]) / 2 + off[0], (a[1] + b[1]) / 2 + off[1])
        self.text(m[0], m[1], label, size, C["dim"], "middle")

    def save(self, stem):
        head = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" viewBox="0 0 {self.w} {self.h}">'
                '<defs><marker id="arr" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">'
                '<path d="M0,0 L8,4 L0,8 z" fill="#555"/></marker></defs>'
                f'<rect width="{self.w}" height="{self.h}" fill="white"/>')
        svg = OUT / f"{stem}.svg"
        svg.write_text(head + "\n".join(self.el) + "</svg>\n", encoding="utf-8")
        for fmt in ("png", "pdf"):
            subprocess.run(["rsvg-convert", "-f", fmt, "-o", str(OUT / f"{stem}.{fmt}"), str(svg)], check=True)
        print("wrote", svg)


def cell_face(s, cy, cz, detail=False):
    """Service (welded) end face of one module, centred at (cy, cz)."""
    s.rect(cy - HO, cz - HO, cy + HO, cz + HO, fill=C["ss"], stroke="#333", sw=1.2)        # welded flange (flush)
    s.annulus(cy, cz, R_CL_IN, R_CL_OUT, fill=C["ss_d"], stroke="#333", sw=0.9)              # round clamp ring
    s.circle(cy, cz, R_CL_IN, fill=C["acr"], stroke="#2a7fa8", sw=0.9)                        # acrylic seen inside the ring
    s.circle(cy, cz, R_LIP, stroke="#2a7fa8", sw=0.7, dash="5,3")                             # acrylic lip (under the ring)
    s.circle(cy, cz, R_PMT, stroke="#333", sw=0.8, dash="2,3")                                # R7081 equator (behind)
    s.circle(cy, cz, R_MU, stroke=C["mu"], sw=1.0, dash="7,3")                                # mu-metal (behind)
    for a in BOLT_ANG:                                                                         # 12 x M8
        t = math.radians(a)
        s.circle(cy + R_BOLT * math.cos(t), cz + R_BOLT * math.sin(t), 6.5, fill="#222", stroke="none")
    s.circle(cy, cz + PORT_R, 7, fill=C["red"], stroke="#000", sw=0.6)                        # vent / expansion
    s.circle(cy, cz - PORT_R, 7, fill=C["blue"], stroke="#000", sw=0.6)                       # fill / drain
    s.circle(cy - 159, cz + 159, 6, fill="#f1c40f", stroke="#000", sw=0.6)                    # window O-ring leak check
    s.circle(cy + 159, cz - 159, 6, fill="#ffffff", stroke="#000", sw=0.6)                    # RTD / spare
    s.rect(cy + R_LIP + 3, cz - 4, cy + R_CL_OUT - 3, cz + 4, fill=C["orange"], stroke="#000", sw=0.5)  # LED fibre
    if detail:
        for r in OR:
            s.circle(cy, cz, r, stroke="#000", sw=0.7, dash="1.5,2.5")
        s.circle(cy, cz, R_AP, stroke="#999", sw=0.7, dash="6,4")


# ================================================================ figure 1: whole array
def fig_array():
    W, Hh = 1900, 1500
    s = Svg(W, Hh, 0.50, 760, 760)
    s.text(30, 40, "4×4 배열 서비스 끝면 (용접 끝, 바깥에서 본 정면도, 1:20 근사)", 24, weight="bold", px=True)
    s.text(30, 70, "모듈 간격 424 mm (반대쪽 끝의 볼트 체결 사각 플랜지 420 mm가 결정). 서비스는 모두 이 끝면으로 나온다. "
           "점선은 끝면 뒤쪽 물체.", 14, C["sub"], px=True)
    cen = [(i - 1.5) * P for i in range(4)]
    junc = [(k - 2) * P for k in range(5)]
    # container (inner) and the space left for shielding
    s.rect(-CONT / 2, -CONT / 2, CONT / 2, CONT / 2, stroke="#888", sw=1.2, dash="10,6")
    s.text(-CONT / 2 + 10, CONT / 2 - 30, "컨테이너 내폭 약 2.35 m", 13, "#666")
    # end support grid in the 60 mm gaps (bars + elastomer pads), holes at the junctions
    ext = 2 * P + HO - P / 2 + 30
    for g in junc:
        s.rect(g - GRID_W / 2, -ext, g + GRID_W / 2, ext, fill=C["grid"], stroke="#b5ad99", sw=0.6)
        s.rect(-ext, g - GRID_W / 2, ext, g + GRID_W / 2, fill=C["grid"], stroke="#b5ad99", sw=0.6)
    for y in cen:
        for z in cen:
            cell_face(s, y, z)
    for y in junc:
        for z in junc:
            s.circle(y, z, 16, fill="white", stroke="#b5ad99", sw=0.6)       # hole in the grid crossing
            s.circle(y, z, CAL_R, fill=C["green"], stroke="#000", sw=0.6)   # dry calibration tube
    # per-module expansion cans at the top-right junction of each module, vent line from the top port
    for y in cen:
        for z in cen:
            jy, jz = y + P / 2 - BLAD_OFF, z + P / 2
            s.circle(jy, jz, BLAD_R, fill=C["bl"], op=0.12, stroke=C["bl"], sw=1.0, dash="5,3")
            s.line([(y, z + PORT_R), (y + 40, z + PORT_R + 25), (jy - 30, jz - 20)], stroke=C["red"], sw=1.2)
    # cell labels
    for i, y in enumerate(cen):
        for j, z in enumerate(cen):
            s.text(y, z - 6, f"{chr(65 + 3 - j)}{i + 1}", 13, "#1f4e79", "middle", "bold")
    # dimensions
    s.dim((cen[0], -ext - 40), (cen[1], -ext - 40), "피치 424", off=(0, 14))
    s.dim((cen[0] - HO, -ext - 90), (cen[3] + HO, -ext - 90), f"끝면 폭 {3 * P + 2 * HO:.0f} mm (볼트 끝 {3 * P + 2 * FR:.0f})", off=(0, 14))
    s.dim((cen[3] + HO, cen[3]), (cen[3] + HO + 60, cen[3]), "", off=(0, 0))
    s.text(cen[3] + HO + 30, cen[3] + 30, "틈 60", 11, C["dim"], "middle")
    s.text(CONT / 2 - 10, -CONT / 2 + 20, f"차폐에 남는 폭: 옆마다 약 {(CONT - 3 * P - 2 * FR) / 2:.0f} mm", 13, "#666", "end")
    # legend
    lx, ly, dy = 1430, 130, 34
    items = [
        ("rect", C["ss"], "용접 끝 플랜지 364 각 (관과 같은 폭)"),
        ("ring", C["ss_d"], "원형 클램프 링 r 142–182, M8 12개 (r 172)"),
        ("circ", C["acr"], "아크릴 광가이드 (가장자리 r 172 → 160)"),
        ("dot", C["red"], "위 포트: 배기 + 팽창 통 연결 (1/4\")"),
        ("dot", C["blue"], "아래 포트: 주입 / 배출 (밸브, 평소 닫힘)"),
        ("dot", C["green"], "마른 소스 튜브 OD 12 (모듈 4개 사이 틈, 25개)"),
        ("bl", C["bl"], "팽창 통 Ø120×300, FEP 블래더 (모듈마다 1개, 뒤쪽)"),
        ("dot", "#f1c40f", "창 이중 O-ring 리크체크 (모서리)"),
        ("dot", "#ffffff", "온도 센서 / 예비 (모서리)"),
        ("bar", C["orange"], "LED 광섬유 → 아크릴 가장자리"),
        ("grid", C["grid"], "끝 지지 격자 (틈 안 40 mm 바 + 탄성 패드)"),
        ("dash", C["mu"], "뮤메탈 r 148 / PMT r 130 (뒤쪽, 점선)"),
    ]
    for k, (kind, col, lab) in enumerate(items):
        y0 = ly + k * dy
        if kind == "rect" or kind == "grid":
            s.add(f'<rect x="{lx}" y="{y0 - 10}" width="22" height="16" fill="{col}" stroke="#333" stroke-width="0.8"/>')
        elif kind == "ring":
            s.add(f'<circle cx="{lx + 11}" cy="{y0 - 2}" r="9" fill="none" stroke="{col}" stroke-width="5"/>')
        elif kind == "circ":
            s.add(f'<circle cx="{lx + 11}" cy="{y0 - 2}" r="9" fill="{col}" stroke="#2a7fa8"/>')
        elif kind == "bl":
            s.add(f'<circle cx="{lx + 11}" cy="{y0 - 2}" r="9" fill="{col}" fill-opacity="0.12" stroke="{col}" stroke-dasharray="4,2"/>')
        elif kind == "bar":
            s.add(f'<rect x="{lx}" y="{y0 - 6}" width="22" height="8" fill="{col}" stroke="#000" stroke-width="0.5"/>')
        elif kind == "dash":
            s.add(f'<line x1="{lx}" y1="{y0 - 2}" x2="{lx + 22}" y2="{y0 - 2}" stroke="{col}" stroke-width="2" stroke-dasharray="5,3"/>')
        else:
            s.add(f'<circle cx="{lx + 11}" cy="{y0 - 2}" r="6" fill="{col}" stroke="#000" stroke-width="0.6"/>')
        s.text(lx + 32, y0 + 3, lab, 13, px=True)
    # notes
    notes = ["반대쪽(볼트) 끝: 사각 프레임 플랜지 420 각, 틈 4 mm.",
             "  → 소스 튜브는 그 끝 앞에서 막힘(맹관), 플랜지 테두리끼리",
             "     탄성 스페이서로 맞대어 그 끝의 지지 격자 역할.",
             "서비스 끝을 약 1° 높게: 기포가 위 포트로 모인다.",
             "팽창 통은 그 모듈 윗높이 → 벽 추가 압력 거의 0.",
             "20 ± 5 °C 유지 시 셀당 부피 변화 ±1.2 L (통 3.4 L).",
             "셀 이름: 위에서 A–D 행, 왼쪽부터 1–4 열."]
    for k, ln in enumerate(notes):
        s.text(1430, ly + len(items) * dy + 30 + k * 22, ln, 13, C["sub"], px=True)
    s.save("end_face_array")


# ================================================================ figure 2: one cell + side schematic
def fig_cell():
    W, Hh = 1900, 1760
    s = Svg(W, Hh, 1.75, 800, 560)
    s.text(30, 40, "셀 하나의 서비스 끝면 (용접 끝, 정면도, 1:5 근사) 과 측면 개략", 24, weight="bold", px=True)
    s.text(30, 70, "창 스택은 시뮬레이션과 같다(빛 구멍 r 124). 바뀐 것: 아크릴 가장자리 r 160, 원형 클램프 링, "
           "위/아래 포트, 모서리 소형 포트.", 14, C["sub"], px=True)
    cell_face(s, 0, 0, detail=True)
    # neighbours' corners and the junction items around this cell (top-right junction)
    for sy in (-1, 1):
        for sz in (-1, 1):
            jy, jz = sy * P / 2, sz * P / 2
            s.circle(jy, jz, CAL_R, fill=C["green"], stroke="#000", sw=0.6)
    s.circle(P / 2 - BLAD_OFF, P / 2, BLAD_R, fill=C["bl"], op=0.12, stroke=C["bl"], sw=1.2, dash="5,3")
    s.line([(0, PORT_R), (40, PORT_R + 25), (P / 2 - BLAD_OFF - 30, P / 2 - 20)], stroke=C["red"], sw=1.6)
    # neighbour flange outlines (partial)
    s.line([(P - HO, -HO), (P - HO, HO)], stroke="#aaa", sw=0.8, dash="4,3")          # neighbour edges
    s.line([(-HO, P - HO), (HO, P - HO)], stroke="#aaa", sw=0.8, dash="4,3")
    s.line([(P - HO, P - HO + 60), (P - HO, P - HO), (P - HO + 60, P - HO)], stroke="#aaa", sw=0.8, dash="4,3")
    # callouts (mm coordinates)
    co = [
        ((0, PORT_R + 6), (-250, 260), "배기·팽창 포트 1/4\" (위 가운데)\n안쪽으로 25° 경사 드릴 → LS 맨 위(z≈179)", C["red"]),
        ((0, -PORT_R - 6), (-250, -255), "주입·배출 포트 1/4\" (아래 가운데)\n주입은 아래에서 위로, 질소 밀어내기", C["blue"]),
        ((-159, 159), (-250, 205), "창 이중 O-ring 사이 리크체크", None),
        ((159, -159), (300, -250), "온도 센서 (플랜지 부착) / 예비", None),
        ((R_LIP + 8, 0), (300, 40), "LED 광섬유 (스톱 스페이서 관통)\n→ 아크릴 가장자리, PMT 이득 감시", None),
        ((R_BOLT * math.cos(math.radians(45)), R_BOLT * math.sin(math.radians(45))), (300, 150), "M8 × 12, r 172 (위·아래 가운데 비움)", None),
        ((P / 2, -P / 2), (300, -190), "마른 소스 튜브 OD 12 (네 모듈 사이 틈)\n소스를 밀어 넣어 길이 방향 스캔", C["green"]),
        ((P / 2 - BLAD_OFF, P / 2 - BLAD_R), (300, 205), "팽창 통 Ø120×300 (FEP 블래더, 뒤쪽)", C["bl"]),
        ((-R_MU * 0.7, -R_MU * 0.7), (-250, -150), "뮤메탈 r 148 (뒤쪽)", C["mu"]),
        ((-R_AP * 0.95, R_AP * 0.3), (-250, 100), "빛 구멍 r 124 (PTFE 칼라)", "#777"),
        ((-OR[1] * 0.98, -OR[1] * 0.2), (-250, -60), "창 O-ring r 138 / 150", None),
        ((-R_CL_OUT * 0.97, R_CL_OUT * 0.26), (-250, 150), "원형 클램프 링 r 142–182", None),
    ]
    for tgt, at, lab, col in co:
        s.callout(tgt, at, lab, 13, col)
    s.dim((-HO, -HO - 25), (HO, -HO - 25), "364 (관 바깥 = 끝 플랜지)", off=(0, 5))
    s.dim((HO, -100), (P - HO, -100), "틈 60", off=(0, 5))
    s.dim((0, 0), (R_LIP * math.cos(math.radians(-110)), R_LIP * math.sin(math.radians(-110))), "r 160", off=(18, -10))

    # ---- side schematic (not to scale) on the right
    x0, y0 = 420, 1260
    def R(x, y, w, h, fill, stroke="#333", sw=1.0, dash=None, op=1.0):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        s.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" fill-opacity="{op}" stroke="{stroke}" stroke-width="{sw}"{d}/>')
    s.text(x0, y0 - 150, "측면 개략 (길이 축소, 축척 아님)", 16, weight="bold", px=True)
    s.add(f'<g transform="rotate(1.0 {x0} {y0})">')
    R(x0 + 20, y0, 640, 180, C["ls"])                                   # cell (Gd-LS)
    R(x0 + 20, y0, 640, 8, "#ffffff")                                   # top plate (schematic)
    R(x0 + 20, y0 + 172, 640, 8, "#ffffff")
    R(x0, y0 - 12, 20, 204, C["ss"])                                     # welded service flange
    R(x0 + 660, y0 - 28, 18, 236, C["ss_d"])                            # bolted end (frame + cover)
    R(x0 + 678, y0 - 28, 10, 236, C["ss"])
    for k in range(3):                                                   # springs at the bolted end
        s.add(f'<path d="M {x0 + 625} {y0 + 40 + 50 * k} l 6 -6 l 6 12 l 6 -12 l 6 12 l 6 -6" stroke="{C["red"]}" fill="none" stroke-width="1.5"/>')
    s.add("</g>")
    # window/PMT at both ends
    for xx, sgn in ((x0 - 60, -1), (x0 + 700, 1)):
        s.add(f'<ellipse cx="{xx + (30 if sgn < 0 else 30)}" cy="{y0 + 92}" rx="34" ry="62" fill="#4a4f57"/>')
    # ports + bladder
    s.add(f'<polyline points="{x0 + 10},{y0 + 2} {x0 - 20},{y0 - 15} {x0 - 120},{y0 - 15}" fill="none" stroke="{C["red"]}" stroke-width="2"/>')
    R(x0 - 230, y0 - 50, 110, 70, C["bl"], C["bl"], 1.2, op=0.15)
    s.add(f'<path d="M {x0 - 222} {y0 - 15} q 45 -40 95 0" fill="none" stroke="{C["bl"]}" stroke-width="1.5"/>')
    s.text(x0 - 175, y0 - 60, "팽창 통 (FEP 블래더), 모듈 윗높이", 12, C["bl"], "middle", px=True)
    s.text(x0 - 175, y0 + 40, "뒤쪽 N₂ (대기압)", 11, C["sub"], "middle", px=True)
    s.add(f'<line x1="{x0 + 10}" y1="{y0 + 182}" x2="{x0 - 40}" y2="{y0 + 230}" stroke="{C["blue"]}" stroke-width="2"/>')
    s.add(f'<polygon points="{x0 - 50},{y0 + 222} {x0 - 30},{y0 + 238} {x0 - 50},{y0 + 238} {x0 - 30},{y0 + 222}" fill="none" stroke="{C["blue"]}" stroke-width="1.5"/>')
    s.text(x0 - 60, y0 + 262, "주입·배출 밸브", 12, C["blue"], "middle", px=True)
    # calibration tube in the gap below (drawn below the cell)
    s.add(f'<line x1="{x0 - 90}" y1="{y0 + 205}" x2="{x0 + 650}" y2="{y0 + 213}" stroke="{C["green"]}" stroke-width="4"/>')
    s.add(f'<circle cx="{x0 + 330}" cy="{y0 + 209}" r="7" fill="#f1c40f" stroke="#000"/>')
    s.text(x0 + 330, y0 + 240, "모듈 사이 틈의 마른 소스 튜브 (서비스 끝에서 넣음, 볼트 끝 앞에서 막힘)", 12, C["green"], "middle", px=True)
    s.text(x0 + 330, y0 + 258, "소스(●)를 케이블로 밀어 길이 방향 위치 스캔", 12, C["green"], "middle", px=True)
    # labels
    s.text(x0 + 340, y0 + 95, "Gd-LS (기포 없이 가득)", 14, "#1f4e79", "middle", px=True)
    s.text(x0 + 10, y0 - 160 + 40, "서비스 끝 (용접)", 13, anchor="middle", px=True)
    s.text(x0 + 680, y0 - 160 + 40, "볼트 끝 (라이너 삽입)", 13, anchor="middle", px=True)
    s.text(x0 + 600, y0 - 45, "1° → 서비스 끝이 약 35 mm 높다", 12, C["sub"], "middle", px=True)
    s.text(x0 + 600, y0 + 100, "스프링", 12, C["red"], "end", px=True)
    notes = ["기포 길: 윗판에 작은 구멍 + 길이 방향 홈, 끝판 위 모서리 통기 홈 → 위 포트.",
             "위 포트 안쪽: 끝판(357 각) 윗변 가운데 홈으로 LS와 통한다(칼라 통기 홈과 같은 길).",
             "팽창 통 높이 = 모듈 윗면 → 셀 안 압력은 자기 액체 높이(약 3 kPa)뿐.",
             "끝면 뒤 PMT마다 따로 차광 통 대신, 끝 전체를 덮는 공용 차광·N₂ 함으로 공간 확보."]
    for k, ln in enumerate(notes):
        s.text(x0 - 230, y0 + 320 + k * 24, ln, 13, C["sub"], px=True)
    s.save("end_face_cell")


fig_array()
fig_cell()
