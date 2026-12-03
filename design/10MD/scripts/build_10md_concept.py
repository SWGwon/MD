# 10MD module: concept-level model for the manufacturer (2026-11-18).
#   blender -b --factory-startup --python build_10md_concept.py -- OUT_DIR BLEND_OUT
# Only the essential concept (user design /home/sgwon/MD/design/10MD/models/10md_design.blend):
# SUS U-channel tube + lid, PTFE reflector on every Gd-LS face incl. the lid, welded SUS bulkhead with a
# round acrylic window (no holes in the acrylic) between target and a mineral-oil PMT chamber at each end, one 10" PMT per end (immersed),
# welded end plate; PMT cartridge (hatch + frame + PMT) slides in through it; LS fill plugs on the lid.
# Gd-LS sealed (no bag, no gas); its thermal expansion (~4.3 L over 20 K) is taken inside the module by 4 standard
# metal bellows per oil chamber (corners; LS inside, oil outside). Oil chamber: N2 space + passive vent cap on the oil
# fill port. No calibration tube.
# Joining, seals, wall/PTFE/acrylic thicknesses are left to the manufacturer; the values drawn
# here are placeholders. Same frame as the user file: metres, axis along Y, Z up.
import bpy, bmesh, math, sys
from mathutils import Matrix, Vector

argv = sys.argv[sys.argv.index('--') + 1:]
OUT_DIR, BLEND_OUT = argv[0], argv[1]
U = 1e-3
H, HT, ZC, TS = 180.0, 360.0, 180.0, 2.0      # inner half width, inner height, axis, wall (placeholder)
TP = 5.0                                       # PTFE (placeholder)
Y_ACR, T_BH, T_ACR = 1000.0, 10.0, 20.0         # SUS bulkhead LS face, bulkhead / acrylic thickness (placeholders)
R_WIN, R_ACR = 140.0, 165.0                    # bulkhead window opening, round acrylic window
Y_END = 1430.0                                 # end plate inner face: PMT chamber = 400 from the window oil face (1030)
R_AP = 125.0                                   # PTFE end mask aperture (= RAT 10" model)
R_HATCH = 172.0

for o in list(bpy.data.objects): bpy.data.objects.remove(o, do_unlink=True)
sc = bpy.context.scene
sc.unit_settings.system = 'METRIC'; sc.unit_settings.length_unit = 'MILLIMETERS'
COLS = {}
def coll(n):
    if n not in COLS:
        c = bpy.data.collections.new(n); sc.collection.children.link(c); COLS[n] = c
    return COLS[n]

SUS = (0.62, 0.65, 0.70, 1); PTFEC = (0.96, 0.96, 0.96, 1); ACRC = (0.62, 0.86, 0.97, 1)
PMTC = (0.25, 0.27, 0.30, 1); PORT = (0.15, 0.45, 0.85, 1); CAL = (0.55, 0.35, 0.75, 1)

def make(name, bm, color, col):
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-3)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bmesh.ops.scale(bm, vec=(U, U, U), verts=bm.verts)
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    ob = bpy.data.objects.new(name, me); ob.color = color; coll(col).objects.link(ob); return ob

def add_box(bm, x0, x1, y0, y1, z0, z1):
    r = bmesh.ops.create_cube(bm, size=1.0)
    for v in r['verts']:
        v.co = Vector(((x0 + x1) / 2 + v.co.x * (x1 - x0), (y0 + y1) / 2 + v.co.y * (y1 - y0), (z0 + z1) / 2 + v.co.z * (z1 - z0)))

def add_cyl(bm, p0, p1, r, segs=32):
    p0 = Vector(p0); p1 = Vector(p1); d = p1 - p0
    M = Matrix.Translation((p0 + p1) / 2) @ d.to_track_quat('Z', 'Y').to_matrix().to_4x4()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs, radius1=r, radius2=r, depth=d.length, matrix=M)

