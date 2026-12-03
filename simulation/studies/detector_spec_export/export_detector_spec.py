#!/usr/bin/env python3
"""Export the MD 170 mm box detector body (no shielding) as a portable spec.

Reads the live RATDB inputs (MD.geo, MATERIALS, OPTICS, PMT, PMTINFO and the
locked RAT-PAC base MATERIALS) and writes, into the output directory:

  MD_box170_detector_body.json   geometry + materials + optics summary
  MD_box170_optics_tables.json   full optical tables of the body materials
  MD_box170_detector_body.txt    human-readable spec (Korean)

All coordinates are in the detector frame: origin at the Gd-LS centre,
x = long axis (PMT CH0 at +x), z = physical vertical, y completes the frame.
"""

import argparse
import datetime
import hashlib
import json
import math
import re
from pathlib import Path

SIM_DIR = Path(__file__).resolve().parents[2]
MD_DB = SIM_DIR / "ratdb" / "MD"
BASE_DB = SIM_DIR.parent / ".deps" / "ratpac" / "install" / "share" / "RAT" / "ratdb"

SYMBOL = {
    "Hydrogen": "H", "Carbon": "C", "Nitrogen": "N", "Oxygen": "O",
    "Fluorine": "F", "Silicon": "Si", "Chromium": "Cr", "Iron": "Fe",
    "Potassium": "K", "Lead": "Pb", "Gadolinium": "Gd",
}
NIST = {"G4_Gd": {"density": 7.9004, "elements": {"Gd": 1.0}}}

UNDERFILL_HEADSPACE_MM = 2.0e6 / (1000.0 * 170.0)  # 2 L over the inner floor


# --------------------------------------------------------------------------
# RATDB reader (JS-like object list -> Python dicts)

_TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|//[^\n]*|/\*.*?\*/|[^"/]+|/', re.S)


def _to_json(text):
    out = []
    for tok in _TOKEN.findall(text):
        if tok.startswith('"'):
            out.append(tok)
        elif tok.startswith("//") or tok.startswith("/*"):
            continue
        else:
            tok = re.sub(r"([A-Za-z_][A-Za-z0-9_]*)\s*:", r'"\1":', tok)
            tok = re.sub(r"(\d)d\b", r"\1", tok)  # 0.929d -> 0.929
            tok = re.sub(r"(?<![\w.])\.(\d)", r"0.\1", tok)  # .929 -> 0.929
            tok = re.sub(r"(?<=[\d.])\.(?=[\s,\]])", "", tok)  # 1. -> 1
            out.append(tok)
    s = "".join(out)
    s = re.sub(r",\s*([\]}])", r"\1", s)
    # RAT tolerates a missing comma before the next key (OPTICS photocathode_h6527)
    s = re.sub(r'([\]\d"])(\s*\n\s*)(?="[A-Za-z_]\w*":)', r"\1,\2", s)
    s = re.sub(r"}\s*{", "},{", s.strip())
    return "[" + s + "]"


def read_ratdb(path):
    return json.loads(_to_json(Path(path).read_text()))


def index(records, name):
    return {r.get("index", ""): r for r in records if r.get("name") == name}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# --------------------------------------------------------------------------
# Materials

def flatten(name, mats, depth=0):
    """Return {symbol: mass fraction} for a (possibly nested) RAT material."""
    if name in NIST:
        return dict(NIST[name]["elements"])
    rec = mats[name]
    comp = {}
    for el, w in zip(rec.get("elements", []), rec.get("elemprop", [])):
        sym = SYMBOL[el]
        comp[sym] = comp.get(sym, 0.0) + w
    for sub, w in zip(rec.get("materials", []), rec.get("matprop", [])):
        for sym, f in flatten(sub, mats, depth + 1).items():
            comp[sym] = comp.get(sym, 0.0) + w * f
    total = sum(comp.values())
    return {k: v / total for k, v in sorted(comp.items(), key=lambda kv: -kv[1])}


def material_entry(name, mats, source, note):
    rec = mats[name]
    entry = {
        "density_g_cm3": rec["density"],
        "state": rec.get("state", "gas" if rec["density"] < 0.01 else "solid"),
        "elemental_mass_fractions": {k: round(v, 7) for k, v in flatten(name, mats).items()},
        "ratdb_source": source,
        "note": note,
    }
    if rec.get("materials"):
        entry["components_mass_fraction"] = dict(zip(rec["materials"], rec["matprop"]))
    return entry


