#!/usr/bin/env python3
"""Generate init/e1mev/cs137 macros for W x W x L mm MD boxes.

W is the inner Gd-LS width, L the inner Gd-LS length.  Everything else follows
ratdb/MD: 2 mm stainless wall, diameter-143 mm apertures with 2 mm Gd-LS ports,
5 mm acrylic matched to the vessel face, 2 mm gel, one H6527 per end.  The
shield cavity keeps the baseline clearances (13 mm per side, vessel on the HDPE
floor, 500 mm per end beyond the Gd-LS) inside 100 mm HDPE + 50 mm Pb.  W=170,
L=1000, fill=full reproduces the RATDB default geometry.

Fill modes:
  full  Gd-LS fills the vessel.
  2L    exactly 2 L less Gd-LS (air headspace height 2e6 / (W L) mm).
  hs12  the data-taking air layer of the 170 x 1000 box kept at constant height
        (2e6 / (170 * 1000) = 11.7647 mm) for every W and L.
The underfill modes enable the RATDB headspace volume and its PTFE border, as in
studies/ibd_fill_comparison/initialize_underfill_2L.mac.

PMT options:
  5   baseline: diameter-143 mm apertures, flat acrylic window, 2 mm gel, H6527.
  10  10-inch Hamamatsu R7081 (hemispherical glass, RAT "r7081" outline) per
      end, coupled through a machined acrylic light guide with a concave cup
      and 3 mm of cast optical gel (see write_10inch_ratdb).  The end-plate
      aperture is the largest circle that stays wetted:
      min(W/2 - 1, W/2 - headspace - 1.7, 125) mm.  Stem suffix "_p10".

Reflector: --reflectivity R replaces the flat R = 0.50 of the paper-tuned PTFE
border surface (OPTICS[ptfe_md_tuned_r050], same ground-GLISUR model) with R
on every Gd-LS/vessel border.  Stem suffix "_r" + 100 R (e.g. "_r095").

Usage: make_macros.py --widths 170 180 --lengths 1000 --fill 2L [--pmt 10] [--reflectivity 0.95]
"""

import argparse
import math
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
OUT = SCRIPT_DIR / "macros"
STUDY = "{MD_RATPAC_PROJECT_ROOT}/simulation/studies/box_width_scan/macros"
COMMON = "{MD_RATPAC_PROJECT_ROOT}/simulation/studies/cylinder_shape_comparison/output_common.mac"
APERTURE_R = 71.5
HS12 = 2.0e6 / (170.0 * 1000.0)

# 10-inch end cap (local frame of the gel cup: origin at the PMT equator,
# +z toward the target).  R7081 outline from RAT PMT[r7081].
R7081_Z = [96.7, 40.0, 0.0, -40.0, -90.0, -142.0]
R7081_RHO = [0.0, 111.0, 130.0, 111.0, 42.25, 42.25]
R7081_ZO = [-40.0, 0.0, 0.0, 40.0, -142.0]
T_GEL = 3.0        # cast optical gel around the glass [mm]
T_WIN = 15.0       # acrylic between Gd-LS port and gel at the apex [mm]
R_GUIDE = 140.0    # acrylic light-guide outer radius [mm]
R_AP10_MAX = 125.0  # end-plate aperture cap, just outside the photocathode
EQ10 = 2.0 + T_WIN + T_GEL + R7081_Z[0]  # PMT equator beyond the Gd-LS end face
RATDB10 = "md_10inch_endcap.ratdb"


def g(v):
    """Compact float formatting that keeps the earlier macros byte-identical."""
    return repr(float(v)) if float(v) != int(v) else f"{float(v):.1f}"


def stem(w, length, fill, pmt=5, refl=None):
    return (f"box{w}" + ("" if length == 1000 else f"_L{length}") + ("" if fill == "full" else f"_{fill}")
            + ("" if pmt == 5 else "_p10") + ("" if refl is None else f"_r{round(100 * refl):03d}"))


