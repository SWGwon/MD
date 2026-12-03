#!/usr/bin/env python3
"""10MD module: final assembled geometry as JSON (concept level, Rev.7 of /home/sgwon/MD/design/10MD/10MD_SPEC.md).
   python3 make_10md_geometry_json.py OUT_DIR
Writes OUT/10md_geometry_v1.json and OUT/10md_geometry_v1_check.png (side/plan projection drawn from the JSON).

Frame (same as the user's 10md_design.blend): unit mm, x = width, y = module axis (end B at +y), z = up,
origin = centre of the inner bottom face of the target. PMT axis: x = 0, z = 180.
Every parameter carries a status:
  fixed        = required by the spec (target 360 x 360 x 2000, R7081, ...)
  provisional  = decided for now, to be confirmed (PMT chamber 400)
  placeholder  = manufacturer's design; a plausible value so the model is complete
  datasheet    = Hamamatsu R7081 datasheet TPMH1376E
  estimate     = our estimate (oil-proof potted base length)
Fluids are defined as region minus every solid inside it (Geant4 style: the fluid is the mother volume).
"""
import json, math, os, subprocess, sys

OUT = sys.argv[1]; os.makedirs(OUT, exist_ok=True)

P = {}
def par(name, value, status, note=''):
    P[name] = {'value': value, 'unit': 'mm', 'status': status, 'note': note}; return value

H = par('target_inner_half_width', 180.0, 'fixed', 'Gd-LS cavity 360 x 360 (SUS inner)')
HT = par('target_inner_height', 360.0, 'fixed', '')
ZC = par('pmt_axis_height', 180.0, 'fixed', 'centre of the cross-section')
Y_LS = par('bulkhead_ls_face_y', 1000.0, 'fixed', 'target length 2000 = between the bulkhead LS faces')
T_S = par('wall_thickness', 2.0, 'placeholder', 'SUS U channel')
T_P = par('ptfe_thickness', 5.0, 'placeholder', 'thinner is better (~2.5 %/mm IBD efficiency)')
T_LID = par('lid_thickness', 2.0, 'placeholder', '')
LEDGE = par('lid_ledge_width', 20.0, 'placeholder', 'inward bend for the bolted lid')
T_BH = par('bulkhead_thickness', 10.0, 'placeholder', '')
R_OPEN = par('bulkhead_window_opening_radius', 140.0, 'placeholder', '')
T_W = par('window_thickness', 20.0, 'placeholder', 'PMMA')
R_W = par('window_radius', 155.0, 'placeholder', '')
L_CH = par('pmt_chamber_length', 400.0, 'provisional', 'window oil face to end-plate inner face; confirm with PMT + base')
T_EP = par('end_plate_thickness', 10.0, 'placeholder', '')
R_EPH = par('end_plate_hole_radius', 152.0, 'placeholder', 'cartridge passes (mu-metal r 150.5)')
R_HT = par('hatch_radius', 172.0, 'placeholder', '')
T_HT = par('hatch_thickness', 8.0, 'placeholder', '')
GAP = par('pmt_window_oil_gap', 10.0, 'placeholder', 'no contact, no preload')
R_AP = par('ptfe_aperture_radius', 125.0, 'fixed', 'PTFE end mask opening (approx. 250 dia.)')
N2 = par('n2_space_height', 30.0, 'placeholder', 'oil level at reference temperature = 330')
B_OD = par('bellows_outer_diameter', 80.0, 'reference', 'reference layout, 4 per end')
B_ID = par('bellows_inner_diameter', 62.0, 'reference', '')
B_OFF = par('bellows_corner_offset', 138.0, 'reference', 'centres at (+-138, 180 +-138)')
B_LEN = par('bellows_length_mid_stroke', 285.0, 'reference', 'stroke about +-70')
R_MU = par('mu_metal_inner_radius', 150.0, 'reference', 'Double Chooz: ID 300, height 275, t 0.5')
L_POT = par('potted_base_length', 45.0, 'estimate', 'oil-proof potted divider beyond the B20 base')

Y_W0 = Y_LS + T_BH; Y_W1 = Y_W0 + T_W            # window 1010..1030
Y_EP = Y_W1 + L_CH; Y_EO = Y_EP + T_EP           # end plate 1430..1440
Y_APEX = Y_W1 + GAP                              # 1040
Y_OUT = Y_EO                                     # shell length +-1440

