# 3D-print fit test of option A (corner posts + flat plates), 1:3 scale, all parts on one 256x256 bed.
# Units: 1 BU = 1 mm. Print axis = Z. Parts:
#   tube (SUS stand-in, with a bottom ledge = far-end stop), 4 corner posts (printed standing),
#   4 flat plates (printed flat), 1 end plate with the PMT aperture.
# Usage: blender -b --factory-startup --python build_print.py -- OUT_DIR
import bpy, bmesh, math, sys, os

OUT = sys.argv[sys.argv.index('--') + 1:][0]
os.makedirs(OUT, exist_ok=True)

SCALE = 1 / 3
FULL = dict(H=180.0, post=30.0, lip=3.0, t=10.0, ins=8.0, gap=4.0, L=150.0, hole_r=125.0)
# Print-specific values (min. wall ~4 perimeters, FDM clearances); geometry otherwise = FULL * SCALE
P = dict(
    H=FULL['H'] * SCALE,     # 60   tube inner half-width
    tube_w=2.0,              # tube wall
    c=0.6,                   # post <-> tube clearance
    post=12.0,               # corner post (10 at true scale; widened for printability)
    lip=1.6,                 # post wall outside the slot
    t=3.4,                   # plate thickness (10/3, rounded to 0.2 mm layers)
    slot_clr=0.25,           # per side, slot vs plate
    ins=2.7,                 # plate insertion (8/3)
    gap=1.3,                 # width-expansion gap at slot bottom (4/3)
    L=50.0,                  # test-section length
    ledge_w=4.5, ledge_h=1.6,
    hole_r=FULL['hole_r'] * SCALE,
    margin=4.0, spacing=5.0, bed=256.0,
)
p = P
o_out = p['H'] - p['c']; o_in = o_out - p['post']
slot_w = p['t'] + 2 * p['slot_clr']
s_hi = o_out - p['lip']; s_lo = s_hi - slot_w; s_end = o_in + p['ins'] + p['gap']
pl_lo = s_lo + p['slot_clr']; pl_hi = pl_lo + p['t']; pl_half = o_in + p['ins']
assert s_end < s_lo, 'slot bottoms would cut the post in two'
web = s_lo - s_end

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

def cut(ob, cutter):
    m = ob.modifiers.new('cut', 'BOOLEAN'); m.operation = 'DIFFERENCE'; m.solver = 'EXACT'; m.object = cutter
    bpy.context.view_layer.objects.active = ob; bpy.ops.object.modifier_apply(modifier=m.name)
    bpy.data.objects.remove(cutter, do_unlink=True)

TUBEC, POSTC, PLATEC, ENDC = (0.36, 0.42, 0.52, 1), (0.98, 0.66, 0.35, 1), (1, 1, 1, 1), (0.55, 0.82, 0.55, 1)
H, tw = p['H'], p['tube_w']
tube_h = p['ledge_h'] + p['L'] + p['t'] + 0.4

def make_tube(name, col, cx=0, cy=0):
    ob = prism(name, rect(cx - H - tw, cx + H + tw, cy - H - tw, cy + H + tw), 0, tube_h, col, TUBEC)
    cut(ob, prism('c1', rect(cx - H, cx + H, cy - H, cy + H), p['ledge_h'], tube_h + 1, col, TUBEC))
    hi = H - p['ledge_w']
    cut(ob, prism('c2', rect(cx - hi, cx + hi, cy - hi, cy + hi), -1, tube_h + 1, col, TUBEC))
    return ob

post_pp = [(o_in, o_in), (s_lo, o_in), (s_lo, s_end), (s_hi, s_end), (s_hi, o_in), (o_out, o_in),
           (o_out, o_out), (o_in, o_out), (o_in, s_hi), (s_end, s_hi), (s_end, s_lo), (o_in, s_lo)]

def post_poly(sx, sy, dx=0, dy=0):
    poly = [(sx * x + dx, sy * y + dy) for x, y in post_pp]
    return poly[::-1] if sx * sy < 0 else poly

def make_end(name, col, cx, cy, z0):
    ob = prism(name, rect(cx - o_out, cx + o_out, cy - o_out, cy + o_out), z0, z0 + p['t'], col, ENDC)
    bpy.ops.mesh.primitive_cylinder_add(vertices=128, radius=p['hole_r'], depth=4 * p['t'], location=(cx, cy, z0))
    cut(ob, bpy.context.active_object)
    return ob

# ---------------- bed layout (exported) ----------------
m, sp = p['margin'], p['spacing']
tube_o = 2 * (H + tw)
bed = []
tcx = m + tube_o / 2; tcy = m + tube_o / 2
bed.append(make_tube('tube_sus_standin', C_BED, tcx, tcy))
ecx = m + tube_o + sp + o_out; ecy = m + o_out
bed.append(make_end('end_plate', C_BED, ecx, ecy, 0))
y0 = m + tube_o + sp
pw = 2 * pl_half
for i in range(2):
    for j in range(2):
        x = m + i * (pw + sp); y = y0 + j * (p['L'] + sp)
        bed.append(prism(f'plate_{2*i+j+1}', rect(x, x + pw, y, y + p['L']), 0, p['t'], C_BED, PLATEC))
