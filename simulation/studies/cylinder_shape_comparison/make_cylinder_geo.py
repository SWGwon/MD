#!/usr/bin/env python3
"""Derive an equal-volume cylindrical MD geometry from the baseline MD.geo.

The baseline Gd-LS target is a 1000 (x) x 170 (y) x 170 (z) mm box.  The
cylinder keeps the 1000 mm long axis and the 28.9 L target volume, so its
inner radius is 170/sqrt(pi) = 95.912229 mm.  The stainless wall (2 mm),
end-cap apertures (diameter 143 mm), Gd-LS port plugs, PTFE border surfaces
(surface record inherited from MD.geo),
acrylic windows (5 mm), optical gel, H6527 assemblies, shields and every
material/optical record are copied unchanged from MD.geo/PMTINFO.ratdb.

Only the vessel cross-section changes.  The 97.912 mm outer radius would
intersect the HDPE floor if the axis stayed at global z=0, so the whole
detector column (target, vessel, windows, coupling, PMTs) rests on the HDPE
inner floor exactly as the box does: its axis moves to global
z=+10.912229 mm.  Analyses therefore use z relative to the detector axis.

--underfill-2l builds the data-taking configuration with 2 L less Gd-LS.
RAT has no solid for a cylinder cut by a horizontal plane, so the wetted
cylinder is modelled with extruded polygons ("genpoly"): liquid and headspace
are the inner polygon split at the liquid level, and the steel wall, end-cap
bores and port plugs reuse exactly the same vertices, so every contact face
coincides with no gap or overlap.  Each polygon has N_POLY vertices and the
area of the true circle it replaces, and the liquid level is solved so that
the headspace prism holds exactly 2,000,000 mm3 (as for the box).
"""

import argparse
import json
import math
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent
MD_DIR = HERE.parent.parent / "ratdb" / "MD"

BOX_HALF_Y = 85.0
BOX_HALF_Z = 85.0
WALL = 2.0
HALF_LENGTH = 500.0
CAVITY_OFFSET_Z = 13.0  # shield_cavity centre in global z
CAVITY_HALF_Z = 100.0

R_IN = math.sqrt(4.0 * BOX_HALF_Y * BOX_HALF_Z / math.pi)
R_OUT = R_IN + WALL
AXIS_LOCAL_Z = -CAVITY_HALF_Z + R_OUT  # vessel bottom touches the HDPE floor
AXIS_GLOBAL_Z = AXIS_LOCAL_Z + CAVITY_OFFSET_Z
APERTURE_R = 71.5

N_POLY = 360
UNDERFILL_MM3 = 2.0e6  # same missing volume as the box study (main target only)


def area_matched_circumradius(radius, n):
    """Circumradius of a regular n-gon with the area of a circle of `radius`."""
    return radius * math.sqrt(2 * math.pi / (n * math.sin(2 * math.pi / n)))


def regular_polygon(circumradius, n):
    """Clockwise (Y, Z) vertices with flat edges at the bottom and the top."""
    return [(circumradius * math.cos(a), circumradius * math.sin(a))
            for a in (-math.pi / 2 + math.pi / n - 2 * math.pi * k / n for k in range(n))]


def polygon_area(poly):
    return 0.5 * abs(sum(y0 * z1 - y1 * z0 for (y0, z0), (y1, z1) in zip(poly, poly[1:] + poly[:1])))


def clip(poly, level, keep_below):
    """Sutherland-Hodgman clip of a polygon by the horizontal line Z=level."""
    inside = (lambda z: z <= level) if keep_below else (lambda z: z >= level)
    out = []
    for (y0, z0), (y1, z1) in zip(poly, poly[1:] + poly[:1]):
        if inside(z0):
            out.append((y0, z0))
        if inside(z0) != inside(z1):
            f = (level - z0) / (z1 - z0)
            out.append((y0 + f * (y1 - y0), level))
    return out


