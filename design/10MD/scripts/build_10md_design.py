# 10MD module, detailed from the user's rough 10md_design.blend (2026-11-18).
#   blender -b --factory-startup --python build_10md_design.py -- OUT_DIR BLEND_OUT
#
# User concept (kept): one long SUS "tube" = U channel (bottom + 2 sides) closed by a lid;
# PTFE plates bolted densely to every Gd-LS face incl. the lid; a PMT chamber at each end
# holds a 10" PMT and is separated from the target by an acrylic plate.
# Same frame as the user file: metres, module axis along Y, Z up, origin = centre of the
# inner bottom face (inner 360 x 360, acrylic boundary at |y| = 1.0 m, end walls at |y| = 1.4 m).
#
# Additions in this model (all dimensions in mm in the code):
#  shell   U channel = one 2 mm sheet bent twice (inner R4, no long bottom seams), side walls run
#          LIP mm above the lid. Lids are trays with up-turned lips, closed by outside edge welds at
#          z = 377 (17 mm away from the PTFE). Three lids: target (2.0 m) + two chamber lids.
#          12 mm SUS bulkheads at |y| = 1000-1012 carry the window; 10 mm end plates with a PMT hatch.
#  PTFE    5 mm plates (user value), 2 segments per face, on CD-welded M5 studs (no wall
#          penetration), 3 rows x 110 mm pitch, round hole at each segment centre, slots elsewhere,
#          shoulder washer + nut. Top-hat PTFE end mask (aperture r 125 = RAT model) on bulkhead studs.
#  window  acrylic 20 mm plate + light-guide boss (cup = RAT 10" stack: 20 mm acrylic at apex,
#          3 mm gel), on the DRY side of the bulkhead: O-ring r 142 on the bulkhead dry face,
#          8 mm SUS clamp frame, 16 x M6 studs. Corner chamfers + centre notches leave room
#          for the service penetrations.
#  chamber dry, N2-purged. R7081 + mu-metal + PE centring ring, rear plate on 4 tie rods,
#          3 preload springs. Two FEP expansion bags in perforated SUS sleeves (top corners).
#  services vent hole at the top centre and fill/drain hole at the bottom centre of each bulkhead,
#          piped in the chamber to end-plate corner fittings; two dry 1/4" calibration tubes along the
#          TR and BL target corners, end to end.
import bpy, bmesh, math, sys
from mathutils import Matrix, Vector

argv = sys.argv[sys.argv.index('--') + 1:]
OUT_DIR, BLEND_OUT = argv[0], argv[1]
U = 1e-3

# ---------------------------------------------------------------- dimensions (mm)
H = 180.0; HT = 360.0; ZC = 180.0; TS = 2.0; RB = 4.0
LIP = 15.0; ZTOP = HT + TS + LIP                 # 377: top of walls / lips / weld seams
TP = 5.0                                         # PTFE thickness (user value)
Y_LS = 1000.0; T_BH = 12.0; Y_BD = Y_LS + T_BH   # bulkhead 1000..1012
T_ACR = 20.0; Y_AD = Y_BD + T_ACR                # acrylic 1012..1032
T_CF = 8.0; Y_CF = Y_AD + T_CF                   # clamp frame 1032..1040
Y_EP = 1400.0; T_EP = 10.0; Y_EO = Y_EP + T_EP   # end plate 1400..1410
T_HT = 6.0; Y_HT0 = Y_EO + 1.0; Y_HT1 = Y_HT0 + T_HT
Y_MASK = Y_LS - TP                               # 995
R_BORE = 130.0; R_AP = 125.0; R_COL = 129.0
R_OR = 142.0; OR_R = 1.75
A_HALF = 175.0; CHAMF = 313.0; NW = 12.0; ND = 163.0
CF_IN = 146.0; R_BOSS = 140.0
X_APEX = Y_AD; X_GL = X_APEX + 3.0; X_EQ = X_GL + 96.7
R_EPB = 152.0; R_HB = 163.0; R_HATCH = 172.0
R_MU0, R_MU1 = 147.0, 148.5
CAL = [(165.0, 345.0), (-165.0, 15.0)]          # dry calibration tubes (x, z)
V_FIT = (-165.0, 345.0); F_FIT = (165.0, 15.0)   # end-plate fittings: vent, fill
BAGS = [(-135.0, 315.0), (135.0, 315.0)]; R_BAG = 33.0
TUBE_R = 3.175
SEG = [(-995.0, -0.5), (0.5, 995.0)]             # PTFE segments along y
ROWS = (-120.0, 0.0, 120.0)
PITCH = 110.0; NAX = 4                           # 9 studs per row per segment

for o in list(bpy.data.objects): bpy.data.objects.remove(o, do_unlink=True)
sc = bpy.context.scene
sc.unit_settings.system = 'METRIC'; sc.unit_settings.scale_length = 1.0; sc.unit_settings.length_unit = 'MILLIMETERS'

COLS = {}
def coll(name, parent=None):
    if name not in COLS:
        c = bpy.data.collections.new(name)
        (COLS[parent] if parent else sc.collection).children.link(c); COLS[name] = c
    return COLS[name]
coll('MODEL')
for n in ('01_shell', '02_welds', '03_ptfe', '04_window', '05_pmt_chamber', '06_services'):
    coll(n, 'MODEL')

SUS = (0.62, 0.65, 0.70, 1); SUSD = (0.47, 0.50, 0.56, 1); BOLT = (0.30, 0.31, 0.34, 1)
PTFEC = (0.97, 0.97, 0.97, 1); ACRC = (0.74, 0.90, 0.97, 1); GELC = (0.96, 0.70, 0.42, 1)
PMTC = (0.27, 0.29, 0.32, 1); LSC = (0.62, 0.77, 0.94, 1); BLK = (0.05, 0.05, 0.05, 1)
MUC = (0.42, 0.66, 0.31, 1); PEC = (0.95, 0.91, 0.65, 1); SPRC = (0.75, 0.12, 0.12, 1)
WELD = (0.90, 0.42, 0.08, 1); BAGC = (0.98, 0.80, 0.35, 1); RED = (0.80, 0.10, 0.10, 1)
TUBEC = (0.50, 0.35, 0.70, 1); VALC = (0.15, 0.45, 0.85, 1)
DENS = {'SUS': 7.93, 'PTFE': 2.2, 'ACR': 1.19, 'GEL': 0.97, 'MU': 8.7, 'PE': 0.95, 'FEP': 2.15,
        'PMT': 1.0, 'TUBE': 7.93, 'BAG': 0.43, 'NONE': 0.0}   # BAG: FEP bag half full of Gd-LS
MATS = {}

# ---------------------------------------------------------------- bmesh helpers (mm)
def add_box(bm, x0, x1, y0, y1, z0, z1):
    r = bmesh.ops.create_cube(bm, size=1.0)
    for v in r['verts']:
        v.co = Vector(((x0 + x1) / 2 + v.co.x * (x1 - x0), (y0 + y1) / 2 + v.co.y * (y1 - y0), (z0 + z1) / 2 + v.co.z * (z1 - z0)))

def add_cyl(bm, p0, p1, r, segs=24):
    p0 = Vector(p0); p1 = Vector(p1); d = p1 - p0
    M = Matrix.Translation((p0 + p1) / 2) @ d.to_track_quat('Z', 'Y').to_matrix().to_4x4()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs, radius1=r, radius2=r, depth=d.length, matrix=M)

def add_sphere(bm, p, r):
    bmesh.ops.create_uvsphere(bm, u_segments=12, v_segments=8, radius=r, matrix=Matrix.Translation(Vector(p)))

def add_prism_y(bm, poly, y0, y1):
    f = bm.faces.new([bm.verts.new((x, y0, z)) for x, z in poly])
    r = bmesh.ops.extrude_face_region(bm, geom=[f])
    for v in [e for e in r['geom'] if isinstance(e, bmesh.types.BMVert)]: v.co.y = y1

