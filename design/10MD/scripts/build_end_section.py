# Full-scale end section of the 360 mm cell (option A liner) with the 10" end cap.
#   blender -b --factory-startup --python build_end_section.py -- OUT_DIR BLEND_OUT {fixed|spring}
# Units: 1 BU = 1 mm.  Module axis along global X (outward = +X at the drawn end),
# gravity -Z.  Everything is built for y >= 0 only (half model), so the y = 0
# plane is the section plane; the section camera looks along +Y.
#
# One end per run (each at the origin; Workbench showed see-through artefacts
# for a model placed far from the origin):
#   FIXED  window end: 15 mm SUS end flange welded to the tube, bore r 130.
#          The top-hat PTFE end plate bears on the flange; the liner body
#          (posts + plates) is pushed against it by the springs at the far end.
#   SPRING window end of option (a): square frame flange welded on the tube,
#          bolted 15 mm cover plate (same window bore) with a double O-ring and
#          a leak-check port.  Between the top-hat end plate and the liner body:
#          a 2 mm SUS pressure frame and 4 compression springs at the posts.
# The optical stack (aperture r 125, 15 mm acrylic at the apex, 3 mm gel, R7081)
# is the one simulated by box_width_scan/make_macros.py --pmt 10; the light guide,
# seals, clamp ring and retention follow box_width_scan/draw_endcap10.C, rescaled
# to the 364 mm module.
import bpy, bmesh, math, sys
from mathutils import Matrix, Vector

argv = sys.argv[sys.argv.index('--') + 1:]
OUT_DIR, BLEND_OUT, END = argv[0], argv[1], argv[2]

# ---------------------------------------------------------------- dimensions
H = 180.0          # SUS inner half width
SUS = 2.0          # tube wall
HO = H + SUS       # tube outer half width (182)
T_FL = 15.0        # welded end flange / bolted cover thickness
R_BORE = 130.0     # flange bore (was 125; enlarged for the PTFE collar)
# liner (build_A.py values)
C = 1.5; POST = 30.0; LIP = 3.0; T = 10.0; SLOT_W = 10.5; SLOT_D = 12.0; INS = 8.0
O_OUT = H - C; O_IN = O_OUT - POST; S_HI = O_OUT - LIP; S_LO = S_HI - SLOT_W
S_END = O_IN + SLOT_D; PL_LO = S_LO + (SLOT_W - T) / 2; PL_HI = PL_LO + T; PL_HALF = O_IN + INS
# top-hat end plate
EP_HALF = O_OUT    # 178.5 -> 357 square
R_AP = 124.0       # light aperture (collar inner radius)
T_COL = 5.0        # collar wall -> outer r 129, 1 mm radial gap to the bore
GAP_ACR = 1.5      # collar end to acrylic
CHAMF = 8.0        # 45 deg chamfer on the scintillator side of the aperture
# window / PMT (draw_endcap10.C)
X_FACE = T_FL; X_APEX = X_FACE + 15.0; X_GL = X_APEX + 3.0; X_EQ = X_GL + 96.7
R_G = 140.0; R_LIP = 172.0; T_LIPA = 22.0; X_LIP = X_FACE + T_LIPA
# bolted end (option a)
FR_T = 20.0        # frame flange thickness (welded on the tube end)
FR_HALF = 210.0    # frame / cover outer half width (rim 28 mm beyond the tube)
OR1, OR2 = 186.5, 192.0   # square O-ring centre lines (half widths)
BOLT = 200.5       # bolt line half width (M8, 9.5 mm edge distance)
# springs / pressure frame at the spring end
GAP_SPR = 20.0     # nominal axial gap end plate <-> body at 20 C (stroke >= 15 mm)
PF_T = 2.0
SHOW = 420.0       # liner length shown


for o in list(bpy.data.objects): bpy.data.objects.remove(o, do_unlink=True)
sc = bpy.context.scene
sc.unit_settings.system = 'METRIC'; sc.unit_settings.scale_length = 0.001; sc.unit_settings.length_unit = 'MILLIMETERS'

COLS = {}
def coll(name):
    if name not in COLS:
        c = bpy.data.collections.new(name); sc.collection.children.link(c); COLS[name] = c
    return COLS[name]