def solve_level(poly, headspace_area):
    lo, hi = min(z for _, z in poly), max(z for _, z in poly)
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if polygon_area(clip(poly, mid, keep_below=False)) > headspace_area:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def split_blocks(text):
    """Return [(leading_comments, block_text, index)] for every RATDB table."""
    out = []
    for lead, block in re.findall(r"((?://[^\n]*\n|\s)*)(\{.*?\n\})", text, re.S):
        index = re.search(r'index:\s*"([^"]+)"', block)
        name = re.search(r'name:\s*"([^"]+)"', block).group(1)
        out.append((lead, block, index.group(1) if index else name))
    return out


def fmt(value):
    return repr(float(value))


def detector_blocks(ptfe_surface):
    z = fmt(AXIS_LOCAL_Z)
    rin, rout = fmt(R_IN), fmt(R_OUT)
    common = '  valid_begin: [0, 0],\n  valid_end: [0, 0],\n'

    def tube(index, r_max, size_z, x, material, extra="", r_min=None, rot=True,
             color="[0.0, 0.2, 1.0, 0.35]", surface=None):
        lines = [f'  name: "GEO",', f'  index: "{index}",']
        body = "{\n" + "\n".join(lines) + "\n" + common
        body += '  mother: "shield_cavity",\n  type: "tube",\n'
        if r_min is not None:
            body += f"  r_min: {fmt(r_min)},\n"
        body += f"  r_max: {r_max},\n  size_z: {fmt(size_z)},\n"
        body += f"  position: [{fmt(x)}, 0.0, {z}],\n"
        if rot:
            body += "  rotation: [0.0, -90.0, 0.0],\n"
        body += f'  material: "{material}",\n'
        if surface:
            body += f'  surface: "{surface}",\n'
        body += f"  color: {color},\n  drawstyle: \"solid\",\n{extra}}}"
        return body

    def border(index, v1, v2):
        return ("{\n" f'  name: "GEO",\n  index: "{index}",\n' + common +
                '  enable: 1,\n  mother: "shield_cavity",\n  type: "border",\n'
                f'  volume1: "{v1}",\n  volume2: "{v2}",\n  reverse: 0,\n'
                f'  surface: "{ptfe_surface}",\n  invisible: 1,\n}}')

    steel = "[0.45, 0.48, 0.52, 0.65]"
    acrylic = "[0.75, 0.9, 1.0, 0.35]"
    return [
        ("// Equal-volume cylindrical Gd-LS target: r = 170/sqrt(pi) mm.\n",
         tube("target_GdLS", rin, HALF_LENGTH, 0.0, "GdLS_RENE")),
        ("", tube("target_GdLS_port_plus", fmt(APERTURE_R), 1.0, HALF_LENGTH + 1.0,
                  "GdLS_RENE")),
        ("", tube("target_GdLS_port_minus", fmt(APERTURE_R), 1.0, -HALF_LENGTH - 1.0,
                  "GdLS_RENE")),
        ("// 2 mm stainless side wall spanning both 2 mm end caps.\n",
         tube("stainless_vessel", rout, HALF_LENGTH + WALL, 0.0, "stainless_steel",
              r_min=R_IN, color=steel, surface="stainless_steel")),
        ("// End caps with the unchanged diameter-143 mm optical aperture.\n",
         tube("stainless_endcap_plus", rin, 1.0, HALF_LENGTH + 1.0, "stainless_steel",
              r_min=APERTURE_R, color=steel, surface="stainless_steel")),
        ("", tube("stainless_endcap_minus", rin, 1.0, -HALF_LENGTH - 1.0,
                  "stainless_steel", r_min=APERTURE_R, color=steel,
                  surface="stainless_steel")),
        ("// Same inward-only PTFE effective coating on every wetted steel face.\n",
         border("ptfe_target_to_vessel", "target_GdLS", "stainless_vessel")),
        ("", border("ptfe_target_to_endcap_plus", "target_GdLS", "stainless_endcap_plus")),
        ("", border("ptfe_target_to_endcap_minus", "target_GdLS", "stainless_endcap_minus")),
        ("", border("ptfe_end_plus_to_vessel", "target_GdLS_port_plus",
                    "stainless_endcap_plus")),
        ("", border("ptfe_end_minus_to_vessel", "target_GdLS_port_minus",
                    "stainless_endcap_minus")),
        ("// 5 mm acrylic discs matching the vessel outer radius.\n",
         tube("acrylic_window_plus", rout, 2.5, HALF_LENGTH + WALL + 2.5,
              "acrylic_RENE", color=acrylic)),
        ("", tube("acrylic_window_minus", rout, 2.5, -HALF_LENGTH - WALL - 2.5,
                  "acrylic_RENE", color=acrylic)),
    ]


