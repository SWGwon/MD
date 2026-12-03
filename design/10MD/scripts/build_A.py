# Option A concept: PTFE corner posts with slots + flat PTFE plates inside a square SUS module.
# Units: 1 BU = 1 mm. Module axis along global X, gravity -Z, cross-section in (Y, Z).
import bpy, bmesh, math, sys
from mathutils import Matrix, Vector

argv = sys.argv[sys.argv.index('--') + 1:]
OUT_DIR, BLEND_OUT = argv[0], argv[1]

P = dict(
    H=180.0,      # SUS inner half-width (inner 360 mm)
    sus=2.0,      # SUS wall
    c=1.5,        # clearance post <-> SUS
    post=30.0,    # corner post size
    lip=3.0,      # post material outside the slot
    t=10.0,       # plate thickness
    slot_w=10.5,  # slot width (t + 0.5)
    slot_d=12.0,  # slot depth into the post (web to the inner block 4.5 mm)
    ins=8.0,      # plate insertion depth -> 4 mm width expansion room
    L=2000.0,     # liner length
    hole_r=125.0, # end-plate aperture radius (placeholder for a 10" PMT window)
)
p = P
o_out = p['H'] - p['c']              # post outer face
o_in = o_out - p['post']             # post inner face
s_hi = o_out - p['lip']              # slot outer edge
s_lo = s_hi - p['slot_w']            # slot inner edge
s_end = o_in + p['slot_d']           # slot bottom
pl_lo = s_lo + (p['slot_w'] - p['t']) / 2
pl_hi = pl_lo + p['t']
pl_half = o_in + p['ins']            # plate half-width

for o in list(bpy.data.objects): bpy.data.objects.remove(o, do_unlink=True)
sc = bpy.context.scene
sc.unit_settings.system = 'METRIC'; sc.unit_settings.scale_length = 0.001; sc.unit_settings.length_unit = 'MILLIMETERS'

def coll(name):
    c = bpy.data.collections.new(name); sc.collection.children.link(c); return c
C_SUS, C_POST, C_PLATE, C_END, C_TXT = (coll(n) for n in ('SUS_module', 'PTFE_corner_posts', 'PTFE_plates', 'PTFE_end_plates', 'labels'))

def prism(name, poly, x0, x1, color, col):
    """Extrude a (y,z) polygon along X."""
    bm = bmesh.new()
    vs = [bm.verts.new((x0, y, z)) for y, z in poly]
    f = bm.faces.new(vs)
    r = bmesh.ops.extrude_face_region(bm, geom=[f])
    for v in [e for e in r['geom'] if isinstance(e, bmesh.types.BMVert)]: v.co.x = x1
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    ob = bpy.data.objects.new(name, me); ob.color = color; col.objects.link(ob); return ob

def rect(y0, y1, z0, z1): return [(y0, z0), (y1, z0), (y1, z1), (y0, z1)]

WHITE, POSTC, SUSC, ENDC = (1.0, 1.0, 1.0, 1), (0.98, 0.66, 0.35, 1), (0.36, 0.42, 0.52, 1), (0.55, 0.82, 0.55, 1)
L = p['L']

# SUS module walls (flanges not modelled)
H, w = p['H'], p['sus']
sus = {
    'SUS_bottom': rect(-H - w, H + w, -H - w, -H), 'SUS_top': rect(-H - w, H + w, H, H + w),
    'SUS_left': rect(-H - w, -H, -H, H), 'SUS_right': rect(H, H + w, -H, H)}
for n, poly in sus.items(): prism(n, poly, -40, L + 40, SUSC, C_SUS)

# Corner post outline for the (+,+) corner, CCW in (y,z)
post_pp = [(o_in, o_in), (s_lo, o_in), (s_lo, s_end), (s_hi, s_end), (s_hi, o_in), (o_out, o_in),
           (o_out, o_out), (o_in, o_out), (o_in, s_hi), (s_end, s_hi), (s_end, s_lo), (o_in, s_lo)]
for sy, sz, tag in ((1, 1, 'top_right'), (-1, 1, 'top_left'), (-1, -1, 'bottom_left'), (1, -1, 'bottom_right')):
    poly = [(sy * y, sz * z) for y, z in post_pp]
    if sy * sz < 0: poly.reverse()
    prism(f'post_{tag}', poly, 0, L, POSTC, C_POST)