def add_rev(bm, prof, cx=0.0, cz=ZC, segs=96):
    """Solid of revolution about the axis (cx, *, cz) parallel to Y; prof = closed loop of (y, r)."""
    vs = [bm.verts.new((cx, a, cz + r)) for a, r in prof]
    es = [bm.edges.new((vs[i], vs[(i + 1) % len(vs)])) for i in range(len(vs))]
    bmesh.ops.spin(bm, geom=vs + es, cent=(cx, 0, cz), axis=(0, 1, 0), angle=2 * math.pi, steps=segs, use_merge=True)

def add_ann(bm, cx, cz, y0, y1, r0, r1, segs=96):
    add_rev(bm, [(y0, r0), (y1, r0), (y1, r1), (y0, r1)], cx, cz, segs)

def add_poly_tube(bm, pts, r=TUBE_R):
    for a, b in zip(pts[:-1], pts[1:]): add_cyl(bm, a, b, r, 12)
    for p in pts[1:-1]: add_sphere(bm, p, r)

def arc(cx, cz, r, a0, a1, n=8):
    return [(cx + r * math.cos(a0 + (a1 - a0) * i / n), cz + r * math.sin(a0 + (a1 - a0) * i / n)) for i in range(n + 1)]

def make(name, bm, color, col, mat='SUS', merge=True):
    if merge: bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-3)
    bmesh.ops.dissolve_degenerate(bm, dist=1e-4, edges=bm.edges)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bmesh.ops.scale(bm, vec=(U, U, U), verts=bm.verts)
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    ob = bpy.data.objects.new(name, me); ob.color = color; coll(col).objects.link(ob); ob['mat'] = mat
    return ob

def bm_of(fn, *a, **k):
    bm = bmesh.new(); fn(bm, *a, **k); return bm

def boolean(ob, cutter_bm, op='DIFFERENCE'):
    cut = make('_cut', cutter_bm, BLK, 'tmp', 'NONE')
    m = ob.modifiers.new('b', 'BOOLEAN'); m.object = cut; m.operation = op; m.solver = 'EXACT'; m.use_self = True; m.use_hole_tolerant = True
    dg = bpy.context.evaluated_depsgraph_get(); dg.update()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
    ob.modifiers.remove(m); old = ob.data; ob.data = me; bpy.data.meshes.remove(old)
    bpy.data.objects.remove(cut, do_unlink=True)
    return ob

def stud_bm(bm, p, n, r_st, l_st, t_pl, r_w=None, t_w=1.5, t_n=None):
    """Welded stud at p (on the steel surface) along unit normal n, through a t_pl plate, washer + hex nut."""
    p = Vector(p); n = Vector(n)
    r_w = r_w or 2 * r_st; t_n = t_n or 0.8 * 2 * r_st
    add_cyl(bm, p, p + n * l_st, r_st, 10)
    add_cyl(bm, p + n * t_pl, p + n * (t_pl + t_w), r_w, 16)
    add_cyl(bm, p + n * (t_pl + t_w), p + n * (t_pl + t_w + t_n), r_st * 1.85, 6)

def slot_cutter(bm, p, n, along, half, r, depth):
    """Stadium-shaped hole (half-length `half` along unit vector `along`) through a plate."""
    p = Vector(p); n = Vector(n); a = Vector(along)
    for s in (-1, 1): add_cyl(bm, p + a * s * half - n * 1, p + a * s * half + n * (depth + 1), r, 16)
    if half > 0.05:
        w = n.cross(a)
        c = p + n * (depth / 2)
        verts = []
        for sa in (-1, 1):
            for sw in (-1, 1):
                for sn in (-1, 1):
                    verts.append(c + a * sa * half + w * sw * r + n * sn * (depth / 2 + 1))
        bmesh.ops.convex_hull(bm, input=[bm.verts.new(v) for v in verts])

# ---------------------------------------------------------------- R7081 profile (RAT)
ZE = [96.7, 40.0, 0.0, -40.0, -90.0, -142.0]; RE = [0.0, 111.0, 130.0, 111.0, 42.25, 42.25]; ZO = [-40.0, 0.0, 0.0, 40.0, -142.0]
def rho(z):
    for i in range(5):
        if z > ZE[i] or z < ZE[i + 1]: continue
        if RE[i] == RE[i + 1]: return RE[i]
        a = ((ZE[i + 1] - ZE[i]) * (ZE[i + 1] + ZE[i] - 2 * ZO[i]) / (RE[i + 1] - RE[i]) + RE[i + 1] + RE[i]) / 2
        b2 = (ZE[i] - ZO[i]) ** 2 + (RE[i] - a) ** 2
        return a + math.sqrt(max(b2 - (z - ZO[i]) ** 2, 0.0))
    return 0.0
cup = []; z = 0.0
while z < 99.7:
    r = 0.0
    for k in range(-6, 7):
        dz = 3.0 * k / 6
        if 0 <= z + dz <= 96.7: r = max(r, rho(z + dz) + math.sqrt(9 - dz * dz))
    cup.append((X_EQ - z, r)); z += 1.0
cup.append((X_APEX, 0.0))

# ================================================================ SHELL
OUTER = [(-180, ZTOP), (-182, ZTOP)] + arc(-176, 4, 6, math.pi, 1.5 * math.pi) + arc(176, 4, 6, 1.5 * math.pi, 2 * math.pi) \
    + [(182, ZTOP), (180, ZTOP)] + arc(176, 4, 4, 2 * math.pi, 1.5 * math.pi) + arc(-176, 4, 4, 1.5 * math.pi, math.pi)
INNER = [(-180, ZTOP)] + arc(-176, 4, 4, math.pi, 1.5 * math.pi) + arc(176, 4, 4, 1.5 * math.pi, 2 * math.pi) + [(180, ZTOP)]
make('shell_U_channel_2mm', bm_of(add_prism_y, OUTER, -Y_EO, Y_EO), SUS, '01_shell')

TRAY = [(-180, HT), (180, HT), (180, ZTOP), (178, ZTOP), (178, HT + TS), (-178, HT + TS), (-178, ZTOP), (-180, ZTOP)]
def lid(name, y0, y1):
    bm = bmesh.new(); add_prism_y(bm, TRAY, y0, y1)
    add_box(bm, -178, 178, y0, y0 + 2, HT + TS, ZTOP); add_box(bm, -178, 178, y1 - 2, y1, HT + TS, ZTOP)
    return make(name, bm, SUS, '01_shell', merge=False)
LID_T = lid('lid_target_2mm', -Y_LS, Y_LS)
LID_CA = lid('lid_chamber_A', -Y_EP, -Y_BD); LID_CB = lid('lid_chamber_B', Y_BD, Y_EP)

def bulkhead(name, s):
    ob = make(name, bm_of(add_prism_y, INNER, Y_LS, Y_BD), SUSD, '01_shell')
    bm = bmesh.new()
    add_cyl(bm, (0, Y_LS - 1, ZC), (0, Y_BD + 1, ZC), R_BORE, 96)
    add_ann(bm, 0, ZC, Y_BD - 3.3, Y_BD + 1, R_OR - 2.4, R_OR + 2.4)                 # O-ring groove (dry face)
    for x, zz, r in ((0, 352, 3.0), (0, 8, 3.0), (CAL[0][0], CAL[0][1], 3.4), (CAL[1][0], CAL[1][1], 3.4)):
        add_cyl(bm, (x, Y_LS - 1, zz), (x, Y_BD + 1, zz), r, 16)
    boolean(ob, bm)
    if s < 0: mirror_y(ob)
    return ob

def endplate(name, s):
    ob = make(name, bm_of(add_prism_y, INNER, Y_EP, Y_EO), SUSD, '01_shell')
    bm = bmesh.new(); add_cyl(bm, (0, Y_EP - 1, ZC), (0, Y_EO + 1, ZC), R_EPB, 96)
    for k in range(12):
        a = math.radians(15 + 30 * k); add_cyl(bm, (R_HB * math.cos(a), Y_EP - 1, ZC + R_HB * math.sin(a)), (R_HB * math.cos(a), Y_EO + 1, ZC + R_HB * math.sin(a)), 3.0, 12)
    for x, zz in (V_FIT, F_FIT, CAL[0], CAL[1]): add_cyl(bm, (x, Y_EP - 1, zz), (x, Y_EO + 1, zz), 7.0, 16)
    boolean(ob, bm)
    if s < 0: mirror_y(ob)
    return ob