SUSC = (0.55, 0.58, 0.63, 1); SUSD = (0.40, 0.43, 0.48, 1); PTFEC = (0.97, 0.97, 0.97, 1)
POSTC = (0.98, 0.70, 0.42, 1); ACRC = (0.80, 0.93, 0.97, 1); GELC = (0.96, 0.70, 0.42, 1)
PMTC = (0.29, 0.31, 0.34, 1); LSC = (0.62, 0.77, 0.94, 1); BLK = (0.05, 0.05, 0.05, 1)
MUC = (0.42, 0.66, 0.31, 1); PEC = (0.95, 0.91, 0.65, 1); SPRC = (0.70, 0.12, 0.12, 1); RED = (0.80, 0.10, 0.10, 1)

def mesh_obj(name, bm, color, col):
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    ob = bpy.data.objects.new(name, me); ob.color = color; coll(col).objects.link(ob); return ob

def box(name, x0, x1, y0, y1, z0, z1, color, col):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector(((x0 + x1) / 2 + v.co.x * (x1 - x0), (y0 + y1) / 2 + v.co.y * (y1 - y0), (z0 + z1) / 2 + v.co.z * (z1 - z0)))
    return mesh_obj(name, bm, color, col)

def prism_x(name, poly, x0, x1, color, col):
    """Extrude a (y, z) polygon along X."""
    bm = bmesh.new()
    f = bm.faces.new([bm.verts.new((x0, y, z)) for y, z in poly])
    r = bmesh.ops.extrude_face_region(bm, geom=[f])
    for v in [e for e in r['geom'] if isinstance(e, bmesh.types.BMVert)]: v.co.x = x1
    return mesh_obj(name, bm, color, col)

def revolve(name, prof, color, col, steps=72):
    """Half solid of revolution (y >= 0): prof = closed list of (x, r), r >= 0."""
    bm = bmesh.new()
    f = bm.faces.new([bm.verts.new((x, 0.0, r)) for x, r in prof])
    bmesh.ops.spin(bm, geom=[f] + list(f.verts) + list(f.edges), cent=(0, 0, 0), axis=(-1, 0, 0),
                   angle=math.pi, steps=steps, use_duplicate=False)
    return mesh_obj(name, bm, color, col)

def boolean(ob, cutter, op='DIFFERENCE'):
    m = ob.modifiers.new('b', 'BOOLEAN'); m.object = cutter; m.operation = op; m.solver = 'EXACT'
    bpy.context.view_layer.objects.active = ob; bpy.ops.object.modifier_apply(modifier='b')

def remove(ob): bpy.data.objects.remove(ob, do_unlink=True)

def halve(ob):
    cut = box('_cut', -1e4, 1e4, -1e4, 0, -1e4, 1e4, BLK, 'tmp'); boolean(ob, cut); remove(cut); return ob

def bore(ob, x0, x1, r):
    cyl = revolve('_bore', [(x0 - 1, 0), (x1 + 1, 0), (x1 + 1, r), (x0 - 1, r)], BLK, 'tmp')
    # full cylinder for a clean cut (half solid is enough because ob is cut later)
    cyl2 = revolve('_bore2', [(x0 - 1, 0), (x1 + 1, 0), (x1 + 1, r), (x0 - 1, r)], BLK, 'tmp')
    cyl2.rotation_euler = (math.pi, 0, 0); bpy.context.view_layer.update()
    for c_ in (cyl, cyl2): boolean(ob, c_); remove(c_)

def square_ring(name, x0, x1, a_in, a_out, color, col):
    """Square frame |y|,|z| in [a_in, a_out], built for y >= 0 directly."""
    ob = box(name, x0, x1, -a_out, a_out, -a_out, a_out, color, col)
    hole = box('_h', x0 - 1, x1 + 1, -a_in, a_in, -a_in, a_in, BLK, 'tmp'); boolean(ob, hole); remove(hole)
    return halve(ob)