def headspace(w, length, fill):
    return {"full": 0.0, "2L": 2.0e6 / (w * length), "hs12": HS12}[fill]


def r7081_rho(z):
    """Outer radius of the RAT r7081 torus stack at local z (0 outside)."""
    for i in range(len(R7081_ZO)):
        z1, z2 = R7081_Z[i], R7081_Z[i + 1]
        if not z2 <= z <= z1:
            continue
        r1, r2, z0 = R7081_RHO[i], R7081_RHO[i + 1], R7081_ZO[i]
        if r1 == r2:
            return r1
        a = ((r1 ** 2 + (z1 - z0) ** 2) - (r2 ** 2 + (z2 - z0) ** 2)) / (2 * (r1 - r2))
        b2 = (r1 - a) ** 2 + (z1 - z0) ** 2
        return a + math.sqrt(max(b2 - (z - z0) ** 2, 0.0))
    return 0.0


def gel_profile():
    """(z, r) of the glass outline dilated by T_GEL, on a 1 mm grid.

    The dilation of a solid of revolution is the revolution of its meridian
    dilation: r(z) = max over |dz| <= t of rho(z + dz) + sqrt(t^2 - dz^2).
    """
    zlo, zhi = R7081_Z[-1] - T_GEL, R7081_Z[0] + T_GEL
    zs = [zhi - k for k in range(int(zhi - zlo))] + [zlo]
    out = []
    for z in zs:
        r = 0.0
        for k in range(-30, 31):
            dz = T_GEL * k / 30
            if R7081_Z[-1] <= z + dz <= R7081_Z[0]:
                r = max(r, r7081_rho(z + dz) + math.sqrt(max(T_GEL ** 2 - dz ** 2, 0.0)))
        out.append((z, r))
    out[0] = (zhi, 0.0)
    return out[::-1]  # increasing z