px0 = m + 2 * pw + 2 * sp
for i in range(2):
    for j in range(2):
        dx = px0 + i * (p['post'] + 2 * sp) - o_in; dy = y0 + 6 + j * (p['post'] + 2 * sp) - o_in
        bed.append(prism(f'post_{2*i+j+1}', post_poly(1, 1, dx, dy), 0, p['L'], C_BED, POSTC))

xs = [v.co.x for o in bed for v in o.data.vertices]; ys = [v.co.y for o in bed for v in o.data.vertices]
print(f'BED extent x {min(xs):.1f}..{max(xs):.1f}  y {min(ys):.1f}..{max(ys):.1f}  (bed {p["bed"]})')
assert min(xs) >= 0 and min(ys) >= 0 and max(xs) <= p['bed'] and max(ys) <= p['bed']

def export(objs, path):
    bpy.ops.object.select_all(action='DESELECT')
    for o in objs: o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.export_mesh.stl(filepath=path, use_selection=True, global_scale=1.0, use_scene_unit=False, ascii=False)

export(bed, f'{OUT}/A_print_1to3_full_bed.stl')
export([bed[0]], f'{OUT}/A_print_tube.stl')
export([bed[1]], f'{OUT}/A_print_end_plate.stl')
export([bed[2]], f'{OUT}/A_print_plate_x4.stl')
export([bed[6]], f'{OUT}/A_print_post_x4.stl')

# ---------------- assembled preview (not exported) ----------------
AX = 300  # offset so it does not overlap the bed layout
make_tube('asm_tube', C_ASM, AX, 0)
z0, z1 = p['ledge_h'], p['ledge_h'] + p['L']
for sx, sy in ((1, 1), (-1, 1), (-1, -1), (1, -1)):
    prism(f'asm_post_{sx}{sy}', post_poly(sx, sy, AX), z0, z1, C_ASM, POSTC)
for n, r in (('py', rect(AX - pl_half, AX + pl_half, pl_lo, pl_hi)), ('my', rect(AX - pl_half, AX + pl_half, -pl_hi, -pl_lo)),
             ('px', rect(AX + pl_lo, AX + pl_hi, -pl_half, pl_half)), ('mx', rect(AX - pl_hi, AX - pl_lo, -pl_half, pl_half))):
    prism(f'asm_plate_{n}', r, z0 + (25 if n == 'py' else 0), z1 + (25 if n == 'py' else 0), C_ASM, PLATEC)
make_end('asm_end_plate', C_ASM, AX, 0, z1 + 30)

print(f'PRINT o_out {o_out:.2f} o_in {o_in:.2f} slot {s_lo:.2f}..{s_hi:.2f} (w {slot_w:.2f}) bottom {s_end:.2f} web {web:.2f}')
print(f'PRINT plate {pw:.1f} x {p["L"]} x {p["t"]}  pl {pl_lo:.2f}..{pl_hi:.2f}  tube {tube_o:.0f} sq x {tube_h:.1f} h  end plate {2*o_out:.1f} sq, hole d {2*p["hole_r"]:.1f}')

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
bpy.context.active_object.color = (0.80, 0.83, 0.86, 1)

def shot(path, loc, look, ortho=None, lens=50):
    from mathutils import Vector
    cam.location = loc
    cam.rotation_euler = (Vector(look) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    cam.data.type = 'ORTHO' if ortho else 'PERSP'
    if ortho: cam.data.ortho_scale = ortho
    cam.data.lens = lens; cam.data.clip_end = 5000
    sc.render.filepath = path; bpy.ops.render.render(write_still=True)

bed_plane = bpy.context.active_object
for o in bed:
    bm = bmesh.new(); bm.from_mesh(o.data)
    print(f'MANIFOLD {o.name}: non-manifold edges {sum(not e.is_manifold for e in bm.edges)}'); bm.free()
C_ASM.hide_render = True
shot(f'{OUT}/A_print_bed_top.png', (128, 128, 600), (128, 128, 0), ortho=270)
shot(f'{OUT}/A_print_bed_iso.png', (128 - 260, 128 - 300, 330), (128, 128, 10), lens=40)
C_ASM.hide_render = False; C_BED.hide_render = True; bed_plane.hide_render = True; sh.show_cavity = False
shot(f'{OUT}/A_print_assembled.png', (AX + 150, -190, 260), (AX, 0, 40), lens=45)
bpy.ops.wm.save_as_mainfile(filepath=f'{OUT}/A_print_1to3.blend')