# ---------------------------------------------------------------- R7081 profile
ZE = [96.7, 40.0, 0.0, -40.0, -90.0, -142.0]
RE = [0.0, 111.0, 130.0, 111.0, 42.25, 42.25]
ZO = [-40.0, 0.0, 0.0, 40.0, -142.0]
def rho(z):
    for i in range(5):
        if z > ZE[i] or z < ZE[i + 1]: continue
        if RE[i] == RE[i + 1]: return RE[i]
        a = ((ZE[i + 1] - ZE[i]) * (ZE[i + 1] + ZE[i] - 2 * ZO[i]) / (RE[i + 1] - RE[i]) + RE[i + 1] + RE[i]) / 2
        b2 = (ZE[i] - ZO[i]) ** 2 + (RE[i] - a) ** 2
        return a + math.sqrt(max(b2 - (z - ZO[i]) ** 2, 0.0))
    return 0.0

cup = []  # (x, r) of the gel/acrylic interface, equator -> apex
z = 0.0
while z < 99.7:
    r = 0.0
    for k in range(-6, 7):
        dz = 3.0 * k / 6
        if 0 <= z + dz <= 96.7: r = max(r, rho(z + dz) + math.sqrt(9 - dz * dz))
    cup.append((X_EQ - z, r)); z += 1.0
cup.append((X_APEX, 0.0))
bulb = [(X_EQ - zz, rho(zz)) for zz in [96.7 - 0.5 * i for i in range(0, 478)]]  # apex -> neck end