def write_10inch_ratdb():
    """Static RATDB tables of the 10-inch end caps; positions are set per box."""
    prof = gel_profile()
    zs = [round(z, 4) for z, _ in prof]
    rs = [round(r, 4) for _, r in prof]
    front = [(z, r) for z, r in zip(zs, rs) if z >= 0.0]
    gz = [z for z, _ in front] + [R7081_Z[0] + T_GEL + T_WIN]
    gmin = [r for _, r in front] + [0.0]
    gmax = [R_GUIDE] * len(gz)
    # Always print a decimal point: RATDB reads an all-integer list as int[].
    arr = lambda v: "[" + ", ".join(repr(round(float(x), 4)) for x in v) + "]"
    tables = []
    for k, (side, sgn, corr) in enumerate([("plus", 1, 1.15454795159), ("minus", -1, 0.866139859003)]):
        orient = f"[{-sgn:.1f}, 0.0, 0.0]"
        tables.append(f"""{{
  name: "GEO",
  index: "endcap10_{k}_{side}_guide",
  valid_begin: [0, 0],
  valid_end: [0, 0],
  mother: "shield_cavity",
  type: "revolve",
  z: {arr(gz)},
  r_min: {arr(gmin)},
  r_max: {arr(gmax)},
  position: [{sgn * (500 + EQ10):.1f}, 0.0, -13.0],
  orientation: {orient},
  material: "acrylic_RENE",
  color: [0.75, 0.9, 1.0, 0.35],
  drawstyle: "solid",
}}

{{
  name: "GEO",
  index: "endcap10_{k}_{side}_gel",
  valid_begin: [0, 0],
  valid_end: [0, 0],
  mother: "shield_cavity",
  type: "revolve",
  z: {arr(zs)},
  r_min: {arr([0.0] * len(zs))},  // explicit: without r_min RAT reads (r, z) as a contour
  r_max: {arr(rs)},
  position: [{sgn * (500 + EQ10):.1f}, 0.0, -13.0],
  orientation: {orient},
  material: "optical_gel_rtv27905",
  color: [1.0, 0.65, 0.1, 0.5],
  drawstyle: "solid",
}}

// The PMT sits at the gel-cup origin.  RAT converts PMTINFO positions to the
// mother frame by translation only, so the direction is given in the cup's
// own (rotated) frame: +z, toward the target.
{{
  name: "PMTINFO_MD_10inch_{side}",
  valid_begin: [0, 0],
  valid_end: [0, 0],
  x: [{sgn * (500 + EQ10):.1f}],
  y: [0.0],
  z: [0.0],
  dir_x: [0.0],
  dir_y: [0.0],
  dir_z: [1.0],
  type: [1],
  channel_number: [{k}],
  efficiency_corr: [{corr}],
}}

{{
  name: "GEO",
  index: "pmt10_{k}_{side}",
  valid_begin: [0, 0],
  valid_end: [0, 0],
  mother: "endcap10_{k}_{side}_gel",
  type: "pmtarray",
  pmt_model: "r7081_md",
  pmt_detector_type: "idpmt",
  sensitive_detector: "/mydet/pmt/inner",
  pos_table: "PMTINFO_MD_10inch_{side}",
  orientation: "manual",
}}
""")
    text = f"""// 10-inch end caps for the MD box study (generated by make_macros.py; do not edit).
// Per end, from the Gd-LS outward: 2 mm stainless end plate with a Gd-LS-filled
// aperture, a machined acrylic light guide (flat {T_WIN:g} mm face toward the
// target, concave cup matching the bulb, outer radius {R_GUIDE:g} mm), {T_GEL:g} mm of cast
// optical gel around the glass, and a Hamamatsu R7081 (RAT r7081 outline).
// The gel shell continues {T_GEL:g} mm around the back of the bulb only because
// it is the PMT's mother volume; it is optically irrelevant there.
// Local frame of guide and gel: origin at the PMT equator, +z toward target.

{{
name: "PMT",
index: "r7081_md",
valid_begin: [0,0],
valid_end: [0,0],
construction: "toroidal",
dynode_material: "stainless_steel",
glass_material: "glass",
pmt_vacuum_material: "pmt_vacuum",
// Same photocathode response as the tuned H6527 model, so the comparison is
// geometric; the efficiency rolls off between rho 110 and 126.5 mm
// (R7081: >= 220 mm effective diameter), as in RAT PMT[r7081pe].
photocathode_surface: "photocathode_h6527",
photocathode_MINrho: 110.0,
photocathode_MAXrho: 126.5,
mirror_surface: "mirror",
dynode_surface: "stainless_steel",
dynode_radius: 27.5,
dynode_top: -5.9,
wall_thickness: 3.0,
z_edge: {arr(R7081_Z)},
rho_edge: {arr(R7081_RHO)},
z_origin: {arr(R7081_ZO)},
}}

""" + "\n".join(tables)
    (OUT / RATDB10).write_text(text)


def aperture10(w, hs):
    r = min(w / 2 - 1, R_AP10_MAX)
    if hs:
        r = min(r, w / 2 - hs - 1.7)
    return r