def mirror_y(ob):
    me = ob.data
    me.transform(Matrix.Scale(-1, 4, (0, 1, 0)))
    bm = bmesh.new(); bm.from_mesh(me); bmesh.ops.reverse_faces(bm, faces=bm.faces); bm.to_mesh(me); bm.free(); me.update()

def cleanup_tmp():
    c = COLS.pop('tmp', None)
    if c is not None:
        for o in list(c.objects): bpy.data.objects.remove(o, do_unlink=True)
        bpy.data.collections.remove(c)

# ================================================================ PTFE + studs (target)
def ptfe_face(tag, face):
    """face in bottom/lid/left/right. Returns the plate objects; studs are merged per face."""
    plates = []; st = bmesh.new()
    for i, (y0, y1) in enumerate(SEG):
        yc = (y0 + y1) / 2
        bm = bmesh.new()
        if face == 'bottom': add_box(bm, -A_HALF, A_HALF, y0, y1, 0, TP)
        elif face == 'lid': add_box(bm, -A_HALF, A_HALF, y0, y1, HT - TP, HT)
        else:
            sx = 1 if face == 'right' else -1
            poly = [(175, 0)] + arc(176, 4, 4, 1.5 * math.pi, 2 * math.pi) + [(180, HT), (175, HT)]
            if sx < 0: poly = [(-x, zz) for x, zz in reversed(poly)]
            add_prism_y(bm, poly, y0, y1)
        ob = make(f'ptfe_{face}_seg{i + 1}', bm, PTFEC, '03_ptfe', 'PTFE')
        cut = bmesh.new()
        for row in ROWS:
            for k in range(-NAX, NAX + 1):
                yy = yc + k * PITCH
                half = 0.0 if k == 0 else 0.6 + 0.004 * abs(k * PITCH)   # slot grows with distance from the fixed hole
                if face == 'bottom': p, n = (row, yy, 0), (0, 0, 1)
                elif face == 'lid': p, n = (row, yy, HT), (0, 0, -1)
                elif face == 'right': p, n = (180, yy, ZC + row), (-1, 0, 0)
                else: p, n = (-180, yy, ZC + row), (1, 0, 0)
                slot_cutter(cut, p, n, (0, 1, 0), half, 3.0, TP)
                stud_bm(st, p, n, 2.5, TP + 1.5 + 4.0 + 1.5, TP)
        boolean(ob, cut); plates.append(ob)
    make(f'studs_M5_{face}', st, BOLT, '03_ptfe', 'SUS')
    return plates
PT = {f: ptfe_face('t', f) for f in ('bottom', 'lid', 'left', 'right')}

# calibration-tube clips (PTFE) at y = +-250, +-750
for i, (cx, cz) in enumerate(CAL):
    bm = bmesh.new()
    for yy in (-750, -250, 250, 750):
        if cz > ZC: add_box(bm, 157, A_HALF, yy - 10, yy + 10, 337, HT - TP)
        else: add_box(bm, -A_HALF, -157, yy - 10, yy + 10, TP, 23)
    ob = make(f'ptfe_cal_clips_{i + 1}', bm, PTFEC, '03_ptfe', 'PTFE')
    boolean(ob, bm_of(add_cyl, (cx, -1000, cz), (cx, 1000, cz), TUBE_R + 0.3, 16))

# ================================================================ one end (built at +y, mirrored for A)
MASK_POLY = [(175, 5), (175, 355), (NW, 355), (NW, 343), (-NW, 343), (-NW, 355), (-175, 355), (-175, 5), (-NW, 5), (-NW, 17), (NW, 17), (NW, 5)]
ACR_REL = [(175, -138), (175, 138), (138, 175), (NW, 175), (NW, ND), (-NW, ND), (-NW, 175), (-138, 175), (-175, 138),
           (-175, -138), (-138, -175), (-NW, -175), (-NW, -ND), (NW, -ND), (NW, -175), (138, -175)]
ACR_POLY = [(x, ZC + zr) for x, zr in ACR_REL]
WSTUD = [(sx * 160, sz * 70) for sx in (1, -1) for sz in (1, -1)] + [(sx * 160, sz * 140) for sx in (1, -1) for sz in (1, -1)] \
    + [(sx * 70, sz * 160) for sx in (1, -1) for sz in (1, -1)] + [(sx * 140, sz * 160) for sx in (1, -1) for sz in (1, -1)]
MSTUD = [(sx * 160, sz * 60) for sx in (1, -1) for sz in (1, -1)] + [(sx * 60, sz * 160) for sx in (1, -1) for sz in (1, -1)]