def underfill_blocks(ptfe_surface):
    """Polygon-based cylinder with a 2 L headspace; returns (blocks, tables, meta)."""
    z = fmt(AXIS_LOCAL_Z)
    common = '  valid_begin: [0, 0],\n  valid_end: [0, 0],\n'
    inner = regular_polygon(area_matched_circumradius(R_IN, N_POLY), N_POLY)
    rc_in = area_matched_circumradius(R_IN, N_POLY)
    apothem_in = rc_in * math.cos(math.pi / N_POLY)
    # 2 mm perpendicular wall: the outer polygon's apothem is 2 mm larger.
    outer = regular_polygon((apothem_in + WALL) / math.cos(math.pi / N_POLY), N_POLY)
    aperture = regular_polygon(area_matched_circumradius(APERTURE_R, N_POLY), N_POLY)
    level = solve_level(inner, UNDERFILL_MM3 / (2 * HALF_LENGTH))
    liquid, headspace = clip(inner, level, True), clip(inner, level, False)
    assert max(z for _, z in aperture) < level, "port plugs must stay submerged"
    assert apothem_in + WALL <= R_OUT, "outer wall would cross the HDPE floor"

    def table(name, poly):
        # Local frame of a [0,-90,0]-rotated solid: local x = -Z, local y = Y
        # (a proper rotation, so clockwise order is preserved).
        xs = ", ".join(fmt(-zz) for _, zz in poly)
        ys = ", ".join(fmt(yy) for yy, _ in poly)
        return "{\n" f'  name: "{name}",\n' + common + f"  x: [{xs}],\n  y: [{ys}],\n}}"

    def genpoly(index, poly_table, size_z, x, material, sub=None, color="[0.0, 0.2, 1.0, 0.35]",
                surface=None, invisible=False):
        body = "{\n" f'  name: "GEO",\n  index: "{index}",\n' + common
        body += f'  mother: "shield_cavity",\n  type: "genpoly",\n  poly_table: "{poly_table}",\n'
        body += f"  n_subpolygon: {1 if sub else 0},\n"
        if sub:
            body += f'  subpolygon_table_1: "{sub}",\n'
        body += f"  size_z: {fmt(size_z)},\n  position: [{fmt(x)}, 0.0, {z}],\n"
        body += "  rotation: [0.0, -90.0, 0.0],\n" f'  material: "{material}",\n'
        if surface:
            body += f'  surface: "{surface}",\n'
        body += "  invisible: 1,\n" if invisible else f'  color: {color},\n  drawstyle: "solid",\n'
        return body + "}"

    def tube(index, r_max, size_z, x, material, color):
        return ("{\n" f'  name: "GEO",\n  index: "{index}",\n' + common +
                '  mother: "shield_cavity",\n  type: "tube",\n'
                f"  r_max: {fmt(r_max)},\n  size_z: {fmt(size_z)},\n  position: [{fmt(x)}, 0.0, {z}],\n"
                '  rotation: [0.0, -90.0, 0.0],\n' f'  material: "{material}",\n'
                f'  color: {color},\n  drawstyle: "solid",\n}}')

    def border(index, v1, v2):
        return ("{\n" f'  name: "GEO",\n  index: "{index}",\n' + common +
                '  enable: 1,\n  mother: "shield_cavity",\n  type: "border",\n'
                f'  volume1: "{v1}",\n  volume2: "{v2}",\n  reverse: 0,\n'
                f'  surface: "{ptfe_surface}",\n  invisible: 1,\n}}')

    steel = "[0.45, 0.48, 0.52, 0.65]"
    acrylic = "[0.75, 0.9, 1.0, 0.35]"
    end = HALF_LENGTH + 1.0
    blocks = [
        ("// Cylinder with a 2 L top headspace (polygon model, see make_cylinder_geo.py).\n",
         genpoly("target_GdLS", "POLY_CYL_LIQUID", HALF_LENGTH, 0.0, "GdLS_RENE")),
        ("", genpoly("air_headspace_underfill_2L", "POLY_CYL_HEADSPACE", HALF_LENGTH, 0.0, "air",
                     invisible=True)),
        ("", genpoly("target_GdLS_port_plus", "POLY_CYL_APERTURE", 1.0, end, "GdLS_RENE")),
        ("", genpoly("target_GdLS_port_minus", "POLY_CYL_APERTURE", 1.0, -end, "GdLS_RENE")),
        ("", genpoly("stainless_vessel", "POLY_CYL_OUTER", HALF_LENGTH + WALL, 0.0, "stainless_steel",
                     sub="POLY_CYL_INNER", color=steel, surface="stainless_steel")),
        ("", genpoly("stainless_endcap_plus", "POLY_CYL_INNER", 1.0, end, "stainless_steel",
                     sub="POLY_CYL_APERTURE", color=steel, surface="stainless_steel")),
        ("", genpoly("stainless_endcap_minus", "POLY_CYL_INNER", 1.0, -end, "stainless_steel",
                     sub="POLY_CYL_APERTURE", color=steel, surface="stainless_steel")),
        ("// PTFE on every inward steel face, wet and dry.\n",
         border("ptfe_target_to_vessel", "target_GdLS", "stainless_vessel")),
        ("", border("ptfe_target_to_endcap_plus", "target_GdLS", "stainless_endcap_plus")),
        ("", border("ptfe_target_to_endcap_minus", "target_GdLS", "stainless_endcap_minus")),
        ("", border("ptfe_end_plus_to_vessel", "target_GdLS_port_plus", "stainless_endcap_plus")),
        ("", border("ptfe_end_minus_to_vessel", "target_GdLS_port_minus", "stainless_endcap_minus")),
        ("", border("ptfe_headspace_to_vessel", "air_headspace_underfill_2L", "stainless_vessel")),
        ("", border("ptfe_headspace_to_endcap_plus", "air_headspace_underfill_2L", "stainless_endcap_plus")),
        ("", border("ptfe_headspace_to_endcap_minus", "air_headspace_underfill_2L", "stainless_endcap_minus")),
        ("// 5 mm acrylic discs matching the vessel outer radius.\n",
         tube("acrylic_window_plus", R_OUT, 2.5, HALF_LENGTH + WALL + 2.5, "acrylic_RENE", acrylic)),
        ("", tube("acrylic_window_minus", R_OUT, 2.5, -HALF_LENGTH - WALL - 2.5, "acrylic_RENE", acrylic)),
    ]
    tables = [table("POLY_CYL_LIQUID", liquid), table("POLY_CYL_HEADSPACE", headspace),
              table("POLY_CYL_INNER", inner), table("POLY_CYL_OUTER", outer),
              table("POLY_CYL_APERTURE", aperture)]
    meta = {"n_polygon_vertices": N_POLY,
            "liquid_level_above_axis_mm": level,
            "liquid_level_global_z_mm": AXIS_GLOBAL_Z + level,
            "headspace_height_mm": max(z for _, z in inner) - level,
            "headspace_volume_L": polygon_area(headspace) * 2 * HALF_LENGTH / 1e6,
            "main_liquid_volume_L": polygon_area(liquid) * 2 * HALF_LENGTH / 1e6,
            "inner_polygon_area_over_circle": polygon_area(inner) / (math.pi * R_IN**2),
            "port_top_below_level_mm": level - max(z for _, z in aperture),
            "outer_wall_bottom_clearance_to_floor_mm": R_OUT - (apothem_in + WALL)}
    return blocks, tables, meta


