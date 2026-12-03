# 3D-print fit test of option A, v2: adds the window-end flange and the top-hat PTFE end plate.
# 1:3 scale, all parts on one 256x256 bed. Units: 1 BU = 1 mm. Print axis = Z.
# Parts:
#   tube   - SUS stand-in whose floor is the welded end flange (15/3 = 5 mm) with the window bore
#   tophat - PTFE end plate (3.4 mm) + collar that lines the flange bore, 45 deg chamfer on the LS side,
#            vent notch in the collar; collar stops 0.5 mm short of the flange outer face (= acrylic)
#   4 corner posts (printed standing, inside the bore hole), 4 flat plates (printed flat)
# Usage: blender -b --factory-startup --python build_print_v2.py -- OUT_DIR
import bpy, bmesh, math, sys, os
from mathutils import Vector

OUT = sys.argv[sys.argv.index('--') + 1:][0]
os.makedirs(OUT, exist_ok=True)

SCALE = 1 / 3
P = dict(
    H=180.0 * SCALE,         # 60   tube inner half-width
    tube_w=2.0,              # tube wall
    c=0.6,                   # post <-> tube clearance
    post=12.0, lip=1.6, t=3.4, slot_clr=0.25, ins=2.7, gap=1.3,   # as v1
    L=50.0,                  # test-section length
    fl_h=15.0 * SCALE,       # 5    end flange thickness
    bore_r=130.0 * SCALE,    # 43.3 flange bore (enlarged 125 -> 130 for the collar)
    col_t=1.6,               # collar wall (5/3 -> 1.6, 4 perimeters)
    col_rclr=0.4,            # radial clearance collar <-> bore (1 mm full scale; 0.4 for FDM)
    win_gap=0.5,             # collar end -> acrylic face (1.5 mm full scale)
    chamfer=2.6,             # 45 deg chamfer on the LS side of the aperture (~8 mm full scale)
    vent_w=1.6,              # vent notch width in the collar
    margin=4.0, spacing=5.0, bed=256.0,
)
p = P
o_out = p['H'] - p['c']; o_in = o_out - p['post']
slot_w = p['t'] + 2 * p['slot_clr']
s_hi = o_out - p['lip']; s_lo = s_hi - slot_w; s_end = o_in + p['ins'] + p['gap']
pl_lo = s_lo + p['slot_clr']; pl_hi = pl_lo + p['t']; pl_half = o_in + p['ins']
assert s_end < s_lo
r_co = p['bore_r'] - p['col_rclr']; r_ci = r_co - p['col_t']; col_len = p['fl_h'] - p['win_gap']

for o in list(bpy.data.objects): bpy.data.objects.remove(o, do_unlink=True)
sc = bpy.context.scene
C_BED = bpy.data.collections.new('bed_layout'); sc.collection.children.link(C_BED)
C_ASM = bpy.data.collections.new('assembled_preview'); sc.collection.children.link(C_ASM)

def prism(name, poly, z0, z1, col, color):
    bm = bmesh.new()
    f = bm.faces.new([bm.verts.new((x, y, z0)) for x, y in poly])
    r = bmesh.ops.extrude_face_region(bm, geom=[f])
    for v in [e for e in r['geom'] if isinstance(e, bmesh.types.BMVert)]: v.co.z = z1
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    ob = bpy.data.objects.new(name, me); ob.color = color; col.objects.link(ob); return ob

def rect(x0, x1, y0, y1): return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]

def boolean(ob, other, op='DIFFERENCE'):
    m = ob.modifiers.new('b', 'BOOLEAN'); m.operation = op; m.solver = 'EXACT'; m.object = other
    bpy.context.view_layer.objects.active = ob; bpy.ops.object.modifier_apply(modifier=m.name)
    bpy.data.objects.remove(other, do_unlink=True)

def cyl(r, z0, z1, cx, cy, r2=None):
    if r2 is None:
        bpy.ops.mesh.primitive_cylinder_add(vertices=160, radius=r, depth=z1 - z0, location=(cx, cy, (z0 + z1) / 2))
    else:
        bpy.ops.mesh.primitive_cone_add(vertices=160, radius1=r, radius2=r2, depth=z1 - z0, location=(cx, cy, (z0 + z1) / 2))
    return bpy.context.active_object

TUBEC, POSTC, PLATEC, ENDC, ACRC = (0.36, 0.42, 0.52, 1), (0.98, 0.66, 0.35, 1), (1, 1, 1, 1), (0.55, 0.82, 0.55, 1), (0.55, 0.78, 0.95, 1)
H, tw = p['H'], p['tube_w']
tube_h = p['fl_h'] + p['t'] + p['L'] + 0.6