def build_end(E, s):
    """E = 'A' or 'B'; all geometry built at +y then mirrored when s < 0."""
    objs = []
    def mk(name, bm, color, col, mat='SUS', merge=True):
        ob = make(f'{name}_{E}', bm, color, col, mat, merge); objs.append(ob); return ob
    objs.append(bulkhead(f'bulkhead_12mm_{E}', 1)); objs.append(endplate(f'end_plate_10mm_{E}', 1))
    # --- PTFE top-hat end mask on the bulkhead LS face
    bm = bmesh.new(); add_prism_y(bm, MASK_POLY, Y_MASK, Y_LS); add_ann(bm, 0, ZC, Y_LS - 0.5, Y_BD - 1, R_AP, R_COL)
    m = mk('ptfe_end_mask_5mm', bm, PTFEC, '03_ptfe', 'PTFE', merge=False)
    cut = bmesh.new(); add_cyl(cut, (0, Y_MASK - 1, ZC), (0, Y_LS + 0.2, ZC), R_AP, 96)
    for x, zr in MSTUD: add_cyl(cut, (x, Y_MASK - 1, ZC + zr), (x, Y_LS + 1, ZC + zr), 3.0, 12)
    for x, zz in CAL: add_cyl(cut, (x, Y_MASK - 1, zz), (x, Y_LS + 1, zz), 4.0, 12)
    boolean(m, cut)
    st = bmesh.new()
    for x, zr in MSTUD: stud_bm(st, (x, Y_LS, ZC + zr), (0, -1, 0), 2.5, TP + 7, TP)
    mk('studs_M5_mask', st, BOLT, '03_ptfe')
    # --- window: acrylic plate + light-guide boss, O-ring, clamp frame, M6 studs
    acr = mk('acrylic_window_20mm', bm_of(add_prism_y, ACR_POLY, Y_BD, Y_AD), ACRC, '04_window', 'ACR')
    cut = bmesh.new()
    for x, zr in WSTUD: add_cyl(cut, (x, Y_BD - 1, ZC + zr), (x, Y_AD + 1, ZC + zr), 3.4, 12)
    boolean(acr, cut)
    mk('acrylic_lightguide_boss', bm_of(add_rev, [(Y_AD, R_BOSS), (X_EQ, R_BOSS)] + cup[:-1] + [(Y_AD, 0.0)]), ACRC, '04_window', 'ACR')
    gel = [(x, r) for x, r in cup] + [(X_EQ - zz, rho(zz)) for zz in reversed([0.5 * i for i in range(0, 194)])]
    mk('optical_gel_3mm', bm_of(add_rev, list(reversed(gel))), GELC, '04_window', 'GEL')
    bm = bmesh.new(); add_rev(bm, [(Y_BD - 1.55 + OR_R * math.cos(t), R_OR + OR_R * math.sin(t)) for t in [2 * math.pi * i / 16 for i in range(16)]])
    mk('oring_FKM_r142', bm, BLK, '04_window', 'NONE')
    cf = mk('clamp_frame_8mm', bm_of(add_prism_y, ACR_POLY, Y_AD, Y_CF), SUSD, '04_window')
    cut = bmesh.new(); add_box(cut, -CF_IN, CF_IN, Y_AD - 1, Y_CF + 1, ZC - CF_IN, ZC + CF_IN)
    for x, zr in WSTUD: add_cyl(cut, (x, Y_AD - 1, ZC + zr), (x, Y_CF + 1, ZC + zr), 3.4, 12)
    boolean(cf, cut)
    st = bmesh.new()
    for x, zr in WSTUD: stud_bm(st, (x, Y_BD, ZC + zr), (0, 1, 0), 3.0, T_ACR + T_CF + 1.5 + 5 + 2, T_ACR + T_CF, t_n=5.0)
    mk('studs_M6_window', st, BOLT, '04_window')
    # --- PMT
    bulb = [(X_EQ - zz, rho(zz)) for zz in [96.7 - 0.5 * i for i in range(0, 478)]] + [(X_EQ + 142, 0.0)]
    mk('PMT_R7081', bm_of(add_rev, bulb), PMTC, '05_pmt_chamber', 'NONE')
    mk('PMT_base', bm_of(add_cyl, (0, X_EQ + 142, ZC), (0, X_EQ + 200, ZC), 40.0, 48), (0.2, 0.2, 0.2, 1), '05_pmt_chamber', 'NONE')
    # PMT cartridge: everything here passes through the end-plate bore (r 152) so a PMT can be
    # swapped through the hatch. Mu-metal tube runs from the light-guide boss to the end plate,
    # held by a PE collar on the boss (front) and a PE bushing in the end-plate bore (rear).
    # The PMT sits in it on a PE spider ring; 3 springs between a base cup and the hatch give the
    # optical-coupling preload (hatch = spring seat, no separate rear plate or tie rods).
    mk('mu_metal', bm_of(add_ann, 0, ZC, Y_CF + 2, Y_EP + 8, R_MU0, R_MU1), MUC, '05_pmt_chamber', 'MU')
    bm = bmesh.new()
    add_ann(bm, 0, ZC, Y_CF + 5, Y_CF + 25, R_BOSS + 0.3, R_MU0)          # front collar on the boss
    add_ann(bm, 0, ZC, 1150, 1170, 123, R_MU0)                            # spider ring behind the equator
    add_ann(bm, 0, ZC, Y_EP, Y_EO, R_MU1, R_EPB)                          # rear bushing in the end-plate bore
    mk('PE_support_rings', bm, PEC, '05_pmt_chamber', 'PE', merge=False)
    Y_CUP = X_EQ + 200
    mk('PMT_spring_cup', bm_of(add_ann, 0, ZC, Y_CUP, Y_CUP + 4, 10, 45), PEC, '05_pmt_chamber', 'PE')
    sp = bmesh.new()
    for k in range(3):
        a0 = math.radians(90 + 120 * k); cx, cz = 30 * math.cos(a0), ZC + 30 * math.sin(a0)
        pts = []; n_t = 9
        for i in range(n_t * 16 + 1):
            t = 2 * math.pi * i / 16
            pts.append((cx + 6 * math.cos(t), Y_CUP + 4 + (Y_HT0 - Y_CUP - 4) * i / (n_t * 16), cz + 6 * math.sin(t)))
        for a_, b_ in zip(pts[:-1], pts[1:]): add_cyl(sp, a_, b_, 1.0, 6)
    mk('PMT_preload_springs', sp, SPRC, '05_pmt_chamber', merge=False)
    mk('PMT_cable', bm_of(add_cyl, (0, X_EQ + 200, ZC), (0, Y_HT1 + 22, ZC), 4.0, 16), BLK, '05_pmt_chamber', 'NONE')
    # --- hatch (dry side, light-tight EPDM gasket), bolts, gland, N2 purge
    bm = bmesh.new(); add_ann(bm, 0, ZC, Y_EO, Y_HT0, 155, 170); mk('hatch_gasket_EPDM', bm, BLK, '01_shell', 'NONE')
    ht = mk('PMT_hatch_6mm', bm_of(add_cyl, (0, Y_HT0, ZC), (0, Y_HT1, ZC), R_HATCH, 96), SUSD, '01_shell')
    cut = bmesh.new(); add_cyl(cut, (0, Y_HT0 - 1, ZC), (0, Y_HT1 + 1, ZC), 10, 24)
    boolean(ht, cut)
    bm = bmesh.new()
    for k in range(12):
        a = math.radians(15 + 30 * k); x, zz = R_HB * math.cos(a), ZC + R_HB * math.sin(a)
        add_cyl(bm, (x, Y_EP + 2, zz), (x, Y_HT1, zz), 3.0, 10); add_cyl(bm, (x, Y_HT1, zz), (x, Y_HT1 + 4, zz), 5.0, 6)
    mk('hatch_bolts_M6x12', bm, BOLT, '01_shell')
    bm = bmesh.new(); add_cyl(bm, (0, Y_HT1, ZC), (0, Y_HT1 + 18, ZC), 12, 6); add_cyl(bm, (0, Y_HT0, ZC), (0, Y_HT1 + 24, ZC), 7, 16)
    add_cyl(bm, (90, Y_HT0, ZC + 90), (90, Y_HT1 + 14, ZC + 90), 4, 12); add_cyl(bm, (90, Y_HT1, ZC + 90), (90, Y_HT1 + 6, ZC + 90), 7, 6)
    add_cyl(bm, (-90, Y_HT0, ZC + 90), (-90, Y_HT1 + 14, ZC + 90), 4, 12); add_cyl(bm, (-90, Y_HT1, ZC + 90), (-90, Y_HT1 + 6, ZC + 90), 7, 6)
    mk('cable_gland_N2_ports', bm, BOLT, '01_shell', merge=False)
    # --- expansion bags (FEP) in perforated SUS sleeves + brackets
    bm = bmesh.new(); sl = bmesh.new(); cut = bmesh.new(); br = bmesh.new(); cap = bmesh.new()
    for cx, cz in BAGS:
        add_cyl(bm, (cx, 1064, cz), (cx, 1354, cz), 29.0, 32)
        add_ann(sl, cx, cz, 1058, 1362, R_BAG - 1.2, R_BAG, 48)
        add_cyl(cap, (cx, 1056, cz), (cx, 1058, cz), R_BAG, 48); add_cyl(cap, (cx, 1362, cz), (cx, 1364, cz), R_BAG, 48)
        for j in range(9):
            for a in (0, 60, 120, 180, 240, 300):
                t = math.radians(a + 30 * (j % 2)); d = Vector((math.cos(t), 0, math.sin(t)))
                c = Vector((cx, 1080 + 32 * j, cz))
                add_cyl(cut, c + d * (R_BAG - 4), c + d * (R_BAG + 2), 5.0, 12)
        sx = 1 if cx > 0 else -1
        for yy in (1100, 1320):
            add_box(br, min(sx * (R_BAG + abs(cx) - 2), sx * 180), max(sx * (R_BAG + abs(cx) - 2), sx * 180), yy, yy + 3, cz - 12, cz + 12)
    mk('expansion_bag_FEP', bm, BAGC, '06_services', 'BAG')
    mk('bag_sleeve_caps', cap, SUS, '06_services', merge=False)
    slv = mk('bag_sleeve_perforated', sl, SUS, '06_services', merge=False); boolean(slv, cut)
    mk('bag_brackets', br, SUSD, '06_services', merge=False)
    # --- service lines in the chamber: vent (top centre -> manifold -> bags + V fitting), fill (bottom centre -> F fitting)
    bm = bmesh.new()
    add_poly_tube(bm, [(0, Y_LS + 6, 352), (0, 1048, 352), (V_FIT[0], 1048, 352), (V_FIT[0], 1062, V_FIT[1]), (V_FIT[0], Y_EO + 20, V_FIT[1])])
    add_poly_tube(bm, [(0, 1048, 352), (BAGS[1][0], 1048, 352), (BAGS[1][0], 1052, 350)])
    for cx, cz in BAGS: add_poly_tube(bm, [(cx, 1048, 352), (cx, 1052, 350), (cx, 1056, cz + 8)])
    add_poly_tube(bm, [(0, Y_LS + 6, 8), (0, 1048, 8), (150, 1048, 8), (F_FIT[0], 1062, F_FIT[1]), (F_FIT[0], Y_EO + 20, F_FIT[1])])
    mk('vent_fill_lines_quarter_inch', bm, TUBEC, '06_services', 'TUBE', merge=False)
    # --- end-plate fittings (bulkhead unions) + external valves / caps
    bm = bmesh.new(); vb = bmesh.new()
    for x, zz in (V_FIT, F_FIT, CAL[0], CAL[1]):
        add_cyl(bm, (x, Y_EP - 8, zz), (x, Y_EO + 18, zz), 6.5, 16)
        add_cyl(bm, (x, Y_EP - 6, zz), (x, Y_EP, zz), 9.0, 6); add_cyl(bm, (x, Y_EO, zz), (x, Y_EO + 6, zz), 9.0, 6)
    for x, zz in (V_FIT, F_FIT):
        add_box(vb, x - 11, x + 11, Y_EO + 18, Y_EO + 46, zz - 11, zz + 11)
        hz = -1 if zz > ZC else 1
        add_cyl(vb, (x, Y_EO + 32, zz + hz * 11), (x, Y_EO + 32, zz + hz * 19), 3, 8)
        add_box(vb, x - 3, x + 3, Y_EO + 29, Y_EO + 35, min(zz + hz * 19, zz + hz * 50), max(zz + hz * 19, zz + hz * 50))  # lever
        add_cyl(vb, (x, Y_EO + 46, zz), (x, Y_EO + 58, zz), 6.5, 16)
    for x, zz in CAL: add_cyl(bm, (x, Y_EO + 18, zz), (x, Y_EO + 28, zz), 8.0, 6)
    mk('fittings_bulkhead_unions', bm, BOLT, '06_services', merge=False)
    mk('valves_vent_fill', vb, VALC, '06_services', merge=False)
    if s < 0:
        for ob in objs: mirror_y(ob)
    return objs