REPLACED = {"target_GdLS", "air_headspace_underfill_2L", "target_GdLS_port_plus",
            "target_GdLS_port_minus", "stainless_vessel", "ptfe_target_to_vessel",
            "ptfe_end_plus_to_vessel", "ptfe_end_minus_to_vessel",
            "ptfe_headspace_to_vessel", "acrylic_window_plus", "acrylic_window_minus"}
POS_TABLES = ["COUPLINGINFO_MD_5inch", "PMTINFO_MD_5inch",
              "H6527CASEINFO_MD_5inch", "H6527HOUSINGINFO_MD_5inch"]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--output-dir", type=pathlib.Path)
    ap.add_argument("--underfill-2l", action="store_true",
                    help="2 L-underfilled polygon model (data-taking configuration)")
    args = ap.parse_args()
    if args.output_dir is None:
        args.output_dir = HERE / "generated" / ("underfill_2L" if args.underfill_2l else "")
    args.output_dir.mkdir(parents=True, exist_ok=True)

    geo_blocks = split_blocks((MD_DIR / "MD.geo").read_text())
    # Inner-reflector surface is inherited from the box's target border.
    ptfe_surface = next(re.search(r'surface:\s*"([^"]+)"', b).group(1)
                        for _, b, idx in geo_blocks if idx == "ptfe_target_to_vessel")
    out = [f"// GENERATED by {pathlib.Path(__file__).name} from ratdb/MD/MD.geo; do not edit.\n"
           f"// Cylinder: inner r={R_IN:.6f} mm, outer r={R_OUT:.6f} mm, axis global "
           f"z={AXIS_GLOBAL_Z:.6f} mm.\n"]
    if args.underfill_2l:
        blocks, poly_tables, underfill_meta = underfill_blocks(ptfe_surface)
        (args.output_dir / "CYLINDER_POLYGONS.ratdb").write_text(
            f"// GENERATED by {pathlib.Path(__file__).name} --underfill-2l; do not edit.\n"
            + "\n\n".join(poly_tables) + "\n")
    else:
        blocks, underfill_meta = detector_blocks(ptfe_surface), {}
    inserted = False
    for lead, block, index in geo_blocks:
        if index in REPLACED:
            if not inserted:
                out += [lead + b for lead, b in blocks]
                inserted = True
            continue
        for table in POS_TABLES:
            block = block.replace(f'"{table}"', f'"{table}_CYL"')
        out.append(lead + block)
    (args.output_dir / "MD_cylinder.geo").write_text("\n\n".join(s.strip("\n") for s in out) + "\n")

    # Placement tables: shield_cavity-local tables move to AXIS_LOCAL_Z, the
    # global PMTINFO table to AXIS_GLOBAL_Z; x, directions and types unchanged.
    pmt_blocks = {idx: b for _, b, idx in split_blocks((MD_DIR / "PMTINFO.ratdb").read_text())}
    pos_out = [f"// GENERATED by {pathlib.Path(__file__).name}; z shifted to the cylinder axis.\n"]
    for table in POS_TABLES:
        block = pmt_blocks[table].replace(f'"{table}"', f'"{table}_CYL"')
        new_z = AXIS_GLOBAL_Z if table == "PMTINFO_MD_5inch" else AXIS_LOCAL_Z
        block, n = re.subn(r"\n  z:\s*\[[^\]]*\]", f"\n  z: [{fmt(new_z)}, {fmt(new_z)}]", block)
        assert n == 1, table
        pos_out.append(block)
    (args.output_dir / "CYLINDER_POSINFO.ratdb").write_text("\n\n".join(pos_out) + "\n")

    meta = {"r_in_mm": R_IN, "r_out_mm": R_OUT, "half_length_mm": HALF_LENGTH,
            "axis_global_z_mm": AXIS_GLOBAL_Z, "box_axis_global_z_mm": 0.0,
            "target_volume_L": math.pi * R_IN**2 * 2 * HALF_LENGTH / 1e6,
            "box_target_volume_L": 8 * HALF_LENGTH * BOX_HALF_Y * BOX_HALF_Z / 1e6,
            "top_outer_surface_global_z_mm": AXIS_GLOBAL_Z + R_OUT,
            "box_top_outer_surface_global_z_mm": BOX_HALF_Z + WALL,
            "inner_reflector_surface": ptfe_surface, **underfill_meta}
    (args.output_dir / "cylinder_geometry.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