# R7081 envelope (RAT profile, apex z = 96.7 .. neck end -142; datasheet: apex to neck end 245 +-5, to base end 275 +-7)
ZE = [96.7, 40.0, 0.0, -40.0, -90.0, -142.0]; RE = [0.0, 111.0, 130.0, 111.0, 42.25, 42.25]; ZO = [-40.0, 0.0, 0.0, 40.0, -142.0]
def rho(z):
    for i in range(5):
        if z > ZE[i] or z < ZE[i + 1]: continue
        if RE[i] == RE[i + 1]: return RE[i]
        a = ((ZE[i + 1] - ZE[i]) * (ZE[i + 1] + ZE[i] - 2 * ZO[i]) / (RE[i + 1] - RE[i]) + RE[i + 1] + RE[i]) / 2
        return a + math.sqrt(max((ZE[i] - ZO[i]) ** 2 + (RE[i] - a) ** 2 - (z - ZO[i]) ** 2, 0.0))
    return 0.0
PMT_PROFILE = [(round(96.7 - z, 2), round(rho(z), 2)) for z in [96.7 - 2.0 * i for i in range(120)] + [-142.0]]   # (distance from apex, r)

MAT = {
    'SUS304':        {'density': 7.93, 'note': 'or SUS316L'},
    'PTFE':          {'density': 2.20, 'note': 'reflector'},
    'PMMA':          {'density': 1.19, 'note': 'acrylic window'},
    'GdLS':          {'density': 0.86, 'note': 'Gd-loaded LAB liquid scintillator'},
    'mineral_oil':   {'density': 0.85, 'note': 'PMT chamber'},
    'N2':            {'density': 0.00125, 'note': 'gas space above the oil'},
    'mu_metal':      {'density': 8.70, 'note': 'PMT magnetic shield'},
    'R7081':         {'density': None, 'note': 'glass envelope, vacuum inside; mass 1.4 kg incl. B20 base (datasheet)'},
    'potted_base':   {'density': 1.50, 'note': 'epoxy-potted divider (estimate)'},
    'SUS_bellows':   {'density': 7.93, 'note': 'thin metal bellows; equivalent smooth shell 0.6 mm'},
    'cable':         {'density': 1.50, 'note': ''},
}

SOL = []
def solid(id_, part, name, mat, shape, status='placeholder', note='', end=None):
    SOL.append({'id': id_, 'part_no': part, 'name': name, 'material': mat, 'end': end, 'status': status, 'shape': shape, 'note': note})
def box(x0, x1, y0, y1, z0, z1, holes=None):
    s = {'type': 'box', 'min': [x0, min(y0, y1), z0], 'max': [x1, max(y0, y1), z1]}
    if holes: s['holes'] = holes
    return s
def cyl(axis, c, a0, a1, r, rmin=0.0, holes=None):
    """Cylinder/tube along axis ('x'|'y'|'z'); c = centre in the other two coords (ordered x,y,z minus axis); a0..a1 along axis."""
    s = {'type': 'tube' if rmin > 0 else 'cylinder', 'axis': axis, 'center': list(c), 'from': min(a0, a1), 'to': max(a0, a1), 'r': r}
    if rmin > 0: s['rmin'] = rmin
    if holes: s['holes'] = holes
    return s
def hole_y(x, z, r): return {'axis': 'y', 'center': [x, z], 'r': r}

# ---------------------------------------------------------------- shell
solid('body_bottom', 1, 'body (U channel) - bottom', 'SUS304', box(-H - T_S, H + T_S, -Y_OUT, Y_OUT, -T_S, 0))
solid('body_side_left', 1, 'body (U channel) - left wall', 'SUS304', box(-H - T_S, -H, -Y_OUT, Y_OUT, 0, HT))
solid('body_side_right', 1, 'body (U channel) - right wall', 'SUS304', box(H, H + T_S, -Y_OUT, Y_OUT, 0, HT))
solid('lid_ledge_left', 16, 'inward ledge for the target lid', 'SUS304', box(-H, -H + LEDGE, -Y_LS, Y_LS, HT - 2, HT))
solid('lid_ledge_right', 16, 'inward ledge for the target lid', 'SUS304', box(H - LEDGE, H, -Y_LS, Y_LS, HT - 2, HT))
solid('target_lid', 2, 'target lid (bolted)', 'SUS304', box(-H - T_S, H + T_S, -(Y_LS + 5), Y_LS + 5, HT, HT + T_LID))
for s, E in ((-1, 'A'), (1, 'B')):
    solid(f'chamber_lid_{E}', 3, 'PMT chamber lid', 'SUS304', box(-H - T_S, H + T_S, s * (Y_LS + 5), s * Y_OUT, HT, HT + T_LID), end=E)
    solid(f'ls_fill_plug_{E}', 9, 'Gd-LS fill/vent plug (lid)', 'SUS304', cyl('z', (0, s * 900), HT + T_LID, HT + T_LID + 6, 14), end=E,
          note='bore through the lid omitted; plug sits on the lid')