def add_rev(bm, prof, segs=72):
    vs = [bm.verts.new((0.0, a, ZC + r)) for a, r in prof]
    es = [bm.edges.new((vs[i], vs[(i + 1) % len(vs)])) for i in range(len(vs))]
    bmesh.ops.spin(bm, geom=vs + es, cent=(0, 0, ZC), axis=(0, 1, 0), angle=2 * math.pi, steps=segs, use_merge=True)

def boolean(ob, cutter_bm):
    cut = make('_cut', cutter_bm, (0, 0, 0, 1), 'tmp')
    m = ob.modifiers.new('b', 'BOOLEAN'); m.object = cut; m.operation = 'DIFFERENCE'; m.solver = 'EXACT'
    dg = bpy.context.evaluated_depsgraph_get(); dg.update()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
    ob.modifiers.remove(m); old = ob.data; ob.data = me; bpy.data.meshes.remove(old)
    bpy.data.objects.remove(cut, do_unlink=True)

def bm_box(*a): bm = bmesh.new(); add_box(bm, *a); return bm

# R7081 silhouette (RAT profile), apex on the acrylic dry face
ZE = [96.7, 40.0, 0.0, -40.0, -90.0, -142.0]; RE = [0.0, 111.0, 130.0, 111.0, 42.25, 42.25]; ZO = [-40.0, 0.0, 0.0, 40.0, -142.0]
def rho(z):
    for i in range(5):
        if z > ZE[i] or z < ZE[i + 1]: continue
        if RE[i] == RE[i + 1]: return RE[i]
        a = ((ZE[i + 1] - ZE[i]) * (ZE[i + 1] + ZE[i] - 2 * ZO[i]) / (RE[i + 1] - RE[i]) + RE[i + 1] + RE[i]) / 2
        return a + math.sqrt(max((ZE[i] - ZO[i]) ** 2 + (RE[i] - a) ** 2 - (z - ZO[i]) ** 2, 0.0))
    return 0.0

# ---- shell: U channel, lid, welded end plates with round PMT hatches
bm = bmesh.new()
add_box(bm, -H - TS, H + TS, -Y_END - TS, Y_END + TS, -TS, 0)
add_box(bm, H, H + TS, -Y_END - TS, Y_END + TS, 0, HT); add_box(bm, -H - TS, -H, -Y_END - TS, Y_END + TS, 0, HT)
make('SUS_U_channel', bm, SUS, 'shell')
# Lids split: target lid (bolted, its seal loop runs only around the target: both side ledges + both
# bulkhead tops, so it never crosses the LS/oil boundary) and separate PMT-chamber lids.
# The bolting flange is bent INWARD (ledge under the lid), so nothing sticks out sideways.
LEDGE = 20.0
bm = bmesh.new()
for sx in (1, -1):
    add_box(bm, min(sx * H, sx * (H - LEDGE)), max(sx * H, sx * (H - LEDGE)), -Y_ACR, Y_ACR, HT - TS, HT)   # inward ledges
make('SUS_inward_ledges', bm, SUS, 'shell')
bm = bmesh.new(); add_box(bm, -H - TS, H + TS, -Y_ACR - 5, Y_ACR + 5, HT, HT + TS)
for sx in (1, -1):
    for k in range(20):
        yy = -950 + 100 * k
        add_cyl(bm, (sx * (H - LEDGE / 2), yy, HT + TS), (sx * (H - LEDGE / 2), yy, HT + TS + 4), 5.0, 6)
make('SUS_target_lid_bolted', bm, SUS, 'lid')
for s in (1, -1):
    y0, y1 = sorted((s * (Y_ACR + 5), s * (Y_END + 10)))
    make(f'SUS_chamber_lid_{"B" if s > 0 else "A"}', bm_box(-H - TS, H + TS, y0 + (1 if s > 0 else 0), y1 - (0 if s > 0 else 1), HT, HT + TS), (0.55, 0.58, 0.63, 1), 'lid_ch')