# Flat plates: plain rectangles, edges sit in the post slots
plates = {
    'plate_top': rect(-pl_half, pl_half, pl_lo, pl_hi), 'plate_bottom': rect(-pl_half, pl_half, -pl_hi, -pl_lo),
    'plate_right': rect(pl_lo, pl_hi, -pl_half, pl_half), 'plate_left': rect(-pl_hi, -pl_lo, -pl_half, pl_half)}
for n, poly in plates.items(): prism(n, poly, 0, L, WHITE, C_PLATE)

# End plates with PMT aperture
for n, x0, x1 in (('end_plate_near', -p['t'], 0), ('end_plate_far', L, L + p['t'])):
    ob = prism(n, rect(-o_out, o_out, -o_out, o_out), x0, x1, ENDC, C_END)
    bpy.ops.mesh.primitive_cylinder_add(vertices=96, radius=p['hole_r'], depth=4 * p['t'], location=((x0 + x1) / 2, 0, 0), rotation=(0, math.pi / 2, 0))
    cut = bpy.context.active_object
    m = ob.modifiers.new('hole', 'BOOLEAN'); m.object = cut; m.operation = 'DIFFERENCE'
    bpy.context.view_layer.objects.active = ob; bpy.ops.object.modifier_apply(modifier='hole')
    bpy.data.objects.remove(cut, do_unlink=True)

print(f"post outer {o_out}, inner {o_in}; slot {s_lo}..{s_hi} depth to {s_end}; plate {pl_lo}..{pl_hi}, half-width {pl_half}")
print(f"plate width {2*pl_half:.1f} mm, room each side {s_end-pl_half:.1f} mm; inner plate-to-plate {2*pl_lo:.1f} mm")
inner_area = (2 * pl_lo) ** 2 - 4 * (pl_lo - o_in) ** 2
print(f"LS cross-section inside liner {inner_area/1e6:.4f} m2 vs SUS inner {(2*H)**2/1e6:.4f} m2 -> {inner_area/(2*H)**2:.3f}")
vol = lambda names: sum(o_.dimensions.x * 0 for o_ in [])  # placeholder

# PTFE mass per cell (density 2.2 g/cm3)
import bmesh as _b
def volume(ob):
    bm = _b.new(); bm.from_mesh(ob.data); v = bm.calc_volume(); bm.free(); return v
ptfe = sum(volume(o_) for c_ in (C_POST, C_PLATE, C_END) for o_ in c_.objects)
print(f"PTFE volume {ptfe/1e6:.2f} L -> {ptfe*2.2e-6:.1f} kg per cell")

# ---- labels (Korean, NanumGothic) ----
font = bpy.data.fonts.load('/usr/share/fonts/truetype/nanum/NanumGothic.ttf')
def label(text, y, z, size, x=-60.0, color=(0.1, 0.1, 0.1, 1), name=None):
    cu = bpy.data.curves.new(name or text[:20], 'FONT'); cu.body = text; cu.font = font; cu.size = size
    cu.align_x = 'CENTER'; cu.align_y = 'CENTER'
    ob = bpy.data.objects.new(name or text[:20], cu); ob.color = color; C_TXT.objects.link(ob)
    # face the camera that looks along +X from -X: local X -> -Y, local Y -> +Z, local Z -> -X
    ob.matrix_world = Matrix(((0, 0, -1, x), (-1, 0, 0, y), (0, 1, 0, z), (0, 0, 0, 1)))
    return ob

# ---- render setup ----
sc.render.engine = 'BLENDER_WORKBENCH'
sh = sc.display.shading
sh.light = 'STUDIO'; sh.color_type = 'OBJECT'; sh.show_cavity = True; sh.show_object_outline = True; sh.object_outline_color = (0.15, 0.15, 0.15)
sc.world.color = (1, 1, 1) if sc.world else None
if not sc.world: sc.world = bpy.data.worlds.new('w')
sc.world.color = (0.97, 0.97, 0.97)
sc.view_settings.view_transform = 'Standard'
cam_data = bpy.data.cameras.new('cam'); cam_data.clip_end = 1e5; cam_data.clip_start = 1
cam = bpy.data.objects.new('cam', cam_data); sc.collection.objects.link(cam); sc.camera = cam

def show(colls_hidden=(), objs_hidden=()):
    for c_ in (C_SUS, C_POST, C_PLATE, C_END, C_TXT):
        c_.hide_render = c_.name in colls_hidden
    for ob in bpy.data.objects:
        if ob.type != 'CAMERA': ob.hide_render = ob.name in objs_hidden