# ---------------------------------------------------------------- PTFE reflector (inside the Gd-LS)
YP = Y_LS - T_P
solid('ptfe_bottom', 4, 'PTFE reflector - bottom', 'PTFE', box(-H + T_P, H - T_P, -YP, YP, 0, T_P))
solid('ptfe_side_left', 4, 'PTFE reflector - left', 'PTFE', box(-H, -H + T_P, -YP, YP, 0, HT - 2))
solid('ptfe_side_right', 4, 'PTFE reflector - right', 'PTFE', box(H - T_P, H, -YP, YP, 0, HT - 2))
solid('ptfe_under_ledge_left', 4, 'PTFE reflector - under ledge', 'PTFE', box(-H + T_P, -H + LEDGE, -YP, YP, HT - 2 - T_P, HT - 2))
solid('ptfe_under_ledge_right', 4, 'PTFE reflector - under ledge', 'PTFE', box(H - LEDGE, H - T_P, -YP, YP, HT - 2 - T_P, HT - 2))
solid('ptfe_lid', 4, 'PTFE reflector - lid', 'PTFE', box(-H + LEDGE, H - LEDGE, -YP, YP, HT - T_P, HT))
CORNERS = [(sx * B_OFF, ZC + sz * B_OFF) for sx in (1, -1) for sz in (1, -1)]
for s, E in ((-1, 'A'), (1, 'B')):
    holes = [hole_y(0, ZC, R_AP)] + [hole_y(x, z, 9.0) for x, z in CORNERS]
    solid(f'ptfe_end_{E}', 4, 'PTFE reflector - bulkhead face (aperture)', 'PTFE', box(-H + T_P, H - T_P, s * YP, s * Y_LS, T_P, HT - 2 - T_P, holes), end=E)