def init_macro(w, length, fill, pmt=5, refl=None):
    hs = headspace(w, length, fill)
    h, v, c, hl = w / 2, w / 2 + 2, w / 2 + 15, length / 2
    if pmt == 10:
        c = max(c, R_GUIDE + 20)
    if pmt == 5 and hs and w / 2 - hs < APERTURE_R:
        raise SystemExit(f"W={w} L={length} {fill}: liquid level {w / 2 - hs:.2f} mm above the axis is below "
                         f"the {APERTURE_R} mm aperture top; the 2 mm ports would need a cut model")
    lines = [
        f"# MD box with a {w} x {w} x {length} mm Gd-LS target, fill {fill}, {pmt}-inch PMTs "
        f"(generated by make_macros.py).",
    ]
    if hs:
        lines.append(f"# Air headspace {hs:.6f} mm under the vessel roof "
                     f"({hs * w * length * 1e-6:.4f} L); liquid top {w / 2 - hs:.4f} mm above the axis.")
    lines += [
        "/control/getEnv MD_RATPAC_PROJECT_ROOT",
        "/rat/db/load {MD_RATPAC_PROJECT_ROOT}/simulation/ratdb/MD",
        '/rat/db/set DETECTOR geo_file "{MD_RATPAC_PROJECT_ROOT}/simulation/ratdb/MD/MD.geo"',
    ]
    if pmt == 10:
        lines.append(f"/rat/db/load {STUDY}/{RATDB10}")
    world_t = max(1200.0, c + 250)  # the lead shield reaches c + 150
    if length != 1000 or world_t > 1200:
        wx = hl + 850 if length != 1000 else 1350.0  # MD.geo default for L = 1000
        lines.append(f"/rat/db/set GEO[world] size [{g(wx)},{g(world_t)},{g(world_t)}]")
    lines += [
        f"/rat/db/set GEO[lead_shield] size [{g(hl + 650)},{g(c + 150)},{g(c + 150)}]",
        f"/rat/db/set GEO[hdpe_shield] size [{g(hl + 600)},{g(c + 100)},{g(c + 100)}]",
        f"/rat/db/set GEO[shield_cavity] size [{g(hl + 500)},{g(c)},{g(c)}]",
        f"/rat/db/set GEO[target_GdLS] size [{g(hl)},{g(h)},{g(h - hs / 2)}]",
    ]
    if hs:
        lines += [
            f"/rat/db/set GEO[target_GdLS] position [0.0,0.0,{g(-13 - hs / 2)}]",
            f"/rat/db/set GEO[air_headspace_underfill_2L] size [{g(hl)},{g(h)},{g(hs / 2)}]",
            f"/rat/db/set GEO[air_headspace_underfill_2L] position [0.0,0.0,{g(-13 + h - hs / 2)}]",
            "/rat/db/set GEO[air_headspace_underfill_2L] enable 1",
            "/rat/db/set GEO[ptfe_headspace_to_vessel] enable 1",
        ]
    lines += [
        f"/rat/db/set GEO[stainless_vessel] size [{g(v)},{g(v)},{g(hl + 2)}]",
        f"/rat/db/set GEO[acrylic_window_plus] size [{g(v)},{g(v)},2.5]",
        f"/rat/db/set GEO[acrylic_window_minus] size [{g(v)},{g(v)},2.5]",
    ]
    if pmt == 10:
        r = aperture10(w, hs)
        lines.append(f"# Aperture radius {r:g} mm; PMT equator {EQ10:g} mm beyond each Gd-LS end face.")
        lines += [f"/rat/db/set GEO[{n}] enable 0" for n in (
            "pmts", "optical_coupling", "h6527_magnetic_shield_case", "h6527_socket_housing",
            "acrylic_window_plus", "acrylic_window_minus")]
        lines += [
            f"/rat/db/set GEO[stainless_vessel] r_hole [{g(r)}]",
            f"/rat/db/set GEO[target_GdLS_port_plus] r_max {g(r)}",
            f"/rat/db/set GEO[target_GdLS_port_minus] r_max {g(r)}",
            f"/rat/db/set GEO[target_GdLS_port_plus] position [{g(hl + 1)},0.0,-13.0]",
            f"/rat/db/set GEO[target_GdLS_port_minus] position [{g(-hl - 1)},0.0,-13.0]",
        ]
        for k, (side, sgn) in enumerate([("plus", 1), ("minus", -1)]):
            x = g(sgn * (hl + EQ10))
            lines += [
                f"/rat/db/set GEO[endcap10_{k}_{side}_guide] position [{x},0.0,-13.0]",
                f"/rat/db/set GEO[endcap10_{k}_{side}_gel] position [{x},0.0,-13.0]",
                f"/rat/db/set PMTINFO_MD_10inch_{side} x [{x}]",
            ]
    elif length != 1000:
        # End-cap stack moves with the vessel ends (offsets from the Gd-LS end face):
        # port +1, acrylic +4.5, gel +8, PMT origin +13, case +80, housing +337 mm.
        lines += [
            f"/rat/db/set GEO[target_GdLS_port_plus] position [{g(hl + 1)},0.0,-13.0]",
            f"/rat/db/set GEO[target_GdLS_port_minus] position [{g(-hl - 1)},0.0,-13.0]",
            f"/rat/db/set GEO[acrylic_window_plus] position [{g(hl + 4.5)},0.0,-13.0]",
            f"/rat/db/set GEO[acrylic_window_minus] position [{g(-hl - 4.5)},0.0,-13.0]",
            f"/rat/db/set COUPLINGINFO_MD_5inch x [{g(hl + 8)},{g(-hl - 8)}]",
            f"/rat/db/set PMTINFO_MD_5inch x [{g(hl + 13)},{g(-hl - 13)}]",
            f"/rat/db/set H6527CASEINFO_MD_5inch x [{g(hl + 80)},{g(-hl - 80)}]",
            f"/rat/db/set H6527HOUSINGINFO_MD_5inch x [{g(hl + 337)},{g(-hl - 337)}]",
        ]
    if refl is not None:
        lines.append(f"# PTFE border reflectivity {refl} instead of the paper-tuned 0.50.")
        lines.append(f"/rat/db/set OPTICS[ptfe_md_tuned_r050] REFLECTIVITY_value2 [{g(refl)},{g(refl)}]")
    lines.append("/run/initialize")
    return "\n".join(lines) + "\n"