# ---------------------------------------------------------------- one end
def build_end(tag, x_off, bolted):
    col = f'{tag}'
    def X(x): return x + x_off
    parts = {}
    # SUS tube
    parts['tube'] = square_ring(f'{tag}_SUS_tube', X(-SHOW - 40), X(0), H, HO, SUSC, col)
    if bolted:
        fr = square_ring(f'{tag}_frame_flange', X(-FR_T), X(0), HO, FR_HALF, SUSD, col)
        for a in (OR1, OR2):  # O-ring grooves 4.5 wide x 2.8 deep
            g_ = square_ring('_gr', X(-2.8), X(0.1), a - 2.25, a + 2.25, BLK, 'tmp'); boolean(fr, g_); remove(g_)
        fl = box(f'{tag}_cover_plate', X(0), X(T_FL), -FR_HALF, FR_HALF, -FR_HALF, FR_HALF, SUSD, col)
        bore(fl, X(0), X(T_FL), R_BORE); halve(fl)
        for zs in (1, -1):  # M8 clearance (cover) and tapped (frame) holes on the section plane
            for ob_, r_ in ((fl, 4.5), (fr, 4.0)):
                h_ = box('_bh', X(-17), X(T_FL + 1), 0, r_, zs * BOLT - r_, zs * BOLT + r_, BLK, 'tmp'); boolean(ob_, h_); remove(h_)
        lp = box('_lp', X(-1.4) - 1.5, X(-1.4) + 1.5, 0, 1.5, (OR1 + OR2) / 2, FR_HALF + 1, BLK, 'tmp'); boolean(fr, lp); remove(lp)
        # square double O-ring in the frame face (cord 3.5 mm)
        for a, n in ((OR1, 'inner'), (OR2, 'outer')):
            square_ring(f'{tag}_oring_sq_{n}', X(-2.6), X(-0.05), a - 1.75, a + 1.75, BLK, col)
        # bolts M8 on the frame (through cover, into tapped frame), section at y = 0: shown at the top/bottom
        for zs in (1, -1):
            b = revolve(f'{tag}_bolt_{zs}', [(X(-16), 0), (X(T_FL + 6), 0), (X(T_FL + 6), 6.5), (X(T_FL), 6.5), (X(T_FL), 3.9), (X(-16), 3.9)], BLK, col, steps=24)
            b.matrix_world = Matrix.Translation((0, 0, zs * BOLT)) @ b.matrix_world
    else:
        fl = box(f'{tag}_end_flange', X(0), X(T_FL), -HO, HO, -HO, HO, SUSD, col)
        bore(fl, X(0), X(T_FL), R_BORE); halve(fl)
    # top-hat PTFE end plate
    ep = box(f'{tag}_tophat_plate', X(-T), X(0), -EP_HALF, EP_HALF, -EP_HALF, EP_HALF, PTFEC, col)
    # aperture with the 45 deg chamfer on the scintillator side
    for s in (0, math.pi):
        h = revolve('_ap', [(X(-T - 1), 0), (X(1), 0), (X(1), R_AP), (X(-T + CHAMF), R_AP), (X(-T), R_AP + CHAMF), (X(-T - 1), R_AP + CHAMF)], BLK, 'tmp')
        h.rotation_euler = (s, 0, 0); bpy.context.view_layer.update(); boolean(ep, h); remove(h)
    halve(ep)
    # vent groove at the top edge of the end plate (3 x 3 mm)
    vg = box('_vg', X(-T - 1), X(1), 0, 2, EP_HALF - 3, EP_HALF + 1, BLK, 'tmp'); boolean(ep, vg); remove(vg)
    col_len = T_FL - GAP_ACR
    collar = revolve(f'{tag}_tophat_collar', [(X(0), R_AP), (X(col_len), R_AP), (X(col_len), R_AP + T_COL), (X(0), R_AP + T_COL)], PTFEC, col)
    # liner body (posts + plates); at the spring end it stops GAP_SPR + PF_T short
    xb1 = X(-T) if not bolted else X(-T - GAP_SPR - PF_T)
    xb0 = X(-SHOW)
    post_pp = [(O_IN, O_IN), (S_LO, O_IN), (S_LO, S_END), (S_HI, S_END), (S_HI, O_IN), (O_OUT, O_IN),
               (O_OUT, O_OUT), (O_IN, O_OUT), (O_IN, S_HI), (S_END, S_HI), (S_END, S_LO), (O_IN, S_LO)]
    for sy, sz, n in ((1, 1, 'tr'), (1, -1, 'br')):
        poly = [(sy * y, sz * zz) for y, zz in post_pp]
        if sy * sz < 0: poly.reverse()
        prism_x(f'{tag}_post_{n}', poly, xb0, xb1, POSTC, col)
    def rect(y0, y1, z0, z1): return [(y0, z0), (y1, z0), (y1, z1), (y0, z1)]
    for n, poly in (('top', rect(-PL_HALF, PL_HALF, PL_LO, PL_HI)), ('bottom', rect(-PL_HALF, PL_HALF, -PL_HI, -PL_LO)),
                    ('far', rect(PL_LO, PL_HI, -PL_HALF, PL_HALF))):
        ob = prism_x(f'{tag}_plate_{n}', poly, xb0, xb1, PTFEC, col)
        if n != 'far': halve(ob)
    if bolted:
        # SUS pressure frame on the body end + 4 springs (2 in the half model) in end-plate pockets
        square_ring(f'{tag}_pressure_frame', xb1, xb1 + PF_T, O_IN - 4, O_OUT - 0.5, SUSD, col)
        pc = O_IN + POST / 2
        for zs in (1, -1):
            pts = []
            n_t, x0s, x1s, rs = 7, xb1 + PF_T, X(-T) + 6, 7.0  # 6 mm deep pocket in the end plate
            for i in range(n_t * 24 + 1):
                a = 2 * math.pi * i / 24
                pts.append((x0s + (x1s - x0s) * i / (n_t * 24), pc + rs * math.cos(a), zs * pc + rs * math.sin(a)))
            cu = bpy.data.curves.new(f'{tag}_spring_{zs}', 'CURVE'); cu.dimensions = '3D'; cu.bevel_depth = 1.1
            sp = cu.splines.new('POLY'); sp.points.add(len(pts) - 1)
            for p_, q in zip(sp.points, pts): p_.co = (*q, 1)
            o_ = bpy.data.objects.new(f'{tag}_spring_{zs}', cu); o_.color = SPRC; coll(col).objects.link(o_)
            pk = revolve('_pk', [(X(-T) - 1, 0), (X(-T) + 6, 0), (X(-T) + 6, 9), (X(-T) - 1, 9)], BLK, 'tmp')
            pk2 = revolve('_pk2', [(X(-T) - 1, 0), (X(-T) + 6, 0), (X(-T) + 6, 9), (X(-T) - 1, 9)], BLK, 'tmp')
            pk2.rotation_euler = (math.pi, 0, 0)
            for k_ in (pk, pk2):
                k_.location = (0, pc, zs * pc); bpy.context.view_layer.update(); boolean(ep, k_); remove(k_)
    # acrylic light guide
    prof = [(X(X_FACE), 0), (X(X_FACE), R_LIP), (X(X_LIP), R_LIP), (X(X_LIP), R_G), (X(X_EQ), R_G)] + [(X(x), r) for x, r in cup]
    revolve(f'{tag}_acrylic_guide', prof, ACRC, col, steps=96)
    # gel: cup surface (equator -> apex) then the bulb (apex -> equator)
    gel = [(X(x), r) for x, r in cup] + [(X(X_EQ - zz), rho(zz)) for zz in reversed([0.5 * i for i in range(0, 194)])]
    revolve(f'{tag}_gel', list(reversed(gel)), GELC, col, steps=96)
    revolve(f'{tag}_R7081', [(X(x), r) for x, r in bulb] + [(X(X_EQ + 142), 0)], PMTC, col, steps=96)
    revolve(f'{tag}_base', [(X(X_EQ + 142), 0), (X(X_EQ + 200), 0), (X(X_EQ + 200), 40), (X(X_EQ + 142), 40)], (0.2, 0.2, 0.2, 1), col)
    # window double O-ring (face seal on the flange / cover)
    for r in (138.0, 152.0):
        for s_ in (0, math.pi):  # groove in the flange / cover face
            g_ = revolve('_g', [(X(X_FACE - 5.0), r - 3.0), (X(X_FACE + 0.1), r - 3.0), (X(X_FACE + 0.1), r + 3.0), (X(X_FACE - 5.0), r + 3.0)], BLK, 'tmp')
            g_.rotation_euler = (s_, 0, 0); bpy.context.view_layer.update(); boolean(fl, g_); remove(g_)
        prof = [(X(X_FACE - 2.45) + 2.4 * math.cos(a), r + 2.4 * math.sin(a)) for a in [2 * math.pi * i / 16 for i in range(16)]]
        revolve(f'{tag}_oring_{int(r)}', prof, BLK, col, steps=96)
    # stop spacer + clamp ring: square (fit the module outline), bolts only near the corners
    half_out = (FR_HALF if bolted else HO) - 0.5
    sp_ = box(f'{tag}_stop_spacer', X(X_FACE), X(X_LIP), -half_out, half_out, -half_out, half_out, SUSC, col)
    bore(sp_, X(X_FACE), X(X_LIP), R_LIP + 2); halve(sp_)
    cr = box(f'{tag}_clamp_ring', X(X_LIP), X(X_LIP + 20), -half_out, half_out, -half_out, half_out, SUSD, col)
    bore(cr, X(X_LIP), X(X_LIP + 20), R_G + 2); halve(cr)
    for ang in (30, 45, 60, 120, 135, 150):  # M8 on r 190, 12 in the full ring (6 in the half model)
        a = math.radians(ang)
        b = revolve(f'{tag}_clamp_bolt_{ang}', [(X(3), 0), (X(X_LIP + 26), 0), (X(X_LIP + 26), 6.5), (X(X_LIP + 20), 6.5), (X(X_LIP + 20), 4), (X(3), 4)], BLK, col, steps=24)
        b2 = revolve(f'{tag}_clamp_bolt_{ang}b', [(X(3), 0), (X(X_LIP + 26), 0), (X(X_LIP + 26), 6.5), (X(X_LIP + 20), 6.5), (X(X_LIP + 20), 4), (X(3), 4)], BLK, col, steps=24)
        b2.rotation_euler = (math.pi, 0, 0); bpy.context.view_layer.update()
        for bb in (b, b2): bb.location = (0, 190 * math.cos(a) if math.cos(a) > 0 else 190 * abs(math.cos(a)), 190 * math.sin(a) * (1 if ang < 90 else -1))
    # mu-metal + PE shoulder ring + springs + rear plate (simplified)
    revolve(f'{tag}_mu_metal', [(X(X_LIP + 20), R_G + 6), (X(X_EQ + 120), R_G + 6), (X(X_EQ + 120), R_G + 8), (X(X_LIP + 20), R_G + 8)], MUC, col, steps=96)
    xs, xr = X_EQ + 48, X_EQ + 175
    revolve(f'{tag}_PE_shoulder', [(X(xs - 10), rho(-38) + 0.5), (X(xs + 12), rho(-60) + 0.5), (X(xs + 12), 124), (X(xs - 10), 124)], PEC, col, steps=96)
    box(f'{tag}_rear_plate', X(xr), X(xr + 8), 0, 175, -175, 175, SUSD, col)
    for zs in (1, -1):  # PMT preload springs (3 at 120 deg; drawn on the section plane, not sectioned)
        pts = []
        for i in range(10 * 24 + 1):
            a_ = 2 * math.pi * i / 24
            pts.append((X(xs + 12) + (xr - xs - 12) * i / 240, 7.0 * math.cos(a_), zs * 103 + 7.0 * math.sin(a_)))
        cu = bpy.data.curves.new(f'{tag}_pmt_spring_{zs}', 'CURVE'); cu.dimensions = '3D'; cu.bevel_depth = 1.0
        sp = cu.splines.new('POLY'); sp.points.add(len(pts) - 1)
        for p_, q in zip(sp.points, pts): p_.co = (*q, 1)
        o_ = bpy.data.objects.new(f'{tag}_pmt_spring_{zs}', cu); o_.color = SPRC; coll(col).objects.link(o_)
    for zs in (1, -1):
        b = box(f'{tag}_tie_rod_{zs}', X(X_LIP + 20), X(xr + 8), 0, 3, zs * 168 - 3, zs * 168 + 3, (0.45, 0.45, 0.45, 1), col)
    # Gd-LS section fill, just behind the cut plane (a section drawing fills it)
    ls = bpy.data.meshes.new(f'{tag}_GdLS_fill')
    ls.from_pydata([(X(-SHOW - 40), 0.4, -H), (X(X_FACE), 0.4, -H), (X(X_FACE), 0.4, H), (X(-SHOW - 40), 0.4, H)], [], [(0, 1, 2, 3)])
    ob = bpy.data.objects.new(f'{tag}_GdLS_fill', ls); ob.color = LSC; coll(col + '_fill').objects.link(ob)
    bg = bpy.data.meshes.new(f'{tag}_air_fill')  # hides the far half-shells behind the section plane
    bg.from_pydata([(X(-1500), 0.6, -1500), (X(1500), 0.6, -1500), (X(1500), 0.6, 1500), (X(-1500), 0.6, 1500)], [], [(0, 1, 2, 3)])
    ob = bpy.data.objects.new(f'{tag}_air_fill', bg); ob.color = (1, 1, 1, 1); coll(col + '_fill').objects.link(ob)
    # end of the shown liner: zig-zag break mark is just the cut at x = -SHOW