# ---------------------------------------------------------------- per end: bulkhead, window, chamber, cartridge, bellows
for s, E in ((-1, 'A'), (1, 'B')):
    Y = lambda y: s * y
    solid(f'bulkhead_{E}', 5, 'bulkhead (welded)', 'SUS304',
          box(-H, H, Y(Y_LS), Y(Y_W0), 0, HT, [hole_y(0, ZC, R_OPEN)] + [hole_y(x, z, 9.0) for x, z in CORNERS]), end=E)
    solid(f'window_{E}', 6, 'acrylic window (no holes)', 'PMMA', cyl('y', (0, ZC), Y(Y_W0), Y(Y_W1), R_W), end=E,
          note='LS/oil seal: double O-ring on the bulkhead oil face (not modelled)')
    solid(f'window_clamp_ring_{E}', 6, 'window clamp ring', 'SUS304', cyl('y', (0, ZC), Y(Y_W1), Y(Y_W1 + 8), 160.0, 145.0), end=E)
    # PMT cartridge (part 7)
    solid(f'pmt_{E}', 7, 'Hamamatsu R7081 (glass envelope)', 'R7081',
          {'type': 'revolve', 'axis': 'y', 'center': [0, ZC], 'apex_y': Y(Y_APEX), 'direction': s,
           'profile_distance_from_apex_r': PMT_PROFILE}, status='datasheet',
          note='datasheet: bulb 253 +-5, photocathode 220 min (R136.7), neck 84.5, apex to pins 300 max', end=E)
    a = Y_APEX
    solid(f'pmt_base_{E}', 7, 'PMT base B20-102', 'potted_base', cyl('y', (0, ZC), Y(a + 238.7), Y(a + 275.0), 25.6), status='datasheet', end=E)
    solid(f'pmt_potted_divider_{E}', 7, 'oil-proof potted divider', 'potted_base', cyl('y', (0, ZC), Y(a + 275.0), Y(a + 275.0 + L_POT), 40.0), status='estimate', end=E)
    solid(f'mu_metal_{E}', 7, 'mu-metal shield', 'mu_metal', cyl('y', (0, ZC), Y(Y_W1 + 10), Y(Y_W1 + 10 + 275), R_MU + 0.5, R_MU), status='reference', end=E)
    solid(f'cartridge_front_ring_{E}', 7, 'cartridge front guide ring', 'SUS304', cyl('y', (0, ZC), Y(Y_W1 + 4), Y(Y_W1 + 16), 144.0, 136.0), end=E,
          note='sits inside the clamp ring (front support)')
    solid(f'cartridge_equator_ring_{E}', 7, 'cartridge PMT holding ring', 'SUS304', cyl('y', (0, ZC), Y(a + 96.7 - 7), Y(a + 96.7 + 7), 139.0, 131.0), end=E)
    yr = a + 275.0 + L_POT + 2
    solid(f'cartridge_rear_plate_{E}', 7, 'cartridge rear plate', 'SUS304', cyl('y', (0, ZC), Y(yr), Y(yr + 5), 139.0, 30.0), end=E)
    for k in range(4):
        ang = math.radians(45 + 90 * k); x, z = 145 * math.cos(ang), ZC + 145 * math.sin(ang)
        solid(f'cartridge_rod_{E}{k + 1}', 7, 'cartridge rod (hatch to front ring)', 'SUS304', cyl('y', (x, z), Y(Y_W1 + 16), Y(Y_EO), 4.0), end=E)
    solid(f'hatch_{E}', 7, 'cartridge hatch (O-ring on the end plate)', 'SUS304', cyl('y', (0, ZC), Y(Y_EO), Y(Y_EO + T_HT), R_HT, holes=[hole_y(0, ZC, 4.0)]), end=E)
    solid(f'cable_gland_{E}', 7, 'cable feedthrough (oil-tight)', 'SUS304', cyl('y', (0, ZC), Y(Y_EO + T_HT), Y(Y_EO + T_HT + 18), 10.0, 4.0), end=E)
    solid(f'pmt_cable_{E}', 7, 'PMT cable', 'cable', cyl('y', (0, ZC), Y(yr), Y(Y_EO + T_HT + 30), 4.0), end=E,
          note='passes the rear-plate hole, hatch hole and gland')
    # end plate + oil ports (part 10, 11)
    PORTS = [(-155.0, 335.0, 'oil_fill_vent'), (155.0, 25.0, 'oil_drain')]
    solid(f'end_plate_{E}', 11, 'end plate (welded)', 'SUS304',
          box(-H, H, Y(Y_EP), Y(Y_EO), 0, HT, [hole_y(0, ZC, R_EPH)] + [hole_y(x, z, 7.0) for x, z, _ in PORTS]), end=E)
    for x, z, nm in PORTS:
        solid(f'{nm}_port_{E}', 10, nm.replace('_', ' ') + ' port', 'SUS304', cyl('y', (x, z), Y(Y_EP), Y(Y_EO + 30), 7.0, 4.0), end=E)
    solid(f'oil_vent_cap_{E}', 10, 'oil vent cap (desiccant, anti-spill)', 'SUS304', cyl('y', (-155.0, 335.0), Y(Y_EO + 30), Y(Y_EO + 60), 16.0), end=E)
    # bellows (part 8), 4 per end: LS inside, oil outside
    yb0 = Y_W0 + 35; yb1 = yb0 + B_LEN
    for k, (x, z) in enumerate(CORNERS, 1):
        solid(f'bellows_neck_{E}{k}', 8, 'bellows neck (welded through the bulkhead)', 'SUS304', cyl('y', (x, z), Y(Y_LS), Y(yb0), 9.0, 7.0), status='reference', end=E)
        solid(f'bellows_{E}{k}', 8, 'Gd-LS expansion bellows (metal)', 'SUS_bellows',
              cyl('y', (x, z), Y(yb0), Y(yb1), B_OD / 2, B_OD / 2 - 0.6), status='reference', end=E,
              note=f'convolutions OD {B_OD:.0f} / ID {B_ID:.0f}; length at mid stroke, stroke about +-70; modelled as smooth shell')
        solid(f'bellows_cap_{E}{k}', 8, 'bellows end cap (air bleed plug)', 'SUS304', cyl('y', (x, z), Y(yb1), Y(yb1 + 5), B_OD / 2), status='reference', end=E)
        solid(f'bellows_guide_{E}{k}', 8, 'bellows guide rod', 'SUS304', cyl('y', (x, z), Y(yb1 + 5), Y(Y_EP), 4.0), status='reference', end=E)