END_B = build_end('B', 1)
END_A = build_end('A', -1)

# ---------------------------------------------------------------- calibration tubes (end to end)
bm = bmesh.new()
for x, zz in CAL: add_cyl(bm, (x, -(Y_EO + 30), zz), (x, Y_EO + 30, zz), TUBE_R, 16)
make('calibration_tubes_dry_quarter_inch', bm, TUBEC, '06_services', 'TUBE', merge=False)

# ---------------------------------------------------------------- weld seams (outside edge welds + end-plate joints)
bm = bmesh.new()
for sx in (1, -1): add_cyl(bm, (sx * 180, -Y_EO, ZTOP), (sx * 180, Y_EO, ZTOP), 1.8, 10)
for yy in (-Y_LS, Y_LS, -Y_BD, Y_BD, -Y_EP, Y_EP): add_cyl(bm, (-180, yy, ZTOP), (180, yy, ZTOP), 1.8, 10)
for sy in (1, -1):
    for sx in (1, -1): add_cyl(bm, (sx * 180, sy * Y_EO, 4), (sx * 180, sy * Y_EO, ZTOP), 1.6, 10)
    add_cyl(bm, (-176, sy * Y_EO, 0), (176, sy * Y_EO, 0), 1.6, 10)
make('weld_seams', bm, WELD, '02_welds', 'NONE', merge=False)

cleanup_tmp()

# ---------------------------------------------------------------- bookkeeping: masses
def volume_m3(ob):
    bm = bmesh.new(); bm.from_mesh(ob.data); v = abs(bm.calc_volume(signed=False)); bm.free(); return v
mass = {}
for ob in bpy.data.objects:
    if ob.type != 'MESH' or 'mat' not in ob: continue
    mt = ob['mat']; mass.setdefault(mt, 0.0); mass[mt] += volume_m3(ob) * DENS[mt] * 1000
# Gd-LS: inner box between the PTFE plates and masks, minus studs/nuts/clips/tubes in the LS, plus the bulkhead bores
v_box = (2 * A_HALF) * (HT - 2 * TP) * (2 * Y_MASK) * 1e-9
v_bore = 2 * (math.pi * (R_BORE ** 2) * T_BH - math.pi * (R_COL ** 2 - R_AP ** 2) * (T_BH - 1)) * 1e-9
v_hw = 0.0
for ob in bpy.data.objects:
    if ob.name.startswith('studs_M5') or ob.name.startswith('ptfe_cal_clips'):
        v_hw += volume_m3(ob) * (0.45 if ob.name.startswith('studs') else 1.0)   # ~55 % of each stud sits in the plate/wall
v_hw += len(CAL) * math.pi * TUBE_R ** 2 * 2 * Y_MASK * 1e-9
v_ls = v_box + v_bore - v_hw
mass['GdLS'] = v_ls * 860
mass['PMT'] = 2 * 1.5
print('MASS_TABLE')
for k, v in sorted(mass.items(), key=lambda kv: -kv[1]): print(f'  {k:6s} {v:8.1f} kg')
print(f'  total  {sum(mass.values()):8.1f} kg')
print(f'VOL GdLS {v_ls * 1000:.1f} L (box {v_box * 1000:.1f}, bores {v_bore * 1000:.2f}, hardware -{v_hw * 1000:.2f})')
n_studs = 4 * len(SEG) * len(ROWS) * (2 * NAX + 1)
print(f'STUDS target M5 {n_studs}, mask M5 {2 * len(MSTUD)}, window M6 {2 * len(WSTUD)}')

# ================================================================ sections, labels, renders
font = bpy.data.fonts.load('/usr/share/fonts/truetype/nanum/NanumGothic.ttf')
fontb = bpy.data.fonts.load('/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf')
VIEWS = {
    #        lx           ly          lz (towards camera)   label-plane offset (mm along lz)
    'A': (Vector((0, 1, 0)), Vector((0, 0, 1)), Vector((1, 0, 0)), 400.0),
    'A2': (Vector((0, 1, 0)), Vector((0, 0, 1)), Vector((1, 0, 0)), 400.0),
    'B': (Vector((1, 0, 0)), Vector((0, 0, 1)), Vector((0, -1, 0)), 0.0),
    'C': (Vector((1, 0, 0)), Vector((0, 0, 1)), Vector((0, -1, 0)), 0.0),
    'D': (Vector((-1, 0, 0)), Vector((0, 0, 1)), Vector((0, 1, 0)), Y_HT1 + 400),
}
LBL = {}
def lcol(view): return coll(f'labels_{view}')
def _place(ob, view, u, v, plane):
    lx, ly, lz, _ = VIEWS[view]
    p = (lz * plane + lx * u + ly * v) * U
    ob.matrix_world = Matrix(((lx.x, ly.x, lz.x, p.x), (lx.y, ly.y, lz.y, p.y), (lx.z, ly.z, lz.z, p.z), (0, 0, 0, 1)))
def label(view, text, u, v, size, plane, color=(0.08, 0.08, 0.08, 1), align='LEFT', bold=False):
    cu = bpy.data.curves.new('lbl', 'FONT'); cu.body = text; cu.font = fontb if bold else font; cu.size = size * U
    cu.align_x = align; cu.align_y = 'CENTER'
    ob = bpy.data.objects.new('lbl', cu); ob.color = color; lcol(view).objects.link(ob); _place(ob, view, u, v, plane)
    return ob
def leader(view, u0, v0, u1, v1, plane, w, color=(0.15, 0.15, 0.15, 1)):
    lx, ly, lz, _ = VIEWS[view]
    a = lz * plane + lx * u0 + ly * v0; b = lz * plane + lx * u1 + ly * v1
    bm = bmesh.new(); add_cyl(bm, a, b, w, 8); add_sphere(bm, b, 3.2 * w)
    ob = make('ld', bm, color, f'labels_{view}', 'NONE', merge=False)
def callout(view, text, target, tu, tv, size, plane, w, color=(0.08, 0.08, 0.08, 1)):
    lx, ly, _, _ = VIEWS[view]; t = Vector(target); u1, v1 = t.dot(lx), t.dot(ly)
    al = 'LEFT' if tu >= u1 else 'RIGHT'
    label(view, text, tu, tv, size, plane, color, al)
    leader(view, tu - size * 0.4 if al == 'LEFT' else tu + size * 0.4, tv, u1, v1, plane, w)