TAG = 'FIXED' if END == 'fixed' else 'SPRING'
build_end(TAG, 0.0, bolted=(TAG == 'SPRING'))
for c_ in list(bpy.data.collections):
    if c_.name == 'tmp':
        for o in list(c_.objects): remove(o)
        bpy.data.collections.remove(c_)

# ---------------------------------------------------------------- labels
font = bpy.data.fonts.load('/usr/share/fonts/truetype/nanum/NanumGothic.ttf')
LABELS = []
def label(text, x, z, size=9.0, color=(0.08, 0.08, 0.08, 1), align='LEFT', tag='all'):
    cu = bpy.data.curves.new('lbl', 'FONT'); cu.body = text; cu.font = font; cu.size = size
    cu.align_x = align; cu.align_y = 'CENTER'
    ob = bpy.data.objects.new('lbl_' + text[:16], cu); ob.color = color; coll('labels').objects.link(ob)
    ob.matrix_world = Matrix(((1, 0, 0, x), (0, 0, -1, -300), (0, 1, 0, z), (0, 0, 0, 1)))  # face -Y
    ob['view'] = tag; LABELS.append(ob); return ob

def leader(x0, z0, x1, z1, tag='all', color=(0.15, 0.15, 0.15, 1)):
    cu = bpy.data.curves.new('ld', 'CURVE'); cu.dimensions = '3D'; cu.bevel_depth = 0.45
    sp = cu.splines.new('POLY'); sp.points.add(1)
    sp.points[0].co = (x0, -299, z0, 1); sp.points[1].co = (x1, -299, z1, 1)
    ob = bpy.data.objects.new('ld', cu); ob.color = color; coll('labels').objects.link(ob); ob['view'] = tag
    LABELS.append(ob)
    # arrow head: small dot
    bm = bmesh.new(); bmesh.ops.create_uvsphere(bm, u_segments=12, v_segments=8, radius=1.6)
    bmesh.ops.translate(bm, verts=bm.verts, vec=(x1, -299, z1))
    d = mesh_obj('ld_dot', bm, color, 'labels'); d['view'] = tag; LABELS.append(d)