# ---------------------------------------------------------------- fluids (region minus solids)
FLU = [
    {'id': 'gdls_target', 'material': 'GdLS', 'region': box(-H, H, -Y_LS, Y_LS, 0, HT), 'minus': 'all solids inside the region'},
]
for s, E in ((-1, 'A'), (1, 'B')):
    FLU.append({'id': f'gdls_window_opening_{E}', 'material': 'GdLS', 'region': cyl('y', (0, ZC), s * Y_LS, s * Y_W0, R_OPEN), 'minus': 'none'})
    for k, (x, z) in enumerate(CORNERS, 1):
        FLU.append({'id': f'gdls_bellows_neck_{E}{k}', 'material': 'GdLS', 'region': cyl('y', (x, z), s * Y_LS, s * (Y_W0 + 35), 7.0), 'minus': 'none'})
        FLU.append({'id': f'gdls_bellows_{E}{k}', 'material': 'GdLS', 'region': cyl('y', (x, z), s * (Y_W0 + 35), s * (Y_W0 + 35 + B_LEN), B_OD / 2 - 0.6),
                    'minus': 'none', 'note': 'volume at mid stroke (changes about +-0.28 L per bellows over +-10 K)'})
    FLU.append({'id': f'oil_chamber_{E}', 'material': 'mineral_oil', 'region': box(-H, H, s * Y_W0, s * Y_EP, 0, HT - N2),
                'minus': 'all solids and Gd-LS regions inside', 'note': 'oil level at reference temperature; moves about +-10 mm over +-10 K'})
    FLU.append({'id': f'n2_space_{E}', 'material': 'N2', 'region': box(-H, H, s * Y_W0, s * Y_EP, HT - N2, HT), 'minus': 'all solids and Gd-LS regions inside'})

# ================================================================== volumes, masses, checks
def seg_area(r, d):
    """area of a circle of radius r below the line at signed distance d from the centre (d>0: line above)."""
    if d >= r: return math.pi * r * r
    if d <= -r: return 0.0
    return r * r * math.acos(-d / r) + d * math.sqrt(r * r - d * d)
def circ_in_box(cx, cz, r, x0, x1, z0, z1):
    """area of a disk inside an axis-aligned rectangle (numeric strip integration)."""
    n = 400; A = 0.0
    for i in range(n):
        z = cz - r + (i + 0.5) * 2 * r / n
        if z < z0 or z > z1: continue
        h = math.sqrt(max(r * r - (z - cz) ** 2, 0)); a, b = max(cx - h, x0), min(cx + h, x1)
        if b > a: A += (b - a) * 2 * r / n
    return A
def ax(shape): return 'xyz'.index(shape['axis'])
def vol_shape(sh):
    if sh['type'] == 'box':
        v = 1.0
        for i in range(3): v *= sh['max'][i] - sh['min'][i]
        for hl in sh.get('holes', []):
            t = sh['max'][1] - sh['min'][1]; v -= circ_in_box(hl['center'][0], hl['center'][1], hl['r'], sh['min'][0], sh['max'][0], sh['min'][2], sh['max'][2]) * t
        return v
    if sh['type'] in ('cylinder', 'tube'):
        L = sh['to'] - sh['from']; v = math.pi * (sh['r'] ** 2 - sh.get('rmin', 0.0) ** 2) * L
        for hl in sh.get('holes', []): v -= math.pi * hl['r'] ** 2 * L
        return v
    if sh['type'] == 'revolve':
        pr = sh['profile_distance_from_apex_r']; v = 0.0
        for (a0, r0), (a1, r1) in zip(pr[:-1], pr[1:]): v += math.pi * (a1 - a0) * (r0 * r0 + r0 * r1 + r1 * r1) / 3
        return abs(v)
def bbox(sh):
    if sh['type'] == 'box': return sh['min'][:], sh['max'][:]
    if sh['type'] in ('cylinder', 'tube'):
        i = ax(sh); o = [j for j in range(3) if j != i]; mn = [0.0] * 3; mx = [0.0] * 3
        mn[i], mx[i] = sh['from'], sh['to']
        for k, j in enumerate(o): mn[j], mx[j] = sh['center'][k] - sh['r'], sh['center'][k] + sh['r']
        return mn, mx
    if sh['type'] == 'revolve':
        pr = sh['profile_distance_from_apex_r']; L = max(a for a, _ in pr); R = max(r for _, r in pr)
        y0, y1 = sorted((sh['apex_y'], sh['apex_y'] + sh['direction'] * L))
        return [sh['center'][0] - R, y0, sh['center'][1] - R], [sh['center'][0] + R, y1, sh['center'][1] + R]