# LS fill plugs on the target lid (flush, used once before stacking)
bm = bmesh.new()
for yy in (-900, 900): add_cyl(bm, (0, yy, HT + TS), (0, yy, HT + TS + 1.0), 14, 24)
make('LS_fill_plugs_on_lid', bm, (0.20, 0.22, 0.26, 1), 'lid')
for s in (1, -1):
    E = "B" if s > 0 else "A"
    # welded end plate with a round PMT hatch (round O-ring, shortest seal below the oil level)
    ob = make(f'SUS_end_plate_{E}', bm_box(-H, H, min(s * Y_END, s * (Y_END + 10)), max(s * Y_END, s * (Y_END + 10)), 0, HT), SUS, 'shell')
    cut = bmesh.new(); add_cyl(cut, (0, s * (Y_END - 5), ZC), (0, s * (Y_END + 15), ZC), R_HATCH - 15, 64); boolean(ob, cut)
    y0 = s * (Y_END + 10); y1 = s * (Y_END + 18)
    bm = bmesh.new(); add_cyl(bm, (0, y0, ZC), (0, y1, ZC), R_HATCH, 64)
    add_cyl(bm, (0, y1, ZC), (0, y1 + s * 20, ZC), 10, 16)                       # cable feedthrough
    for k in range(12):
        a = math.radians(15 + 30 * k); r = R_HATCH - 8
        add_cyl(bm, (r * math.cos(a), y1, ZC + r * math.sin(a)), (r * math.cos(a), y1 + s * 5, ZC + r * math.sin(a)), 4.5, 6)
    make(f'PMT_hatch_{E}', bm, (0.48, 0.51, 0.57, 1), f'cartridge_{E}')
    # oil ports in the welded end plate corners: fill (top, with a passive vent cap: desiccant + anti-spill), drain (bottom)
    bm = bmesh.new()
    for x, z in ((-155, 335), (155, 25)): add_cyl(bm, (x, y0, z), (x, y0 + s * 35, z), 7, 16)
    make(f'oil_ports_{E}', bm, PORT, 'shell')
    bm = bmesh.new(); add_cyl(bm, (-155, y0 + s * 35, 335), (-155, y0 + s * 75, 335), 16, 24)
    make(f'oil_vent_cap_{E}', bm, (0.85, 0.88, 0.95, 1), 'shell')

# ---- LS thermal-expansion compensator, self-contained in each module: 4 standard metal bellows (OD ~80)
# in the four corners of each oil chamber (outside the PMT cartridge envelope r ~150). Inside: LS, through a
# short neck welded to a corner hole of the SUS bulkhead (outside the window clamp ring); outside: oil.
# Free end capped and guided. Oil side breathes through the vent cap on the oil fill port.
RB_ = 40.0; OFF = 138.0
for s_ in (1, -1):
    E_ = "B" if s_ > 0 else "A"
    bm = bmesh.new()
    for sx in (1, -1):
        for sz in (1, -1):
            cx, cz = sx * OFF, ZC + sz * OFF
            y_b = Y_ACR + T_BH
            add_cyl(bm, (cx, s_ * (Y_ACR - 1), cz), (cx, s_ * (y_b + 35), cz), 9, 16)              # neck (welded)
            y0 = y_b + 35
            add_cyl(bm, (cx, s_ * y0, cz), (cx, s_ * (y0 + 4), cz), RB_ + 2, 32)                   # base flange
            for k in range(16):
                ya_ = y0 + 4 + 17.5 * k
                add_cyl(bm, (cx, s_ * ya_, cz), (cx, s_ * (ya_ + 9), cz), RB_, 32)                  # convolutions
                add_cyl(bm, (cx, s_ * (ya_ + 9), cz), (cx, s_ * (ya_ + 17.5), cz), RB_ - 9, 32)
            ye = y0 + 4 + 17.5 * 16
            add_cyl(bm, (cx, s_ * ye, cz), (cx, s_ * (ye + 5), cz), RB_ + 2, 32)                     # end cap
            add_cyl(bm, (cx, s_ * (ye + 5), cz), (cx, s_ * Y_END, cz), 4, 12)                        # guide rod
    make(f'LS_corner_bellows_{E_}', bm, (0.62, 0.48, 0.78, 1), 'bellows')