def callout(text, x, z, tx, tz, tag, size=9.0, color=(0.08, 0.08, 0.08, 1)):
    al = 'LEFT' if tx >= x else 'RIGHT'
    label(text, tx, tz, size, color, align=al, tag=tag)
    leader(tx - 3 if al == 'LEFT' else tx + 3, tz, x, z, tag)

def end_labels(tag, x_off, bolted):
    X = lambda x: x + x_off
    t = tag
    callout('Gd-LS', X(-250), 0, X(-250), 0, t, 14, (0.15, 0.3, 0.6, 1)) if False else label('Gd-LS', X(-300), -20, 16, (0.12, 0.28, 0.6, 1), tag=t)
    callout('SUS 관 2 mm', X(-120), HO - 1, X(-200), 262, t)
    callout('PTFE 평판 10 mm', X(-150), PL_LO + 5, X(-200), 238, t)
    callout(f'판 뒤 LS층 {LIP + C + (SLOT_W - T) / 2:.2f} mm (죽은 LS)', X(-80), H - 2, X(-200), 286, t, 8, RED)
    callout('모자형 PTFE 끝판 10 mm\n(357 각, 볼트 없음)', X(-5), -150, X(-200), -250, t)
    callout(f'45° 모따기 {CHAMF:.0f} mm', X(-T + 2), -(R_AP + 4), X(-200), -280, t, 8)
    callout(f'칼라 (두께 {T_COL:.0f}, 빛 구멍 r {R_AP:.0f})', X(7), -(R_AP + 2.5), X(-200), -302, t, 8)
    callout(f'칼라 끝–아크릴 {GAP_ACR} mm', X(T_FL - 0.7), R_AP + 2.5, X(60), 354, t, 8, RED)
    callout(f'구멍 r {R_BORE:.0f} (반경 틈 1 mm)', X(7), R_BORE, X(60), 376, t, 8, RED)
    callout('통기 홈 (끝판 윗모서리)', X(-5), EP_HALF - 1.5, X(60), 398, t, 8)
    callout('아크릴 광가이드 (앞면 15 mm)', X(X_FACE + 8), -60, X(130), -300, t)
    callout('광학 젤 3 mm', X(X_APEX + 10), -95, X(240), -330, t)
    callout('R7081 (10")', X(X_EQ - 20), 30, X(400), 120, t)
    callout('이중 O-ring (FKM)', X(X_FACE - 1.6), 152, X(200), 330, t, 8)
    callout('클램프 링 + 스톱 스페이서 (사각)\nM8 볼트는 r 190, 모서리 쪽 12개', X(X_LIP + 10), 165, X(230), 295, t, 8)
    callout('뮤메탈', X(X_LIP + 60), R_G + 7, X(330), 245, t, 8)
    callout('PMT 예압 스프링 + 뒤판', X(X_EQ + 110), 110, X(400), 200, t, 8)
    if bolted:
        callout(f'사각 프레임 플랜지 (용접, {FR_T:.0f} mm), 외곽 {2 * FR_HALF:.0f} 각 = 관 + {FR_HALF - HO:.0f} mm', X(-10), FR_HALF - 5, X(60), 420, t, 8)
        callout(f'볼트 체결 덮개판 {T_FL:.0f} mm (창 구멍)', X(8), -(FR_HALF - 10), X(130), -345, t, 8)
        callout('사각 이중 O-ring + 리크체크 포트', X(-1.3), -OR2, X(-200), -324, t, 8)
        callout(f'M8 볼트 (반폭 {BOLT:.0f})', X(T_FL + 3), -BOLT, X(300), -300, t, 8)
        callout(f'SUS 누름 프레임 {PF_T:.0f} mm (스프링 4개는 모서리 기둥 위치,\n단면 밖: 입체 그림)', X(-T - GAP_SPR - 1), -(O_IN + 15), X(-200), -218, t, 8)
        callout(f'팽창 여유 {GAP_SPR:.0f} mm (20 °C 조립, 행정 ≥ 15 mm)', X(-T - GAP_SPR / 2), O_IN + 20, X(-200), 310, t, 8, RED)
    else:
        callout('끝 플랜지 15 mm (관에 용접)', X(T_FL / 2), HO - 5, X(60), 420, t, 8)