def inside(bb, region_bb, tol=1e-6):
    return all(bb[0][i] >= region_bb[0][i] - tol and bb[1][i] <= region_bb[1][i] + tol for i in range(3))
def overlap_box(a, b):
    return all(min(a[1][i], b[1][i]) - max(a[0][i], b[0][i]) > 1e-6 for i in range(3))

def vol_in_zband(sh, z0, z1, y0=None, y1=None):
    """volume of a solid inside the slab z0..z1 (and y0..y1 if given). Exact for boxes and y-axis cylinders/tubes; revolve assumed inside."""
    mn, mx = bbox(sh)
    ya, yb = (mn[1], mx[1]) if y0 is None else (max(mn[1], y0), min(mx[1], y1))
    if yb <= ya: return 0.0
    if sh['type'] == 'box':
        za, zb = max(mn[2], z0), min(mx[2], z1)
        if zb <= za: return 0.0
        v = (mx[0] - mn[0]) * (zb - za) * (yb - ya)
        for hl in sh.get('holes', []): v -= circ_in_box(hl['center'][0], hl['center'][1], hl['r'], mn[0], mx[0], za, zb) * (yb - ya)
        return v
    if sh['type'] in ('cylinder', 'tube') and sh['axis'] == 'y':
        cx, cz = sh['center']
        A = (seg_area(sh['r'], z1 - cz) - seg_area(sh['r'], z0 - cz)) - (seg_area(sh.get('rmin', 0), z1 - cz) - seg_area(sh.get('rmin', 0), z0 - cz) if sh.get('rmin') else 0)
        for hl in sh.get('holes', []): A -= seg_area(hl['r'], z1 - hl['center'][1]) - seg_area(hl['r'], z0 - hl['center'][1])
        return A * (yb - ya)
    if sh['type'] == 'revolve':
        return vol_shape(sh) if (mn[2] >= z0 and mx[2] <= z1) else vol_shape(sh) * max(0.0, min(mx[2], z1) - max(mn[2], z0)) / (mx[2] - mn[2])
    return vol_shape(sh) if (mn[2] >= z0 and mx[2] <= z1) else 0.0

for so in SOL:
    so['volume_cm3'] = round(vol_shape(so['shape']) / 1000, 3)
    d = MAT[so['material']]['density']
    so['mass_kg'] = 0.7 if so['material'] == 'R7081' else (round(so['volume_cm3'] * d / 1000, 3) if d else None)
    so['bbox'] = {'min': [round(v, 2) for v in bbox(so['shape'])[0]], 'max': [round(v, 2) for v in bbox(so['shape'])[1]]}
# bellows: equivalent smooth shell above; real convolutions are thinner but longer, so keep their mass as given

for fl in FLU:
    rg = fl['region']; rb = bbox(rg); v = vol_shape(rg)
    if fl['minus'] != 'none':
        if rg['type'] == 'box':
            z0, z1, y0, y1 = rb[0][2], rb[1][2], rb[0][1], rb[1][1]
            for so in SOL:
                v -= vol_in_zband(so['shape'], z0, z1, y0, y1) if overlap_box(bbox(so['shape']), rb) else 0.0
            if fl['material'] in ('mineral_oil', 'N2'):
                for f2 in FLU:
                    if f2['material'] == 'GdLS' and f2['region']['type'] in ('cylinder', 'tube') and overlap_box(bbox(f2['region']), rb):
                        v -= vol_in_zband(f2['region'], z0, z1, y0, y1)
    fl['volume_L'] = round(v / 1e6, 3)
    fl['mass_kg'] = round(v / 1e6 * MAT[fl['material']]['density'], 3)