def drop_side(ob, ai, value, keep):
    """Delete connected pieces of ob lying entirely on the removed side of the plane (mm)."""
    bm = bmesh.new(); bm.from_mesh(ob.data); bm.verts.ensure_lookup_table()
    seen = set(); kill = []
    for v0 in bm.verts:
        if v0.index in seen: continue
        comp = []; stack = [v0]; seen.add(v0.index)
        while stack:
            v = stack.pop(); comp.append(v)
            for e in v.link_edges:
                w = e.other_vert(v)
                if w.index not in seen: seen.add(w.index); stack.append(w)
        cs = [v.co[ai] / U for v in comp]
        if (keep < 0 and min(cs) >= value - 1e-3) or (keep > 0 and max(cs) <= value + 1e-3): kill += comp
    if kill: bmesh.ops.delete(bm, geom=kill, context='VERTS')
    bm.to_mesh(ob.data); bm.free(); ob.data.update()

def section(name, axis, value, keep, src='MODEL'):
    """Copy every mesh of src into collection name, cut by the plane axis = value, keep side sign(keep)."""
    c = coll(name); ai = 'xyz'.index(axis)
    big = 1e4
    lo = [-big] * 3; hi = [big] * 3
    if keep < 0: lo[ai] = value
    else: hi[ai] = value
    for ob in [o for c_ in COLS[src].children for o in c_.objects if o.type == 'MESH']:
        vs = [ob.matrix_world @ v.co for v in ob.data.vertices]
        mn = min(v[ai] for v in vs) / U; mx = max(v[ai] for v in vs) / U
        if (keep < 0 and mx <= value) or (keep > 0 and mn >= value):
            cp = bpy.data.objects.new(ob.name + '_' + name, ob.data); cp.color = ob.color; c.objects.link(cp); continue
        if (keep < 0 and mn >= value) or (keep > 0 and mx <= value): continue
        cp = bpy.data.objects.new(ob.name + '_' + name, ob.data.copy()); cp.color = ob.color; c.objects.link(cp)
        drop_side(cp, ai, value, keep)
        boolean(cp, bm_of(add_box, lo[0], hi[0], lo[1], hi[1], lo[2], hi[2]))
        drop_side(cp, ai, value, keep)
    cleanup_tmp()
    return c

def plane(name, colname, pts, color):
    me = bpy.data.meshes.new(name); me.from_pydata([tuple(Vector(p) * U) for p in pts], [], [(0, 1, 2, 3)])
    ob = bpy.data.objects.new(name, me); ob.color = color; coll(colname).objects.link(ob)

# section A: x = 0 (keep x <= 0), section B: y = 497.5 (keep y >= 497.5), section C: y = 1200 (keep y >= 1200)
YB = SEG[1][0] + (SEG[1][1] - SEG[1][0]) / 2
section('SEC_A', 'x', 0.0, -1); section('SEC_B', 'y', YB, 1); section('SEC_C', 'y', 1200.0, 1)
plane('ls_A', 'FILL_A', [(-0.4, -Y_BD, 0), (-0.4, Y_BD, 0), (-0.4, Y_BD, HT), (-0.4, -Y_BD, HT)], LSC)
plane('air_A', 'FILL_A', [(-0.7, -4000, -2000), (-0.7, 4000, -2000), (-0.7, 4000, 2000), (-0.7, -4000, 2000)], (1, 1, 1, 1))
plane('ls_B', 'FILL_B', [(-180, YB + 0.4, 0), (180, YB + 0.4, 0), (180, YB + 0.4, HT), (-180, YB + 0.4, HT)], LSC)
plane('air_B', 'FILL_B', [(-3000, YB + 0.7, -2000), (3000, YB + 0.7, -2000), (3000, YB + 0.7, 2000), (-3000, YB + 0.7, 2000)], (1, 1, 1, 1))
plane('air_C', 'FILL_C', [(-3000, 1200.7, -2000), (3000, 1200.7, -2000), (3000, 1200.7, 2000), (-3000, 1200.7, 2000)], (1, 1, 1, 1))
for n in ('SEC_A', 'SEC_B', 'SEC_C', 'FILL_A', 'FILL_B', 'FILL_C'): COLS[n].hide_render = True

# ---------------------------------------------------------------- labels
K = (0.08, 0.08, 0.08, 1); G = (0.38, 0.38, 0.38, 1); R_ = (0.75, 0.10, 0.10, 1); BL_ = (0.12, 0.28, 0.6, 1)
def text_w(t, size):
    return max(sum(0.98 if ord(c) > 0x1100 else 0.56 for c in line) for line in t.split('\n')) * size
def co(view, text, target, tu, tv, size, plane, w, al='LEFT', color=K):
    """Callout: label at (tu, tv) aligned al; leader from the text edge nearest the target."""
    lx, ly, _, _ = VIEWS[view]; t = Vector(target); u1, v1 = t.dot(lx), t.dot(ly)
    label(view, text, tu, tv, size, plane, color, al)
    wd = text_w(text, size); nl = text.count('\n') + 1
    x0, x1 = (tu, tu + wd) if al == 'LEFT' else (tu - wd, tu)
    if u1 > x1: su, sv = x1 + 0.4 * size, tv
    elif u1 < x0: su, sv = x0 - 0.4 * size, tv
    else: su, sv = (x0 + x1) / 2, tv + (-1 if v1 < tv else 1) * (0.75 * size * nl)
    leader(view, su, sv, u1, v1, plane, w)

# --- A long section
VA = 'A'; s_, w_ = 30.0, 1.6; P = 400.0
label(VA, '10MD 모듈 (360 셀) 길이방향 단면, x = 0', -1650, 900, 44, P, K, bold=True)
label(VA, f'전체 길이 {2 * Y_EO:.0f} mm (끝판 바깥면) · 타깃 Gd-LS {2 * Y_MASK:.0f} mm (PTFE 끝판 사이) · PMT 챔버 {Y_EP - Y_BD:.0f} mm × 2 · 관 단면 바깥 364 × 379 (립 포함)',
      -1650, 840, 24, P, G)
label(VA, 'Gd-LS (타깃)', -150, 190, 40, P, BL_)
co(VA, '챔버 뚜껑 (용접)', (0, -1200, 361), -1650, 640, s_, P, w_)
co(VA, '타깃 뚜껑 2 mm (위로 접은 립 15 mm)', (0, -500, 362), -1050, 720, s_, P, w_)
co(VA, 'PTFE 뚜껑판 5 mm + M5 스터드', (0, -200, 356), -300, 600, s_, P, w_)
co(VA, '바깥 모서리 용접 (z = 377)', (0, Y_LS, ZTOP), 450, 760, s_, P, w_, color=R_)
co(VA, '벤트 (최고점, 중앙 위)', (0, Y_LS + 6, 352), 1000, 690, s_, P, w_)
co(VA, '벌크헤드 12 mm + 아크릴 창 / 광가이드', (0, Y_BD + 10, 300), 150, 610, s_, P, w_)
co(VA, 'R7081 10"', (0, X_EQ, 240), 1250, 520, s_, P, w_)
co(VA, '끝판 10 mm + PMT 해치', (0, Y_HT1, 330), 1690, 450, s_, P, w_, al='RIGHT')
co(VA, 'PTFE 끝판 (구멍 r 125)', (0, -Y_MASK - 2, 60), -1650, -250, s_, P, w_)
co(VA, 'SUS U채널 2 mm (한 장 절곡, R4)', (0, -700, -1), -1150, -140, s_, P, w_)
co(VA, 'PTFE 바닥판 5 mm (2분할, 스터드 볼트 고정)', (0, -300, 2.5), -550, -260, s_, P, w_)
co(VA, '충전/배수 (최저점, 중앙 아래)', (0, Y_LS + 6, 8), 400, -150, s_, P, w_)
co(VA, 'PMT 챔버 (건조, N₂ 퍼지)', (0, 1300, 20), 900, -260, s_, P, w_)