# ---- PTFE reflector on every Gd-LS face (bottom, sides, lid) + end masks on the acrylic
bm = bmesh.new()
add_box(bm, -H + TP, H - TP, -Y_ACR, Y_ACR, 0, TP)
add_box(bm, -H, -H + TP, -Y_ACR, Y_ACR, 0, HT); add_box(bm, H - TP, H, -Y_ACR, Y_ACR, 0, HT)
make('PTFE_bottom_sides', bm, PTFEC, 'ptfe')
make('PTFE_lid', bm_box(-H + LEDGE, H - LEDGE, -Y_ACR, Y_ACR, HT - TP, HT), PTFEC, 'ptfe_lid')
for s in (1, -1):
    ob = make(f'PTFE_end_mask_{"B" if s > 0 else "A"}', bm_box(-H + TP, H - TP, min(s * (Y_ACR - TP), s * Y_ACR), max(s * (Y_ACR - TP), s * Y_ACR), TP, HT - TP), PTFEC, 'ptfe')
    cut = bmesh.new(); add_cyl(cut, (0, s * (Y_ACR - TP - 2), ZC), (0, s * (Y_ACR + 2), ZC), R_AP, 64); boolean(ob, cut)
    # welded SUS bulkhead (the LS/oil wall) with a window; round acrylic window on its oil side (O-ring),
    # no hole through the acrylic. Pipes crossing the wall are welded into the SUS bulkhead.
    yb0, yb1 = sorted((s * Y_ACR, s * (Y_ACR + T_BH)))
    ob = make(f'SUS_bulkhead_{"B" if s > 0 else "A"}', bm_box(-H, H, yb0, yb1, 0, HT), SUS, 'window')
    cut = bmesh.new(); add_cyl(cut, (0, yb0 - 1, ZC), (0, yb1 + 1, ZC), R_WIN, 64); boolean(ob, cut)
    bm = bmesh.new(); add_cyl(bm, (0, s * (Y_ACR + T_BH), ZC), (0, s * (Y_ACR + T_BH + T_ACR), ZC), R_ACR, 64)
    make(f'acrylic_window_{"B" if s > 0 else "A"}', bm, ACRC, 'window')
    E = "B" if s > 0 else "A"
    # window clamp ring (fixed, holds the acrylic on the bulkhead); its bore is the cartridge's front guide
    bm = bmesh.new(); add_rev(bm, [(Y_ACR + T_BH + T_ACR, 145), (Y_ACR + T_BH + T_ACR + 8, 145), (Y_ACR + T_BH + T_ACR + 8, 175), (Y_ACR + T_BH + T_ACR, 175)])
    if s < 0: bmesh.ops.scale(bm, vec=(1, -1, 1), verts=bm.verts)
    make(f'window_clamp_ring_{E}', bm, SUS, 'window')
    # PMT cartridge = hatch + frame + PMT, inserted and removed as one piece through the end-plate bore.
    # PMT face sits GAP mm in front of the acrylic (oil gap, no contact or preload needed).
    GAP = 10.0
    ya = Y_ACR + T_BH + T_ACR + GAP; yeq = ya + 96.7; yb = yeq + 200
    prof = [(ya + 96.7 - zz, rho(zz)) for zz in [96.7 - 0.5 * i for i in range(0, 478)]] + [(yeq + 142, 0.0)]
    bm = bmesh.new(); add_rev(bm, prof); add_cyl(bm, (0, yeq + 142, ZC), (0, yb, ZC), 40, 32)
    add_cyl(bm, (0, yb, ZC), (0, Y_END + 18, ZC), 4, 12)                                     # cable to the hatch gland
    if s < 0: bmesh.ops.scale(bm, vec=(1, -1, 1), verts=bm.verts)
    make(f'PMT_R7081_{E}', bm, PMTC, f'cartridge_{E}')
    yf = Y_ACR + T_BH + T_ACR + 4
    bm = bmesh.new()
    add_rev(bm, [(yf, 136), (yf + 12, 136), (yf + 12, 144), (yf, 144)])                     # front guide ring
    add_rev(bm, [(yeq - 7, 131), (yeq + 7, 131), (yeq + 7, 139), (yeq - 7, 139)])           # equator holding ring
    add_rev(bm, [(yb + 4, 22), (yb + 9, 22), (yb + 9, 139), (yb + 4, 139)])                 # rear plate behind the base
    for k in range(4):
        a = math.radians(45 + 90 * k)
        add_cyl(bm, (135 * math.cos(a), yf, ZC + 135 * math.sin(a)), (135 * math.cos(a), Y_END + 10, ZC + 135 * math.sin(a)), 4, 12)
    if s < 0: bmesh.ops.scale(bm, vec=(1, -1, 1), verts=bm.verts)
    make(f'cartridge_frame_{E}', bm, (0.85, 0.55, 0.20, 1), f'cartridge_{E}')