# overlap check (bounding boxes, then exact for y-cylinder pairs and box/cylinder corner cases)
def exact_overlap(a, b):
    A, B = a['shape'], b['shape']
    if not overlap_box(bbox(A), bbox(B)): return False
    def circ(sh):
        if sh['type'] in ('cylinder', 'tube') and sh['axis'] == 'y': return sh['center'], sh['r'], sh.get('rmin', 0.0)
        if sh['type'] == 'revolve': return sh['center'], max(r for _, r in sh['profile_distance_from_apex_r']), 0.0
        return None
    ca, cb = circ(A), circ(B)
    for S_, C_ in ((A, cb), (B, ca)):                                       # a y-cylinder running through a hole of another solid
        if C_:
            for hl in S_.get('holes', []):
                if math.dist(hl['center'], C_[0]) + C_[1] <= hl['r'] + 1e-6: return False
    if ca and cb:
        d = math.dist(ca[0], cb[0])
        if d >= ca[1] + cb[1] - 1e-6: return False
        if d < 1e-6 and (ca[2] >= cb[1] - 1e-6 or cb[2] >= ca[1] - 1e-6): return False   # nested coaxial tubes
        if d + ca[1] <= cb[2] + 1e-6 or d + cb[1] <= ca[2] + 1e-6: return False         # one inside the other's bore
        return True
    for S, C in ((A, B), (B, A)):                                          # box with holes vs y-cylinder inside a hole
        cc = circ(C)
        if S['type'] == 'box' and cc:
            for hl in S.get('holes', []):
                if math.dist(hl['center'], cc[0]) + cc[1] <= hl['r'] + 1e-6: return False
            if S['type'] == 'box' and not S.get('holes'):
                (cx, cz), r = cc[0], cc[1]
                nx = min(max(cx, S['min'][0]), S['max'][0]); nz = min(max(cz, S['min'][2]), S['max'][2])
                if math.hypot(cx - nx, cz - nz) >= r - 1e-6: return False
    return True
OVL = []
for i in range(len(SOL)):
    for j in range(i + 1, len(SOL)):
        if exact_overlap(SOL[i], SOL[j]): OVL.append([SOL[i]['id'], SOL[j]['id']])

allmn = [min(s['bbox']['min'][k] for s in SOL) for k in range(3)]; allmx = [max(s['bbox']['max'][k] for s in SOL) for k in range(3)]
mass_by_mat = {}
for so in SOL:
    if so['mass_kg']: mass_by_mat[so['material']] = round(mass_by_mat.get(so['material'], 0) + so['mass_kg'], 2)
for fl in FLU: mass_by_mat[fl['material']] = round(mass_by_mat.get(fl['material'], 0) + fl['mass_kg'], 2)
gd = sum(f['volume_L'] for f in FLU if f['material'] == 'GdLS')
oil = sum(f['volume_L'] for f in FLU if f['material'] == 'mineral_oil')
doc = {
    'schema': '10md-geometry/1',
    'meta': {'title': '10MD detector module - assembled concept geometry', 'version': 'v1', 'date': '2026-11-23',
             'source': '/home/sgwon/MD/design/10MD/10MD_SPEC.md Rev.7; RFQ drawing 10MD-C-003 rev A; spec 10MD-S-001 rev A',
             'generator': 'design/10MD/scripts/make_10md_geometry_json.py',
             'units': {'length': 'mm', 'volume_solid': 'cm3', 'volume_fluid': 'L', 'mass': 'kg', 'density': 'g/cm3'},
             'frame': {'origin': 'centre of the inner bottom face of the target', 'x': 'width', 'y': 'module axis, end B at +y, end A at -y', 'z': 'up',
                       'pmt_axis': {'x': 0, 'z': ZC}},
             'status_legend': {'fixed': 'required by the spec', 'provisional': 'decided for now, to confirm', 'placeholder': "manufacturer's design, plausible value",
                               'reference': 'reference layout (manufacturer may change)', 'datasheet': 'Hamamatsu R7081 TPMH1376E', 'estimate': 'our estimate'},
             'shape_types': {'box': 'min/max corners; optional holes = through cylinders along hole.axis (centre in the other two coords x,z for axis y)',
                             'cylinder/tube': 'axis, center (the two other coords in x,y,z order), from/to along the axis, r (and rmin)',
                             'revolve': 'solid of revolution about the PMT axis; profile = (distance from apex along the axis, radius); direction = +1 towards +y'},
             'fluids': 'each fluid is its region minus every solid (and Gd-LS region) inside it; Geant4: fluid = mother volume, solids = daughters',
             'notes': ['Wall, PTFE and plate thicknesses, bolt patterns, seals and the bellows are not specified by us; values here only complete the model.',
                       'Fasteners, O-rings, welds and the bellows convolutions are not modelled.',
                       'Oil/N2 split at the reference temperature; the bellows and oil level move with temperature.']},
    'parameters': P, 'materials': MAT, 'solids': SOL, 'fluids': FLU,
    'summary': {'bounding_box_mm': {'min': allmn, 'max': allmx}, 'overall_length_mm': round(allmx[1] - allmn[1], 1),
                'shell_length_mm': 2 * Y_OUT, 'gdls_volume_L': round(gd, 2), 'mineral_oil_volume_L': round(oil, 2),
                'mass_by_material_kg': mass_by_mat, 'total_mass_kg': round(sum(mass_by_mat.values()), 1),
                'solid_count': len(SOL), 'overlaps_found': OVL}}
