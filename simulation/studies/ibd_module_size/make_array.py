#!/usr/bin/env python3
"""Write an N x N module-array geometry for the IBD containment study.

The array is built on the monolithic box_width_scan geometry whose Gd-LS
envelope is W_env = N W + (N - 1) t_wall (make_macros.py --widths W_env
--lengths L --fill full).  The envelope volume becomes stainless steel and
N x N Gd-LS cells of W x W x L are placed in it, so neighbouring cells are
separated by t_wall of steel (two 2 mm vessel walls by default) or, with
--wall-material, of another material (e.g. acrylic_RENE: thin optical
separators in one shared tank; the stem then ends in _acr{t_wall}).  The end
ports are filled with steel (disabling them breaks RAT border surfaces); end
caps and PMTs are not modelled per cell, which does not matter for truth
energy deposits.

--liner-ptfe T models the thick-PTFE liner of the next module inside each
W x W x L steel module (W, L = steel inner size): a dead (non-scintillating)
Gd-LS layer of --liner-back B mm (gap + post skin behind the plates, default
4.75), then T mm PTFE, then the active Gd-LS cell of W - 2 (B + T) by
L - 2 T (end plates sit directly on the end flanges).  Corner posts are not
modelled (about 1 % of the cross-section).  Stem suffix "_ptfe{T}" (+ "_b{B}"
unless B = 4.75).

Outputs (array_macros/):
  array{N}x{N}_{W}_L{L}.ratdb       cell GEO tables
  init_array{N}x{N}_{W}_L{L}.mac    geometry init (box_width_scan init + cells)
"""
import argparse
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
GEOM = HERE.parent / "box_width_scan" / "macros"
OUT = HERE / "array_macros"


def g(v):
    return repr(round(float(v), 4))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--n", type=int, required=True)
    ap.add_argument("--width", type=int, required=True)
    ap.add_argument("--length", type=int, required=True)
    ap.add_argument("--wall", type=float, default=4.0)
    ap.add_argument("--wall-material", default="stainless_steel")
    ap.add_argument("--liner-ptfe", type=float, default=0.0)
    ap.add_argument("--liner-back", type=float, default=4.75)
    args = ap.parse_args()
    n, w, length, t = args.n, args.width, args.length, args.wall
    w_env = n * w + (n - 1) * t
    if w_env != int(w_env):
        raise SystemExit(f"envelope width {w_env} is not an integer; adjust --wall")
    w_env = int(w_env)
    base = GEOM / f"init_box{w_env}{'' if length == 1000 else f'_L{length}'}.mac"
    if not base.exists():
        raise SystemExit(f"missing {base}; run make_macros.py --widths {w_env} --lengths {length} --fill full")

    tags = {"stainless_steel": "ss", "acrylic_RENE": "acr"}
    word = {"stainless_steel": "steel", "acrylic_RENE": "acrylic"}.get(args.wall_material)
    if args.wall_material not in tags:
        raise SystemExit(f"unknown wall material {args.wall_material}; add a stem tag for it")
    stem = f"array{n}x{n}_{w}_L{length}"
    if (args.wall_material, t) != ("stainless_steel", 4.0):
        stem += f"_{tags[args.wall_material]}{t:g}"
    tp, tb = args.liner_ptfe, args.liner_back
    if tp > 0:
        stem += f"_ptfe{tp:g}" + ("" if tb == 4.75 else f"_b{tb:g}")
    OUT.mkdir(exist_ok=True)
    tables = []
    for i in range(n):
        for j in range(n):
            y = -w_env / 2 + w / 2 + i * (w + t)
            z = -w_env / 2 + w / 2 + j * (w + t)
            if tp <= 0:
                tables.append(f"""{{
  name: "GEO",
  index: "cell_{i}_{j}",
  valid_begin: [0, 0],
  valid_end: [0, 0],
  mother: "target_GdLS",
  type: "box",
  size: [{g(length / 2)}, {g(w / 2)}, {g(w / 2)}],
  position: [0.0, {g(y)}, {g(z)}],
  material: "GdLS_RENE",
}}
""")
                continue
            wl, wa, la = w - 2 * tb, w - 2 * (tb + tp), length - 2 * tp
            vols = [(f"backls_{i}_{j}", "target_GdLS", (length, w), (y, z), "GdLS_dead"),
                    (f"liner_{i}_{j}", f"backls_{i}_{j}", (length, wl), (0, 0), "ptfe"),
                    (f"cell_{i}_{j}", f"liner_{i}_{j}", (la, wa), (0, 0), "GdLS_RENE")]
            if tb <= 0:  # plates directly on the steel: no dead layer
                vols = [(vols[1][0], "target_GdLS", vols[1][2], (y, z), "ptfe"), vols[2]]
            for name, mother, (sx, sw), pos, mat in vols:
                tables.append(f"""{{
  name: "GEO",
  index: "{name}",
  valid_begin: [0, 0],
  valid_end: [0, 0],
  mother: "{mother}",
  type: "box",
  size: [{g(sx / 2)}, {g(sw / 2)}, {g(sw / 2)}],
  position: [0.0, {g(pos[0])}, {g(pos[1])}],
  material: "{mat}",
}}
""")
    ratdb = OUT / f"{stem}.ratdb"
    if tp > 0:
        # Gd-LS composition without OPTICS entry: no GLG4Scint table, so no scintEdep.
        tables.insert(0, """{
  name: "MATERIAL",
  index: "GdLS_dead",
  valid_begin: [0, 0],
  valid_end: [0, 0],
  density: 0.860,
  nelements: 0,
  nmaterials: 4,
  materials: ["G4_Gd", "0_ppo", "0_bisMSB", "1_LAB",],
  matprop: [0.00499250, 0.00149775, 2.99550e-7, 0.99360925],
}
""")
        head = (f"// {n} x {n} steel modules of {w} x {w} x {length} mm inner, {t} mm {word} between; "
                f"PTFE liner {tp:g} mm behind {tb:g} mm dead Gd-LS, active Gd-LS "
                f"{w - 2 * (tb + tp):g} x {w - 2 * (tb + tp):g} x {length - 2 * tp:g} mm (generated by make_array.py).\n\n")
    else:
        head = (f"// {n} x {n} cells of {w} x {w} x {length} mm Gd-LS, {t} mm {word} between "
                f"(generated by make_array.py).\n\n")
    ratdb.write_text(head + "\n".join(tables))

    text = base.read_text()
    extra = "\n".join([
        f"# {n} x {n} array of {w} x {w} x {length} mm cells, {t} mm {word} walls (make_array.py).",
        f"/rat/db/load {{MD_RATPAC_PROJECT_ROOT}}/simulation/studies/ibd_module_size/array_macros/{stem}.ratdb",
        f'/rat/db/set GEO[target_GdLS] material "{args.wall_material}"',
        '/rat/db/set GEO[target_GdLS_port_plus] material "stainless_steel"',
        '/rat/db/set GEO[target_GdLS_port_minus] material "stainless_steel"',
        "/run/initialize",
    ])
    text, k = re.subn(r"^/run/initialize$", lambda _: extra, text, flags=re.M)
    if k != 1:
        raise SystemExit(f"expected one /run/initialize in {base}")
    (OUT / f"init_{stem}.mac").write_text(text)
    wa, la = w - 2 * (tb + tp), length - 2 * tp
    if tp <= 0:
        wa, la = w, length
    print(stem, f"envelope {w_env} mm, cells {n * n}, active Gd-LS {n * n * wa * wa * la * 1e-6:.1f} L")


if __name__ == "__main__":
    main()