def make_tube(name, col, cx=0, cy=0):
    ob = prism(name, rect(cx - H - tw, cx + H + tw, cy - H - tw, cy + H + tw), 0, tube_h, col, TUBEC)
    boolean(ob, prism('c1', rect(cx - H, cx + H, cy - H, cy + H), p['fl_h'], tube_h + 1, col, TUBEC))
    boolean(ob, cyl(p['bore_r'], -1, p['fl_h'] + 1, cx, cy))
    return ob

post_pp = [(o_in, o_in), (s_lo, o_in), (s_lo, s_end), (s_hi, s_end), (s_hi, o_in), (o_out, o_in),
           (o_out, o_out), (o_in, o_out), (o_in, s_hi), (s_end, s_hi), (s_end, s_lo), (o_in, s_lo)]

def post_poly(sx, sy, dx=0, dy=0):
    poly = [(sx * x + dx, sy * y + dy) for x, y in post_pp]
    return poly[::-1] if sx * sy < 0 else poly

def make_tophat(name, col, cx, cy, z0, flip=False):
    """Print orientation: LS face on z0, collar pointing +z. flip=True mirrors about z0 (collar down)."""
    t = p['t']
    ob = prism(name, rect(cx - o_out, cx + o_out, cy - o_out, cy + o_out), z0, z0 + t, col, ENDC)
    boolean(ob, cyl(r_co, z0 + t - 0.5, z0 + t + col_len, cx, cy), 'UNION')
    boolean(ob, cyl(r_ci, z0 - 1, z0 + t + col_len + 1, cx, cy))
    ch = p['chamfer']
    boolean(ob, cyl(r_ci + ch + 1, z0 - 1, z0 + ch, cx, cy, r2=r_ci))   # 45 deg cone
    vw = p['vent_w']
    boolean(ob, prism('vent', rect(cx - vw / 2, cx + vw / 2, cy + r_ci - 1, cy + r_co + 1), z0 + t, z0 + t + col_len + 1, col, ENDC))
    if flip:
        for v in ob.data.vertices: v.co.z = 2 * z0 - v.co.z
        ob.data.flip_normals()
    return ob

# ---------------- bed layout (exported) ----------------
m, sp = p['margin'], p['spacing']
tube_o = 2 * (H + tw)
bed = []
tcx = m + tube_o / 2; tcy = m + tube_o / 2
bed.append(make_tube('tube_with_end_flange', C_BED, tcx, tcy))
ecx = m + tube_o + sp + o_out; ecy = m + o_out
bed.append(make_tophat('tophat_end_plate', C_BED, ecx, ecy, 0))
y0 = m + tube_o + sp
pw = 2 * pl_half
for i in range(2):
    for j in range(2):
        x = m + i * (pw + sp); y = y0 + j * (p['L'] + sp)
        bed.append(prism(f'plate_{2*i+j+1}', rect(x, x + pw, y, y + p['L']), 0, p['t'], C_BED, PLATEC))
# posts inside the bore hole of the tube floor (2x2, 6 mm apart)
for i in (-1, 1):
    for j in (-1, 1):
        x_lo = tcx + (3 if i > 0 else -15); y_lo = tcy + (3 if j > 0 else -15)
        bed.append(prism(f'post_{i}{j}', post_poly(1, 1, x_lo - o_in, y_lo - o_in), 0, p['L'], C_BED, POSTC))
far = max(math.hypot(tcx + dx - tcx, tcy + dy - tcy) for dx in (-15, 15) for dy in (-15, 15))
assert far < p['bore_r'] - 3, 'posts too close to the bore edge'

xs = [v.co.x for o in bed for v in o.data.vertices]; ys = [v.co.y for o in bed for v in o.data.vertices]
print(f'BED extent x {min(xs):.1f}..{max(xs):.1f}  y {min(ys):.1f}..{max(ys):.1f}  (bed {p["bed"]}); post corner to bore edge {p["bore_r"]-far:.1f}')
assert min(xs) >= 0 and min(ys) >= 0 and max(xs) <= p['bed'] and max(ys) <= p['bed']
for o in bed:
    bm = bmesh.new(); bm.from_mesh(o.data)
    print(f'MANIFOLD {o.name}: non-manifold edges {sum(not e.is_manifold for e in bm.edges)}'); bm.free()

def export(objs, path):
    bpy.ops.object.select_all(action='DESELECT')
    for o in objs: o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.export_mesh.stl(filepath=path, use_selection=True, global_scale=1.0, use_scene_unit=False, ascii=False)