fn = os.path.join(OUT, '10md_geometry_v1.json')
json.dump(doc, open(fn, 'w'), ensure_ascii=False, indent=1)
print('wrote', fn, '| solids', len(SOL), '| GdLS', round(gd, 1), 'L | oil', round(oil, 1), 'L | mass', doc['summary']['total_mass_kg'], 'kg | overlaps', len(OVL))
for o in OVL: print('  overlap:', o)

# ---------------------------------------------------------------- check plot drawn only from the JSON (side view x=0 section-ish + plan)
D = json.load(open(fn))
COL = {'SUS304': '#8a929c', 'PTFE': '#e9e9e9', 'PMMA': '#9fd3ec', 'R7081': '#555a61', 'potted_base': '#333', 'mu_metal': '#6aa84f',
       'SUS_bellows': '#9b6fd1', 'cable': '#111', 'GdLS': '#d3e5f8', 'mineral_oil': '#fbf0c9', 'N2': '#ffffff'}
def view(sh, kind):
    """returns svg element for the projection: kind 'side' (y horizontal, z up) or 'plan' (y horizontal, x up)."""
    mn, mx = bbox(sh)
    i2 = 2 if kind == 'side' else 0
    if sh['type'] == 'revolve':
        pr = sh['profile_distance_from_apex_r']; pts = [(sh['apex_y'] + sh['direction'] * a, (sh['center'][1] if kind == 'side' else sh['center'][0]) + r) for a, r in pr]
        pts += [(sh['apex_y'] + sh['direction'] * a, (sh['center'][1] if kind == 'side' else sh['center'][0]) - r) for a, r in reversed(pr)]
        return ('poly', pts)
    return ('rect', mn[1], mx[1], mn[i2], mx[i2])
W, Hh = 3000, 1400; S = 1.0; ox = 1500; oy_side = 520; oy_plan = 1120
el = [f'<rect width="{W}" height="{Hh}" fill="white"/>']
def emit(item, color, oy, alpha=1.0, stroke='#222'):
    if item[0] == 'rect':
        _, y0, y1, a0, a1 = item
        el.append(f'<rect x="{ox + y0 * S:.1f}" y="{oy - a1 * S:.1f}" width="{(y1 - y0) * S:.1f}" height="{(a1 - a0) * S:.1f}" fill="{color}" fill-opacity="{alpha}" stroke="{stroke}" stroke-width="0.6"/>')
    else:
        el.append('<polygon points="' + ' '.join(f'{ox + y * S:.1f},{oy - a * S:.1f}' for y, a in item[1]) + f'" fill="{color}" fill-opacity="{alpha}" stroke="{stroke}" stroke-width="0.6"/>')
for kind, oy, z0 in (('side', oy_side, 0), ('plan', oy_plan, -180)):
    for fl in D['fluids']: emit(view(fl['region'], kind), COL[fl['material']], oy, 1.0, 'none')
    for so in D['solids']:
        sh = so['shape']
        if kind == 'side' and so['id'].startswith(('body_side', 'cartridge_rod')): continue
        if kind == 'plan' and so['id'].startswith(('target_lid', 'chamber_lid', 'ptfe_lid', 'ls_fill', 'body_bottom', 'ptfe_bottom')): continue
        emit(view(sh, kind), COL[so['material']], oy, 0.85)
el.append(f'<text x="40" y="60" font-family="NanumGothic" font-size="34">10md_geometry_v1.json 확인용 투영 (위: 옆에서, 아래: 위에서). 단위 mm, 1 px = 1 mm</text>')
el.append(f'<text x="40" y="1380" font-family="NanumGothic" font-size="26">고체 {len(SOL)}개, Gd-LS {gd:.1f} L, 미네랄 오일 {oil:.1f} L (양 끝 합), 총 질량 {doc["summary"]["total_mass_kg"]} kg, 겹침 {len(OVL)}건</text>')
svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{Hh}" viewBox="0 0 {W} {Hh}">' + ''.join(el) + '</svg>'
sp = os.path.join(OUT, '_check.svg'); open(sp, 'w').write(svg)
subprocess.run(['rsvg-convert', '-o', os.path.join(OUT, '10md_geometry_v1_check.png'), sp], check=True); os.remove(sp)