end_labels(TAG, 0.0, TAG == 'SPRING')

def title(text, sub, x, tag):
    label(text, x, 485, 15, tag=tag); label(sub, x, 460, 8.5, (0.35, 0.35, 0.35, 1), tag=tag)
if TAG == 'FIXED': title('고정 끝: 용접 끝 플랜지 + 모자형 PTFE 끝판 (360 셀, 실물 크기 단면)',
      '라이너 몸통이 반대쪽 스프링에 밀려 끝판을 플랜지 면에 누른다. 광학 스택은 RAT 10" 모델과 같다(구멍 r 125 → 빛 구멍 r 124).', -480, 'FIXED')
if TAG == 'SPRING': title('스프링 끝 (안 (a)): 볼트 체결 사각 덮개판 + 누름 프레임 스프링',
      f'라이너는 이 끝에서 길이 방향으로 넣는다. 프레임 플랜지가 관보다 {FR_HALF - HO:.0f} mm 튀어나와 셀 간격이 약 {2 * FR_HALF + 4:.0f} mm가 된다.', -480, 'SPRING')

# ---------------------------------------------------------------- render
sc.render.engine = 'BLENDER_WORKBENCH'
sh = sc.display.shading
sh.light = 'FLAT'; sh.color_type = 'OBJECT'; sh.show_cavity = False; sh.show_object_outline = True
sh.object_outline_color = (0.1, 0.1, 0.1)
if not sc.world: sc.world = bpy.data.worlds.new('w')
sc.world.color = (1, 1, 1)
sc.view_settings.view_transform = 'Standard'
cam_d = bpy.data.cameras.new('cam'); cam_d.clip_start = 1; cam_d.clip_end = 1e5
cam = bpy.data.objects.new('cam', cam_d); sc.collection.objects.link(cam); sc.camera = cam