export(bed, f'{OUT}/A_print_v2_full_bed.stl')
export([bed[0]], f'{OUT}/A_print_v2_tube_with_flange.stl')
export([bed[1]], f'{OUT}/A_print_v2_tophat_end_plate.stl')
export([bed[2]], f'{OUT}/A_print_v2_plate_x4.stl')
export([bed[6]], f'{OUT}/A_print_v2_post_x4.stl')

# ---------------- assembled preview (not exported) ----------------
AX = 400
asm = [make_tube('asm_tube', C_ASM, AX, 0)]
zt = p['fl_h']                              # flange inner face
asm.append(make_tophat('asm_tophat', C_ASM, AX, 0, zt + p['t'], flip=True))   # plate zt..zt+t, collar down into the bore
z0, z1 = zt + p['t'], zt + p['t'] + p['L']
for sx, sy in ((1, 1), (-1, 1), (-1, -1), (1, -1)):
    asm.append(prism(f'asm_post_{sx}{sy}', post_poly(sx, sy, AX), z0, z1, C_ASM, POSTC))
for n, r in (('py', rect(AX - pl_half, AX + pl_half, pl_lo, pl_hi)), ('my', rect(AX - pl_half, AX + pl_half, -pl_hi, -pl_lo)),
             ('px', rect(AX + pl_lo, AX + pl_hi, -pl_half, pl_half)), ('mx', rect(AX - pl_hi, AX - pl_lo, -pl_half, pl_half))):
    asm.append(prism(f'asm_plate_{n}', r, z0, z1, C_ASM, PLATEC))
acr = cyl(55.0, -5.0, 0.0, AX, 0); acr.name = 'asm_acrylic_standin'; acr.color = ACRC
for c in acr.users_collection: c.objects.unlink(acr)
C_ASM.objects.link(acr); asm.append(acr)

print(f'TOPHAT collar r {r_ci:.2f}..{r_co:.2f} (bore {p["bore_r"]:.2f}), length {col_len:.2f}, gap to acrylic {p["win_gap"]}, '
      f'aperture d {2*r_ci:.1f} (full scale {2*r_ci*3:.0f}), chamfer {p["chamfer"]}')

# ---------------- renders ----------------
sc.render.engine = 'BLENDER_WORKBENCH'
sh = sc.display.shading; sh.color_type = 'OBJECT'; sh.light = 'STUDIO'; sh.show_cavity = True
sh.show_object_outline = True
sc.view_settings.view_transform = 'Standard'
sc.world = bpy.data.worlds.new('w') if sc.world is None else sc.world
sc.world.color = (0.97, 0.97, 0.97)
sc.render.resolution_x = sc.render.resolution_y = 1400
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); sc.collection.objects.link(cam); sc.camera = cam
bpy.ops.mesh.primitive_plane_add(size=p['bed'], location=(p['bed'] / 2, p['bed'] / 2, -0.3))
bed_plane = bpy.context.active_object; bed_plane.color = (0.80, 0.83, 0.86, 1)

def shot(path, loc, look, ortho=None, lens=50, res=(1400, 1400)):
    cam.location = loc
    cam.rotation_euler = (Vector(look) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    cam.data.type = 'ORTHO' if ortho else 'PERSP'
    if ortho: cam.data.ortho_scale = ortho
    cam.data.lens = lens; cam.data.clip_end = 5000
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.filepath = path; bpy.ops.render.render(write_still=True)

C_ASM.hide_render = True
shot(f'{OUT}/A_print_v2_bed_top.png', (128, 128, 600), (128, 128, 0), ortho=270)
shot(f'{OUT}/A_print_v2_bed_iso.png', (128 - 260, 128 - 300, 330), (128, 128, 10), lens=40)
C_ASM.hide_render = False; C_BED.hide_render = True; bed_plane.hide_render = True; sh.show_cavity = False
# view from below the flange: the acrylic stand-in hidden, collar visible in the bore
acr.hide_render = True
shot(f'{OUT}/A_print_v2_from_window_side.png', (AX + 120, -150, -170), (AX, 0, 10), lens=45)
acr.hide_render = False
# half section through the axis (remove y > 0)
for o in asm:
    boolean(o, prism('half', rect(AX - 200, AX + 200, 0, 200), -50, 200, C_ASM, TUBEC))
shot(f'{OUT}/A_print_v2_section.png', (AX + 60, 260, 120), (AX, 0, 15), lens=50)
shot(f'{OUT}/A_print_v2_section_zoom.png', (AX + 44, 300, 3), (AX + 44, 0, 3), ortho=26)
bpy.ops.wm.save_as_mainfile(filepath=f'{OUT}/A_print_v2.blend')