def e1_macro(w, length, fill, pmt=5, refl=None):
    s = stem(w, length, fill, pmt, refl)
    return f"""# 1 MeV isotropic electrons, uniform over every Gd-LS volume ({s}).
# Do not add /run/beamOn; simulation/run.sh appends the worker event count.
/control/getEnv MD_RATPAC_PROJECT_ROOT
/control/execute {STUDY}/init_{s}.mac
/control/execute {COMMON}
/generator/clear
/generator/add combo gun2:regexfill:poisson
/generator/pos/set ^target_GdLS(_port_(plus|minus))?$
/generator/vtx/set e- 0.0 0.0 0.0 0.0 1.0 1.0
"""


def cs_macro(w, length, fill, pmt=5, refl=None):
    s = stem(w, length, fill, pmt, refl)
    z = f"{w / 2 + 2 + 0.1:.1f}"
    return f"""# Isotropic 661.657 keV gamma 0.1 mm above the {s} outer top (global x=0, z={z} mm).
# Do not add /run/beamOn; simulation/run.sh appends the worker event count.
/control/getEnv MD_RATPAC_PROJECT_ROOT
/control/execute {STUDY}/init_{s}.mac
/control/execute {COMMON}
/generator/clear
/generator/add combo gun2:point:poisson
/generator/pos/set 0.0 0.0 {z}
/generator/vtx/set gamma 0.0 0.0 0.0 0.0 0.661657 0.661657 0.0 0.0 0.0 1
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--widths", type=int, nargs="+", required=True)
    ap.add_argument("--lengths", type=int, nargs="+", default=[1000])
    ap.add_argument("--fill", choices=["full", "2L", "hs12"], default="full")
    ap.add_argument("--pmt", type=int, choices=[5, 10], default=5)
    ap.add_argument("--reflectivity", type=float, default=None)
    args = ap.parse_args()
    OUT.mkdir(exist_ok=True)
    if args.pmt == 10:
        write_10inch_ratdb()
    for length in args.lengths:
        for w in args.widths:
            r = args.reflectivity
            s = stem(w, length, args.fill, args.pmt, r)
            (OUT / f"init_{s}.mac").write_text(init_macro(w, length, args.fill, args.pmt, r))
            (OUT / f"{s}_e1mev.mac").write_text(e1_macro(w, length, args.fill, args.pmt, r))
            (OUT / f"{s}_cs137_top.mac").write_text(cs_macro(w, length, args.fill, args.pmt, r))
            print(s)


if __name__ == "__main__":
    main()