# --- A2 end zoom (end B)
VA = 'A2'; s2, w2 = 9.5, 0.5
label(VA, 'B 끝단 상세 (x = 0 단면, 실물 비율)', 750, 535, 16, P, K, bold=True)
label(VA, '왼쪽: Gd-LS 타깃 / 오른쪽: 건조 PMT 챔버 (N₂ 퍼지). 양 끝은 같은 구조.', 750, 510, 9, P, G)
co(VA, 'PTFE 뚜껑판 5 mm', (0, 965, 357.5), 750, 470, s2, P, w2)
co(VA, 'M5 스터드 (CD 용접, 벽 관통 없음)\n+ 어깨 와셔 + 너트', (0, 937.5, 352), 750, 435, s2, P, w2)
co(VA, '위로 접은 립 + 바깥 가장자리 용접\n(PTFE 면에서 17 mm 위)', (0, 999, ZTOP), 750, 395, s2, P, w2, color=R_)
co(VA, '벤트 홈 → 벌크헤드 구멍 Ø6 (타깃 최고점)', (0, Y_LS + 4, 352), 1060, 480, s2, P, w2)
co(VA, '벌크헤드 SUS 12 mm (안팎 필렛 용접)', (0, Y_LS + 6, 325), 1060, 455, s2, P, w2)
co(VA, 'O-ring FKM r 142 (벌크헤드 건조면 홈)', (0, Y_BD - 1.5, ZC + R_OR), 1150, 430, s2, P, w2)
co(VA, '클램프 프레임 8 mm + M6 스터드 16개', (0, Y_AD + 4, ZC + 152), 1150, 405, s2, P, w2)
co(VA, '아크릴 20 mm + 광가이드 (일체 가공)', (0, 1080, ZC + 120), 1150, 380, s2, P, w2)
co(VA, '뮤메탈 (r 147)', (0, 1220, ZC + R_MU0 + 0.7), 1460, 345, s2, P, w2)
co(VA, '예압 스프링 3개\n(해치가 받침, 별도 뒤판 없음)', (0, 1385, ZC + 36), 1460, 290, s2, P, w2)
co(VA, '케이블 글랜드', (0, Y_HT1 + 12, ZC + 7), 1460, 215, s2, P, w2)
co(VA, 'PMT 해치 6 mm\n(EPDM 차광 개스킷)', (0, Y_HT1 - 3, ZC - 100), 1460, 60, s2, P, w2)
co(VA, 'R7081 10"', (0, 1180, ZC - 40), 1460, 120, s2, P, w2)
co(VA, 'PTFE 끝판 (top-hat), 구멍 r 125', (0, Y_LS - 2.5, 40), 750, -30, s2, P, w2)
co(VA, '충전/배수 구멍 Ø6 (타깃 최저점)', (0, Y_LS + 4, 8), 750, -65, s2, P, w2)
co(VA, '광학 젤 3 mm', (0, X_APEX + 1.5, ZC - 2), 750, -100, s2, P, w2)
co(VA, '1/4" 배관 → 끝판 모서리 밸브', (0, 1100, 8), 1120, -40, s2, P, w2)
co(VA, 'PE 스파이더 링 (PMT 중심 잡기)', (0, 1160, ZC - 135), 1120, -75, s2, P, w2)
co(VA, 'PE 부싱 (끝판 구멍 r 152)\n뮤메탈 뒤끝 지지', (0, Y_EP + 5, ZC - 150), 1460, -40, s2, P, w2)

# --- B cross section of the target (u = x)
VB = 'B'; s3, w3 = 10.0, 0.5; PB = YB - 300
label(VB, f'타깃 단면 (y = {YB:.1f}, 세그먼트 고정점 줄)', -480, 535, 16, PB, K, bold=True)
label(VB, '용접 스터드 3줄 × 110 mm 간격, 가운데 줄은 둥근 구멍(고정점), 나머지는 길이방향 장공', -480, 510, 9, PB, G)
label(VB, 'Gd-LS', -40, ZC, 22, PB, BL_)
co(VB, '타깃 뚜껑 트레이 2 mm', (-60, 0, 361), -200, 455, s3, PB, w3, 'RIGHT')
co(VB, '바깥 가장자리 용접 (벽 + 립)', (-180, 0, ZTOP), -200, 420, s3, PB, w3, 'RIGHT', R_)
co(VB, '건식 교정관 C2 (1/4", 끝에서 끝까지)', (CAL[1][0], 0, CAL[1][1]), -200, 70, s3, PB, w3, 'RIGHT')
co(VB, 'PTFE 바닥판 5 mm', (-155, 0, 2.5), -200, -50, s3, PB, w3, 'RIGHT')
co(VB, 'M5 용접 스터드 + 어깨 와셔 + 너트', (-120, 0, 9), -200, -85, s3, PB, w3, 'RIGHT')
co(VB, '모듈 위아래 사이 15 mm 공기층 (립 높이)\n위 모듈은 립·벽 위에 얹힘 (뚜껑에 하중 없음)', (60, 0, 372), 200, 470, s3, PB, w3)
co(VB, '건식 교정관 C1 (1/4", 끝에서 끝까지)', (CAL[0][0], 0, CAL[0][1]), 200, 410, s3, PB, w3)
co(VB, 'PTFE 측면판 5 mm (절곡 R 따라 모따기)', (177.5, 0, 100), 200, 60, s3, PB, w3)
co(VB, 'SUS U채널 2 mm, 바닥 모서리 절곡 R4 (용접 없음)', (179, 0, 1), 200, -60, s3, PB, w3)

# --- C chamber section (u = x)
VC = 'C'; PC = 1200 - 300
label(VC, '챔버 단면 (y = 1200, 끝판 쪽을 봄)', -480, 535, 16, PC, K, bold=True)
label(VC, '건조 챔버: N₂ 퍼지, 바닥에 LS 누설 감지기. 4 모서리 = 배관 4개.', -480, 510, 9, PC, G)
co(VC, 'FEP 팽창 주머니 (타공 SUS 슬리브 Ø66)\n끝마다 2개, 모듈당 4개', (-135, 0, 315), -200, 470, s3, PC, w3, 'RIGHT')
co(VC, 'V: 벤트 / 팽창 라인', (V_FIT[0], 0, V_FIT[1]), -200, 410, s3, PC, w3, 'RIGHT')
co(VC, 'C2: 교정관', (CAL[1][0], 0, CAL[1][1]), -200, -40, s3, PC, w3, 'RIGHT')
co(VC, 'C1: 교정관', (CAL[0][0], 0, CAL[0][1]), 200, 440, s3, PC, w3)
co(VC, '뮤메탈 r 147', (104, 0, ZC - 104), 200, 40, s3, PC, w3)
co(VC, 'R7081 (목 부분)', (40, 0, ZC + 30), 200, 300, s3, PC, w3)
co(VC, 'F: 충전 / 배수 라인', (F_FIT[0], 0, F_FIT[1]), 200, -40, s3, PC, w3)

# --- D end face (outside, end B; u = -x)
VD = 'D'; s4, w4 = 10.0, 0.5; PD = Y_HT1 + 400
label(VD, 'B 끝면 (바깥에서 본 모습)', -480, 535, 16, PD, K, bold=True)
label(VD, '모든 서비스가 끝면으로 나온다. 옆·위·아래 면은 이웃 모듈과 맞닿는다.', -480, 510, 9, PD, G)
co(VD, 'PMT 해치 (Ø344, M6 × 12)', (0, Y_HT1, ZC - 150), -220, -60, s4, PD, w4, 'RIGHT')
co(VD, '케이블 글랜드 (HV + 신호)', (0, Y_HT1, ZC), -220, -95, s4, PD, w4, 'RIGHT')
co(VD, 'N₂ 퍼지 입/출구 (챔버)', (90, Y_HT1, ZC + 90), -220, 470, s4, PD, w4, 'RIGHT')
co(VD, 'C1: 교정관 (위 모서리)', (CAL[0][0], Y_EO + 25, CAL[0][1]), -220, 420, s4, PD, w4, 'RIGHT')
co(VD, 'F: 충전 / 배수 밸브', (F_FIT[0], Y_EO + 30, F_FIT[1]), -220, -25, s4, PD, w4, 'RIGHT')
co(VD, 'V: 벤트 / 팽창 라인 밸브', (V_FIT[0], Y_EO + 30, V_FIT[1]), 220, 470, s4, PD, w4)
co(VD, '가장자리 용접', (-178, Y_EO, ZTOP), 220, 420, s4, PD, w4, color=R_)
co(VD, '끝판 10 mm (U채널에 용접)', (-176, Y_EO, ZC), 220, 160, s4, PD, w4)
co(VD, 'C2: 교정관 (아래 모서리)', (CAL[1][0], Y_EO + 25, CAL[1][1]), 220, -25, s4, PD, w4)
for n in list(COLS):
    if n.startswith('labels_'): COLS[n].hide_render = True