def shot(name, loc, target, ortho=None, lens=40, res=(2000, 1500), view=None, fill=True, light='FLAT'):
    sh.light = light
    for ob in LABELS: ob.hide_render = not (view and ob.get('view') == view)
    for n, c_ in COLS.items():
        if n.endswith('_fill'): c_.hide_render = not fill
    sc.render.resolution_x, sc.render.resolution_y = res
    cam.location = loc
    cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    if ortho: cam_d.type = 'ORTHO'; cam_d.ortho_scale = ortho
    else: cam_d.type = 'PERSP'; cam_d.lens = lens
    sc.render.filepath = f'{OUT_DIR}/{name}.png'; bpy.ops.render.render(write_still=True)

for tag, xo in ((TAG, 0.0),):
    nm = 'fixed' if tag == 'FIXED' else 'spring'
    shot(f'end_{nm}_section', (xo + 60, -3000, 60), (xo + 60, 0, 60), ortho=1100, res=(2000, 1600), view=tag)
    # collar / chamfer detail (top of the aperture)
    shot(f'end_{nm}_collar_zoom', (xo + 5, -3000, 150), (xo + 5, 0, 150), ortho=80, res=(1600, 1200))
    # corner of the end plate / flange (top)
    shot(f'end_{nm}_rim_zoom', (xo - 10, -3000, 180), (xo - 10, 0, 180), ortho=110, res=(1600, 1200))
    # cut-away iso
    for ob in LABELS: ob.hide_render = True
    shot(f'end_{nm}_iso', (xo - 900, -1300, 800), (xo + 40, 80, 0), lens=70, res=(1800, 1300), view=None, fill=False, light='STUDIO')

for ob in LABELS: ob.hide_render = False
bpy.data.objects.remove(cam, do_unlink=True)
bpy.ops.wm.save_as_mainfile(filepath=BLEND_OUT)
print('saved', BLEND_OUT)