def shot(name, loc, target, ortho=None, lens=40, res=(1400, 1000)):
    sc.render.resolution_x, sc.render.resolution_y = res
    cam.location = loc
    cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    if ortho: cam_data.type = 'ORTHO'; cam_data.ortho_scale = ortho
    else: cam_data.type = 'PERSP'; cam_data.lens = lens
    sc.render.filepath = f'{OUT_DIR}/{name}.png'; bpy.ops.render.render(write_still=True)

# 1) cross-section from the near end (end plate hidden)
txt1 = [
    label('SUS 모듈 벽 (2 mm)', 0, H + 22, 11),
    label('평판 (PTFE 10 mm)', 0, pl_lo - 16, 11),
    label('모서리 기둥\n(PTFE 30×30)', -(o_in - 38), o_in - 18, 10),
    label('Gd-LS', 0, 0, 22, color=(0.3, 0.45, 0.7, 1)),
]
show(colls_hidden=(), objs_hidden=('end_plate_near', 'end_plate_far'))
for ob in C_TXT.objects: ob.hide_render = ob not in txt1
shot('A_section', (-1500, 0, 0), (0, 0, 0), ortho=540)

# 2) corner detail (top-right post seen from the near end; screen right = -Y, so this is the top-left of the picture)
txt2 = [
    label('모서리 기둥', o_in + 6.5, o_in + 7, 2.6),
    label('윗판 →', s_end - 4.5, (pl_lo + pl_hi) / 2, 2.2),
    label('옆판\n↓', (pl_lo + pl_hi) / 2, o_in - 7, 2.2),
    label('SUS 벽', o_in - 6, H + 4.5, 2.2, color=(0.2, 0.25, 0.35, 1)),
    label(f'폭 방향 여유 {s_end - pl_half:.0f} mm', o_in + 6.5, s_lo - 2.2, 1.7, color=(0.75, 0.1, 0.1, 1)),
    label(f'SUS와의 틈 {p["c"]} mm', o_in + 6.5, o_out + 0.2, 1.5, color=(0.75, 0.1, 0.1, 1)),
    label(f'판 뒤 섬광체 층\n{p["lip"]+p["c"]+(p["slot_w"]-p["t"])/2:.2f} mm', (pl_lo + pl_hi) / 2 - 18, H + 4.5, 1.6, color=(0.75, 0.1, 0.1, 1)),
]
for ob in C_TXT.objects: ob.hide_render = ob not in txt2
cy = cz = o_in + 14
show(colls_hidden=(), objs_hidden=('end_plate_near', 'end_plate_far'))
for ob in C_TXT.objects: ob.hide_render = ob not in txt2
shot('A_corner', (-1500, cy, cz), (0, cy, cz), ortho=52)

# 3) cut-away isometric: SUS top/front walls hidden, top plate pulled out along the axis
for ob in C_TXT.objects: ob.hide_render = True
top = bpy.data.objects['plate_top']; top.location.x = -900
near = bpy.data.objects['end_plate_near']; near.location.x = -1500
show(colls_hidden=('labels',), objs_hidden=('SUS_top', 'SUS_right'))
shot('A_iso_assembly', (-1700, 1900, 1100), (500, 0, -60), lens=32)
# 4) close iso of the near end (pulled top plate entering the slots)
shot('A_iso_end', (-650, 520, 430), (0, 0, 60), lens=40)

# 5) exploded short segment (300 mm) to show the parts
for ob in list(C_POST.objects) + list(C_PLATE.objects): ob.scale.x = 0.15
off = {'plate_top': (0, 0, 70), 'plate_bottom': (0, 0, -70), 'plate_right': (0, 70, 0), 'plate_left': (0, -70, 0),
       'post_top_right': (0, 45, 45), 'post_top_left': (0, -45, 45), 'post_bottom_left': (0, -45, -45), 'post_bottom_right': (0, 45, -45)}
for n, d in off.items(): bpy.data.objects[n].location = d
show(colls_hidden=('labels', 'SUS_module', 'PTFE_end_plates'))
shot('A_exploded', (-820, 640, 470), (150, 0, -10), lens=35)
for n in off: bpy.data.objects[n].location = (0, 0, 0); bpy.data.objects[n].scale.x = 1
top.location.x = 0; near.location.x = 0
show()
for ob in C_TXT.objects: ob.hide_render = True
bpy.data.objects.remove(cam, do_unlink=True)
bpy.ops.wm.save_as_mainfile(filepath=BLEND_OUT)
print('saved', BLEND_OUT)