# --------------------------------------------------------------------------
# Geometry

def build(out_dir):
    geo = index(read_ratdb(MD_DB / "MD.geo"), "GEO")
    md_mats = read_ratdb(MD_DB / "MATERIALS.ratdb")
    base_mats = read_ratdb(BASE_DB / "MATERIALS.ratdb")
    mats = {**index(base_mats, "MATERIAL"), **index(md_mats, "MATERIAL")}
    md_names = set(index(md_mats, "MATERIAL"))
    optics = {**index(read_ratdb(BASE_DB / "OPTICS.ratdb"), "OPTICS"),
              **index(read_ratdb(MD_DB / "OPTICS.ratdb"), "OPTICS")}
    pmt = index(read_ratdb(MD_DB / "PMT.ratdb"), "PMT")["h6527"]
    pmtinfo = {r["name"]: r for r in read_ratdb(MD_DB / "PMTINFO.ratdb")}

    # shield_cavity frame -> detector frame (detector centre at global origin)
    off = [a + b + c for a, b, c in zip(geo["lead_shield"]["position"],
                                         geo["hdpe_shield"]["position"],
                                         geo["shield_cavity"]["position"])]

    def gpos(key):
        return [round(p + o, 6) for p, o in zip(geo[key]["position"], off)]

    tgt, ves, win = geo["target_GdLS"], geo["stainless_vessel"], geo["acrylic_window_plus"]
    port, gel = geo["target_GdLS_port_plus"], geo["optical_coupling"]
    case, hous = geo["h6527_magnetic_shield_case"], geo["h6527_socket_housing"]
    assert gpos("target_GdLS") == [0.0, 0.0, 0.0], gpos("target_GdLS")

    L, W, H = (2 * s for s in tgt["size"])
    # perfbox: size = outer half-lengths in its local frame, local z -> global x
    vy, vz, vx = (2 * s for s in ves["size"])
    t = ves["thickness"]
    wy, wz, wt = (2 * s for s in win["size"])
    r_ap = ves["r_hole"][0]
    port_len = 2 * port["size_z"]
    gel_t = 2 * gel["size_z"]
    gel_x = pmtinfo["COUPLINGINFO_MD_5inch"]["x"]
    pmt_x = pmtinfo["PMTINFO_MD_5inch"]["x"]
    case_x = pmtinfo["H6527CASEINFO_MD_5inch"]["x"]
    hous_x = pmtinfo["H6527HOUSINGINFO_MD_5inch"]["x"]
    eff = pmtinfo["PMTINFO_MD_5inch"]["efficiency_corr"]
    win_x = gpos("acrylic_window_plus")[0]

    vol_target = L * W * H
    vol_port = math.pi * r_ap ** 2 * port_len
    vol_vessel = vx * vy * vz - (vx - 2 * t) * (vy - 2 * t) * (vz - 2 * t) - 2 * math.pi * r_ap ** 2 * t
    vol_window = wy * wz * wt
    vol_gel = math.pi * gel["r_max"] ** 2 * gel_t
    vol_case = math.pi * (case["r_max"] ** 2 - case["r_min"] ** 2) * 2 * case["size_z"]
    vol_hous = math.pi * (hous["r_max"] ** 2 - hous["r_min"] ** 2) * 2 * hous["size_z"]

    def mass_kg(vol_mm3, mat):
        return round(vol_mm3 * 1e-3 * mats[mat]["density"] * 1e-3, 4)

    pmt_front = pmt["z_edge"][0]
    pmt_back = pmt["z_edge"][-1]
    ptfe_surface = geo["ptfe_target_to_vessel"]["surface"]
    ptfe = optics[ptfe_surface]
    hz_full = H / 2
    hs = UNDERFILL_HEADSPACE_MM
    liquid_top = hz_full - hs

    components = [
        {
            "id": "gdls_target",
            "ratdb_volume": "target_GdLS",
            "role": "active scintillator (Gd-LS)",
            "shape": "box",
            "full_size_mm": {"x": L, "y": W, "z": H},
            "center_mm": [0.0, 0.0, 0.0],
            "material": tgt["material"],
            "volume_L": round(vol_target * 1e-6, 4),
            "mass_kg": mass_kg(vol_target, tgt["material"]),
        },
        {
            "id": "gdls_port_plus / gdls_port_minus",
            "ratdb_volume": "target_GdLS_port_plus / target_GdLS_port_minus",
            "role": "Gd-LS filling the end-cap apertures (liquid touches the acrylic window)",
            "shape": "cylinder, axis along x",
            "radius_mm": r_ap,
            "length_mm": port_len,
            "center_mm": [[gpos("target_GdLS_port_plus")[0], 0.0, 0.0],
                          [gpos("target_GdLS_port_minus")[0], 0.0, 0.0]],
            "material": port["material"],
            "volume_L_each": round(vol_port * 1e-6, 5),
        },
        {
            "id": "stainless_vessel",
            "ratdb_volume": "stainless_vessel",
            "role": "liquid container (rectangular shell with end-cap apertures)",
            "shape": "hollow box, uniform wall; one circular hole in each x end cap",
            "outer_full_size_mm": {"x": vx, "y": vy, "z": vz},
            "inner_full_size_mm": {"x": vx - 2 * t, "y": vy - 2 * t, "z": vz - 2 * t},
            "wall_thickness_mm": t,
            "end_cap_hole": {"radius_mm": r_ap, "center_yz_mm": [0.0, 0.0]},
            "center_mm": [0.0, 0.0, 0.0],
            "material": ves["material"],
            "volume_L": round(vol_vessel * 1e-6, 4),
            "mass_kg": mass_kg(vol_vessel, ves["material"]),
        },
        {
            "id": "ptfe_inner_reflector",
            "ratdb_volume": "ptfe_target_to_vessel, ptfe_end_plus/minus_to_vessel, ptfe_headspace_to_vessel",
            "role": "inner PTFE coating, optical only",
            "shape": "zero-thickness Geant4 border surface on every inward-facing vessel wall "
                     "(liquid- and headspace-facing); no solid, no mass",
            "optical_surface": ptfe_surface,
            "effective_reflectivity": ptfe["REFLECTIVITY_value2"][0],
            "surface_model": f"{ptfe.get('model')} / {ptfe.get('finish')} / polish {ptfe.get('polish')}",
        },
        {
            "id": "acrylic_window_plus / acrylic_window_minus",
            "ratdb_volume": "acrylic_window_plus / acrylic_window_minus",
            "role": "square acrylic plate outside each end cap",
            "shape": "box",
            "full_size_mm": {"x": wt, "y": wy, "z": wz},
            "center_mm": [[win_x, 0.0, 0.0], [-win_x, 0.0, 0.0]],
            "x_span_mm": [win_x - wt / 2, win_x + wt / 2],
            "material": win["material"],
            "mass_kg_each": mass_kg(vol_window, win["material"]),
        },
        {
            "id": "optical_gel_plus / optical_gel_minus",
            "ratdb_volume": "optical_coupling",
            "role": "optical coupling between acrylic window and PMT glass",
            "shape": "disc, axis along x",
            "radius_mm": gel["r_max"],
            "thickness_mm": gel_t,
            "center_mm": [[gel_x[0], 0.0, 0.0], [gel_x[1], 0.0, 0.0]],
            "material": gel["material"],
        },
        {
            "id": "pmt_ch0 (+x) / pmt_ch1 (-x)",
            "ratdb_volume": "pmts (pmt_model h6527)",
            "role": "Hamamatsu H6527 (R1250, 5-inch) assembly, one per end, facing the target",
            "shape": "RAT 'revolution' PMT surrogate (outer glass + vacuum + photocathode + dynode)",
            "origin_mm": [[pmt_x[0], 0.0, 0.0], [pmt_x[1], 0.0, 0.0]],
            "facing": ["-x", "+x"],
            "glass_front_face_x_mm": [pmt_x[0] - pmt_front, pmt_x[1] + pmt_front],
            "rear_end_x_mm": [pmt_x[0] - pmt_back, pmt_x[1] + pmt_back],
            "outer_profile_local": {"z_mm": pmt["z_edge"], "rho_mm": pmt["rho_edge"],
                                    "note": "local +z points toward the target"},
            "inner_profile_local": {"z_mm": pmt["z_inner"], "rho_mm": pmt["rho_inner"]},
            "photocathode_radius_mm": pmt["rho_inner"][1],
            "materials": {"glass": pmt["glass_material"], "vacuum": pmt["pmt_vacuum_material"],
                          "dynode": pmt["dynode_material"]},
            "efficiency_corr_ch0_ch1": eff,
        },
        {
            "id": "h6527_magnetic_shield_case (x2)",
            "ratdb_volume": "h6527_magnetic_shield_case",
            "role": "PMT magnetic-shield case (passive)",
            "shape": "tube (annulus), axis along x",
            "r_inner_mm": case["r_min"], "r_outer_mm": case["r_max"],
            "length_mm": 2 * case["size_z"],
            "center_mm": [[case_x[0], 0.0, 0.0], [case_x[1], 0.0, 0.0]],
            "material": case["material"],
            "mass_kg_each": mass_kg(vol_case, case["material"]),
            "note": "case alloy unknown; pure-Fe proxy, optical skin R=0",
        },
        {
            "id": "h6527_socket_housing (x2)",
            "ratdb_volume": "h6527_socket_housing",
            "role": "PMT rear socket housing (passive)",
            "shape": "tube (annulus), axis along x",
            "r_inner_mm": hous["r_min"], "r_outer_mm": hous["r_max"],
            "length_mm": 2 * hous["size_z"],
            "center_mm": [[hous_x[0], 0.0, 0.0], [hous_x[1], 0.0, 0.0]],
            "material": hous["material"],
            "mass_kg_each": mass_kg(vol_hous, hous["material"]),
            "note": "housing formulation unpublished; black-acrylic proxy",
        },
    ]

    fill_states = {
        "full_fill (RATDB default)": {
            "gdls_z_span_mm": [-hz_full, hz_full],
            "gdls_volume_L": round((vol_target + 2 * vol_port) * 1e-6, 4),
            "gdls_mass_kg": mass_kg(vol_target + 2 * vol_port, tgt["material"]),
        },
        "underfill_2L (data-taking condition)": {
            "description": "2 L less Gd-LS; flat air headspace under the vessel roof",
            "gdls_box_full_size_mm": {"x": L, "y": W, "z": round(H - hs, 6)},
            "gdls_box_center_mm": [0.0, 0.0, round(-hs / 2, 6)],
            "gdls_z_span_mm": [-hz_full, round(liquid_top, 6)],
            "air_headspace": {"full_size_mm": {"x": L, "y": W, "z": round(hs, 6)},
                              "z_span_mm": [round(liquid_top, 6), hz_full],
                              "material": "air"},
            "ports_submerged_by_mm": round(liquid_top - r_ap, 4),
            "gdls_volume_L": round((vol_target - 2.0e6 + 2 * vol_port) * 1e-6, 4),
            "gdls_mass_kg": mass_kg(vol_target - 2.0e6 + 2 * vol_port, tgt["material"]),
            "ratdb_overrides": "studies/ibd_fill_comparison/initialize_underfill_2L.mac",
        },
    }

    body_mats = {}
    for m, note in [
        (tgt["material"], "Gd-loaded LAB scintillator: Gd 0.50 wt%, PPO 0.15 wt%, bis-MSB 0.3 wt-ppm"),
        (ves["material"], "vessel wall; RAT-PAC base stainless steel (simplified Fe/Cr/N, not SUS304)"),
        (win["material"], "acrylic windows (PMMA)"),
        (gel["material"], "optical gel; TECHSiL RTV27905, PDMS C2H6OSi proxy"),
        ("air", "headspace in the 2 L underfill state"),
        (case["material"], "H6527 magnetic-shield case proxy"),
        (hous["material"], "H6527 socket-housing proxy"),
        (pmt["glass_material"], "PMT envelope"),
        (pmt["pmt_vacuum_material"], "PMT interior"),
        (pmt["dynode_material"], "PMT dynode surrogate"),
    ]:
        body_mats[m] = f"{body_mats[m]}; {note}" if m in body_mats else note
    materials = {m: material_entry(m, mats, "simulation/ratdb/MD/MATERIALS.ratdb" if m in md_names
                                   else "RAT-PAC 2.1.3 base ratdb/MATERIALS.ratdb", note)
                 for m, note in body_mats.items()}
    materials[tgt["material"]]["state"] = "liquid"

    ls = optics["GdLS_RENE"]
    smod = dict(zip(ls["SCINTMOD_value1"], ls["SCINTMOD_value2"]))

    def at(rec, prop, wl):
        xs, ys = rec[prop + "_value1"], rec[prop + "_value2"]
        for i in range(len(xs) - 1):
            if xs[i] <= wl <= xs[i + 1]:
                f = (wl - xs[i]) / (xs[i + 1] - xs[i])
                return ys[i] + f * (ys[i + 1] - ys[i])
        return None

    optics_summary = {
        "gdls_scintillation": {
            "light_yield_photons_per_MeV": ls["LIGHT_YIELD"],
            "birks_kB_mm_per_MeV": smod.get(1.0),
            "time_constants_ns_and_weights_e_gamma": dict(
                zip([-v for v in ls["SCINTWAVEFORM_value1"]], ls["SCINTWAVEFORM_value2"])),
            "rindex_at_420nm": round(at(ls, "RINDEX", 420.0), 5),
            "absorption_length_at_430nm_mm": round(at(ls, "ABSLENGTH", 430.0), 1),
            "full_tables": "MD_box170_optics_tables.json",
        },
        "ptfe_inner_reflector_R": ptfe["REFLECTIVITY_value2"][0],
        "pmt_efficiency_corr_ch0_ch1": eff,
        "tuning_reference": "MD-single-module paper tuned MC model wet050light125 "
                            "(R=0.50, 10000 ph/MeV, PMT corr); defaults since 2026-11-09",
    }

    sources = {p: sha256(MD_DB / p) for p in
               ("MD.geo", "MATERIALS.ratdb", "OPTICS.ratdb", "PMT.ratdb", "PMTINFO.ratdb")}
    sources["base MATERIALS.ratdb"] = sha256(BASE_DB / "MATERIALS.ratdb")

    spec = {
        "title": "MD detector body, 170 x 170 x 1000 mm Gd-LS box (no shielding)",
        "generated": datetime.date.today().isoformat(),
        "units": {"length": "mm", "density": "g/cm3", "mass": "kg", "volume": "L"},
        "frame": "origin = Gd-LS centre; x = long axis (CH0 PMT at +x); z = vertical (up); "
                 "y = horizontal transverse",
        "excluded": "HDPE (100 mm) and Pb (50 mm) passive shielding, air cavity, cables, "
                    "supports, feedthroughs, sources",
        "overall_envelope_mm": {"x": [pmt_x[1] + pmt_back, pmt_x[0] - pmt_back],
                                "y": [-vy / 2, vy / 2], "z": [-vz / 2, vz / 2]},
        "components": components,
        "fill_states": fill_states,
        "materials": materials,
        "optics_summary": optics_summary,
        "modelling_notes": [
            "PTFE is an effective optical boundary (R=0.50 tuned parameter), not a measured coating "
            "reflectance and not a physical layer.",
            "PMT internal structure is RAT's fast-optics surrogate; only the outer glass envelope, "
            "photocathode radius, case and housing follow the H6527 outline.",
            "Real gel gasket/meniscus, welds, flanges, fill ports, bolts and cabling are not modelled.",
            "stainless_steel uses the RAT-PAC base composition (Fe 0.71 / Cr 0.19 / N 0.10); replace "
            "with the actual alloy for neutron-transport or activation studies.",
        ],
        "source_files_sha256": sources,
    }

    tables = {m: optics[m] for m in (tgt["material"], win["material"], gel["material"], ptfe_surface)
              if m in optics}

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "MD_box170_detector_body.json").write_text(
        json.dumps(spec, indent=2, ensure_ascii=False) + "\n")
    (out_dir / "MD_box170_optics_tables.json").write_text(
        json.dumps(tables, indent=1, ensure_ascii=False) + "\n")
    return spec


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out_dir", type=Path)
    args = ap.parse_args()
    spec = build(args.out_dir)
    for c in spec["components"]:
        print(f"{c['id']:45s} {c.get('material', c.get('optical_surface', ''))}")
    print("written:", args.out_dir)


if __name__ == "__main__":
    main()