for c in list(bpy.data.collections):
    if c.name == 'tmp':
        for o in list(c.objects): bpy.data.objects.remove(o, do_unlink=True)
        bpy.data.collections.remove(c)
COLS.pop('tmp', None)

# ---- renders
sc.render.engine = 'BLENDER_WORKBENCH'
sh = sc.display.shading
sh.light = 'STUDIO'; sh.color_type = 'OBJECT'; sh.show_cavity = True; sh.cavity_type = 'WORLD'
sh.show_object_outline = True; sh.object_outline_color = (0.1, 0.1, 0.1)
if not sc.world: sc.world = bpy.data.worlds.new('w')
sc.world.color = (1, 1, 1); sc.view_settings.view_transform = 'Standard'
sc.render.film_transparent = False
cam_d = bpy.data.cameras.new('cam'); cam_d.clip_start = 0.05; cam_d.clip_end = 50
cam = bpy.data.objects.new('cam', cam_d); sc.collection.objects.link(cam); sc.camera = cam
def shot(name, loc, target, lens, res):
    sc.render.resolution_x, sc.render.resolution_y = res
    cam.location = Vector(loc) * U
    cam.rotation_euler = (Vector(target) * U - cam.location).to_track_quat('-Z', 'Y').to_euler()
    cam_d.type = 'PERSP'; cam_d.lens = lens
    sc.render.filepath = f'{OUT_DIR}/{name}.png'; bpy.ops.render.render(write_still=True)

# exploded: lids lifted, end-B PMT cartridge (hatch + frame + PMT) pulled out
def move(col, d):
    for o in COLS[col].objects: o.location = Vector(o.location) + Vector(d) * U
move('lid', (0, 0, 650)); move('ptfe_lid', (0, 0, 380)); move('lid_ch', (0, 0, 250))
move('cartridge_B', (0, 750, 0))
shot('concept_exploded', (3700, 3400, 2500), (0, 450, 250), 50, (2400, 1500))
move('lid', (0, 0, -650)); move('ptfe_lid', (0, 0, -380)); move('lid_ch', (0, 0, -250))
move('cartridge_B', (0, -750, 0))

# 4 x 4 stack (instances of the closed module)
root = bpy.data.collections.new('MODULE')
for c in list(COLS.values()):
    sc.collection.children.unlink(c); root.children.link(c)
sc.collection.children.link(root)
stack = bpy.data.collections.new('STACK'); sc.collection.children.link(stack)
for i in range(4):
    for j in range(4):
        e = bpy.data.objects.new(f'm{i}{j}', None); e.instance_type = 'COLLECTION'; e.instance_collection = root
        e.location = (((i - 1.5) * (2 * H + 2 * TS + 4)) * U, 0, (j * (HT + 2 * TS + 4) + TS) * U); stack.objects.link(e)
bpy.context.view_layer.layer_collection.children['MODULE'].exclude = True
shot('concept_stack', (4300, 5200, 3300), (0, 0, 750), 45, (1800, 1400))
bpy.context.view_layer.layer_collection.children['MODULE'].exclude = False
bpy.data.collections.remove(stack)
bpy.data.objects.remove(cam, do_unlink=True)
for o in list(bpy.data.objects):
    if o.type == 'EMPTY': bpy.data.objects.remove(o, do_unlink=True)
bpy.ops.wm.save_as_mainfile(filepath=BLEND_OUT)
print('saved', BLEND_OUT)