# ---------------------------------------------------------------- render
sc.render.engine = 'BLENDER_WORKBENCH'
sh = sc.display.shading
sh.light = 'FLAT'; sh.color_type = 'OBJECT'; sh.show_cavity = False; sh.show_object_outline = True
sh.object_outline_color = (0.1, 0.1, 0.1)
if not sc.world: sc.world = bpy.data.worlds.new('w')
sc.world.color = (1, 1, 1)
sc.view_settings.view_transform = 'Standard'
cam_d = bpy.data.cameras.new('cam'); cam_d.clip_start = 0.05; cam_d.clip_end = 40
cam = bpy.data.objects.new('cam', cam_d); sc.collection.objects.link(cam); sc.camera = cam
ALLC = ['MODEL', 'SEC_A', 'SEC_B', 'SEC_C', 'FILL_A', 'FILL_B', 'FILL_C', 'labels_A', 'labels_A2', 'labels_B', 'labels_C', 'labels_D']

def shot(name, show, loc, target, ortho=None, lens=50, res=(2000, 1500), light='FLAT', up=None):
    for n in ALLC:
        if n in COLS: COLS[n].hide_render = n not in show
    sh.light = light
    if light == 'STUDIO': sh.show_cavity = True; sh.cavity_type = 'WORLD'
    else: sh.show_cavity = False
    sc.render.resolution_x, sc.render.resolution_y = res
    loc = Vector(loc) * U; target = Vector(target) * U
    cam.location = loc
    cam.rotation_euler = (target - loc).to_track_quat('-Z', 'Y').to_euler()
    if ortho: cam_d.type = 'ORTHO'; cam_d.ortho_scale = ortho * U
    else: cam_d.type = 'PERSP'; cam_d.lens = lens
    sc.render.filepath = f'{OUT_DIR}/{name}.png'; bpy.ops.render.render(write_still=True)
    print('rendered', name)

shot('10md_long_section', ['SEC_A', 'FILL_A', 'labels_A'], (6000, 0, 260), (0, 0, 260), ortho=3400, res=(3200, 1350))
shot('10md_end_B_section', ['SEC_A', 'FILL_A', 'labels_A2'], (6000, 1190, 210), (0, 1190, 210), ortho=900, res=(2200, 1700))
shot('10md_window_zoom', ['SEC_A', 'FILL_A'], (6000, 1022, 330), (0, 1022, 330), ortho=110, res=(1600, 1300))
shot('10md_cross_section_target', ['SEC_B', 'FILL_B', 'labels_B'], (0, YB - 6000, 205), (0, YB, 205), ortho=1000, res=(2400, 1700))
shot('10md_lid_seam_zoom', ['SEC_B', 'FILL_B'], (150, YB - 6000, 355), (150, YB, 355), ortho=75, res=(1600, 1300))
shot('10md_cross_section_chamber', ['SEC_C', 'FILL_C', 'labels_C'], (0, 1200 - 6000, 205), (0, 1200, 205), ortho=1000, res=(2400, 1700))
shot('10md_end_face', ['MODEL', 'labels_D'], (0, 7000, 205), (0, 0, 205), ortho=1000, res=(2400, 1700))
sc.world.color = (0.93, 0.94, 0.96)
shot('10md_iso_closed', ['MODEL'], (3300, 3900, 2100), (0, 200, 120), lens=55, res=(2200, 1500), light='STUDIO')
shot('10md_iso_cutaway', ['SEC_A'], (3600, -2600, 2200), (0, 150, 120), lens=55, res=(2400, 1500), light='STUDIO')
shot('10md_iso_cutaway_end', ['SEC_A'], (1300, 300, 750), (0, 1150, 170), lens=55, res=(2000, 1500), light='STUDIO')

# exploded view: lids (+ lid PTFE + lid studs) lifted, hatch B pulled out
moves = []
def mv(names, d):
    for ob in bpy.data.objects:
        if any(ob.name == n or ob.name.startswith(n) for n in names) and ob.users_collection and ob.users_collection[0].name in [c.name for c in COLS['MODEL'].children]:
            ob.location = Vector(ob.location) + Vector(d) * U; moves.append((ob, d))
mv(['lid_target_2mm', 'lid_chamber_A', 'lid_chamber_B'], (0, 0, 700))
mv(['ptfe_lid_seg', 'studs_M5_lid'], (0, 0, 420))
mv(['PMT_hatch_6mm_B', 'hatch_bolts_M6x12_B', 'cable_gland_N2_ports_B', 'hatch_gasket_EPDM_B'], (0, 450, 0))
shot('10md_iso_exploded', ['MODEL'], (3300, 3600, 2600), (0, 150, 250), lens=50, res=(2200, 1500), light='STUDIO')
for ob, d in moves: ob.location = Vector(ob.location) - Vector(d) * U

# 4 x 4 stack (collection instances of the closed module), pitch 366 x 379
PX, PZ = 366.0, 379.0
for i in range(4):
    for j in range(4):
        e = bpy.data.objects.new(f'stack_{i}{j}', None); e.instance_type = 'COLLECTION'; e.instance_collection = COLS['MODEL']
        e.location = (((i - 1.5) * PX) * U, 0, (j * PZ + 2) * U); coll('STACK').objects.link(e)
bm = bmesh.new(); add_box(bm, -1175, 1175, -1600, 1600, -60, 0)
make('skid_floor', bm, (0.80, 0.80, 0.82, 1), 'STACK', 'NONE')
bm = bmesh.new()
for sx in (-1, 1):
    add_cyl(bm, (sx * 1175, -1600, 0), (sx * 1175, -1600, 2400), 6, 8)
    add_cyl(bm, (sx * 1175, 1600, 0), (sx * 1175, 1600, 2400), 6, 8)
add_cyl(bm, (-1175, -1600, 2400), (1175, -1600, 2400), 6, 8); add_cyl(bm, (-1175, 1600, 2400), (1175, 1600, 2400), 6, 8)
add_cyl(bm, (-1175, -1600, 2400), (-1175, 1600, 2400), 6, 8); add_cyl(bm, (1175, -1600, 2400), (1175, 1600, 2400), 6, 8)
make('container_outline_2350', bm, (0.3, 0.3, 0.3, 1), 'STACK', 'NONE')
for n in ALLC:
    if n in COLS and n != 'MODEL': COLS[n].hide_render = True
COLS['MODEL'].hide_render = False
bpy.context.view_layer.layer_collection.children['MODEL'].exclude = True
sc.render.resolution_x, sc.render.resolution_y = 2200, 1600
cam.location = Vector((5200, 6200, 4200)) * U
cam.rotation_euler = (Vector((0, 0, 700)) * U - cam.location).to_track_quat('-Z', 'Y').to_euler()
cam_d.type = 'PERSP'; cam_d.lens = 45; sh.light = 'STUDIO'; sh.show_cavity = True
sc.render.filepath = f'{OUT_DIR}/10md_stack_4x4.png'; bpy.ops.render.render(write_still=True); print('rendered stack')
bpy.context.view_layer.layer_collection.children['MODEL'].exclude = False

# ---------------------------------------------------------------- save: model only (+ stack instances hidden)
for n in ('SEC_A', 'SEC_B', 'SEC_C', 'FILL_A', 'FILL_B', 'FILL_C', 'labels_A', 'labels_A2', 'labels_B', 'labels_C', 'labels_D'):
    c = COLS.get(n)
    if c is None: continue
    for o in list(c.objects): bpy.data.objects.remove(o, do_unlink=True)
    bpy.data.collections.remove(c)
for o in list(COLS['STACK'].objects): bpy.data.objects.remove(o, do_unlink=True)
bpy.data.collections.remove(COLS['STACK'])
COLS['MODEL'].hide_render = False
bpy.data.objects.remove(cam, do_unlink=True)
for m in list(bpy.data.meshes):
    if m.users == 0: bpy.data.meshes.remove(m)
sh.light = 'STUDIO'; sh.show_cavity = False
bpy.ops.wm.save_as_mainfile(filepath=BLEND_OUT)
print('saved', BLEND_OUT)
