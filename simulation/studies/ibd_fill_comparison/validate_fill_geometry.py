#!/usr/bin/env python3
"""Verify that the underfill configuration removes exactly 2 L of Gd-LS."""

from __future__ import annotations

import math
import re
import sys
from pathlib import Path


SCRIPT_DIR = Path(__file__).resolve().parent
SIMULATION_DIR = SCRIPT_DIR.parents[1]
sys.path.insert(0, str(SIMULATION_DIR))

from render_schematic import parse_ratdb  # noqa: E402


GEO_PATH = SIMULATION_DIR / "ratdb" / "MD" / "MD.geo"
PMTINFO_PATH = SIMULATION_DIR / "ratdb" / "MD" / "PMTINFO.ratdb"
PMT_PATH = SIMULATION_DIR / "ratdb" / "MD" / "PMT.ratdb"
MATERIALS_PATH = SIMULATION_DIR / "ratdb" / "MD" / "MATERIALS.ratdb"
OPTICS_PATH = SIMULATION_DIR / "ratdb" / "MD" / "OPTICS.ratdb"
FULL_MACRO_PATH = SCRIPT_DIR / "initialize_full.mac"
UNDERFILL_MACRO_PATH = SCRIPT_DIR / "initialize_underfill_2L.mac"
EXPECTED_REMOVED_MM3 = 2.0e6
TOLERANCE_MM = 1.0e-9
TOLERANCE_MM3 = 1.0e-4


def fail(message: str) -> None:
    raise SystemExit(f"fill-geometry validation: {message}")


def require(condition: bool, message: str) -> None:
    if not condition:
        fail(message)


def vector(value: object, label: str) -> tuple[float, float, float]:
    require(isinstance(value, list) and len(value) == 3, f"{label} is not a 3-vector")
    try:
        return tuple(float(item) for item in value)  # type: ignore[return-value]
    except (TypeError, ValueError) as error:
        fail(f"{label} contains a nonnumeric value: {error}")


def numeric_list(value: object, label: str) -> list[float]:
    require(isinstance(value, list), f"{label} is not an array")
    try:
        return [float(item) for item in value]
    except (TypeError, ValueError) as error:
        fail(f"{label} contains a nonnumeric value: {error}")


def macro_vector(text: str, index: str, field: str) -> tuple[float, float, float]:
    pattern = re.compile(
        rf"^/rat/db/set\s+GEO\[{re.escape(index)}\]\s+{re.escape(field)}\s+"
        r"\[([^\]]+)\]\s*$",
        re.MULTILINE,
    )
    match = pattern.search(text)
    require(match is not None, f"missing macro override GEO[{index}] {field}")
    fields = [part.strip() for part in match.group(1).split(",")]
    require(len(fields) == 3, f"macro override GEO[{index}] {field} is not a 3-vector")
    try:
        return tuple(float(item) for item in fields)  # type: ignore[return-value]
    except ValueError as error:
        fail(f"macro override GEO[{index}] {field} is nonnumeric: {error}")


def close(actual: float, expected: float, tolerance: float, label: str) -> None:
    require(
        math.isclose(actual, expected, rel_tol=0.0, abs_tol=tolerance),
        f"{label}: got {actual:.15g}, expected {expected:.15g}",
    )


def main() -> int:
    records = {
        str(record.get("index")): record
        for record in parse_ratdb(GEO_PATH)
        if record.get("name") == "GEO" and isinstance(record.get("index"), str)
    }
    required = {
        "lead_shield",
        "hdpe_shield",
        "shield_cavity",
        "target_GdLS",
        "target_GdLS_port_plus",
        "target_GdLS_port_minus",
        "air_headspace_underfill_2L",
        "acrylic_window_plus",
        "acrylic_window_minus",
        "optical_coupling",
        "h6527_magnetic_shield_case",
        "h6527_socket_housing",
        "ptfe_target_to_vessel",
        "ptfe_end_plus_to_vessel",
        "ptfe_end_minus_to_vessel",
        "ptfe_headspace_to_vessel",
    }
    require(required <= records.keys(), f"missing GEO records: {sorted(required - records.keys())}")

    placement_tables = {
        str(record.get("name")): record for record in parse_ratdb(PMTINFO_PATH)
    }
    require(
        {
            "COUPLINGINFO_MD_5inch",
            "PMTINFO_MD_5inch",
            "H6527CASEINFO_MD_5inch",
            "H6527HOUSINGINFO_MD_5inch",
        }
        <= placement_tables.keys(),
        "missing coupling, H6527 PMT, case, or housing placement table",
    )
    pmt_records = {
        str(record.get("index")): record
        for record in parse_ratdb(PMT_PATH)
        if record.get("name") == "PMT"
    }
    require("h6527" in pmt_records, "missing H6527 PMT optical-core record")
    materials = {
        str(record.get("index")): record
        for record in parse_ratdb(MATERIALS_PATH)
        if record.get("name") == "MATERIAL"
    }
    optics = {
        str(record.get("index")): record
        for record in parse_ratdb(OPTICS_PATH)
        if record.get("name") == "OPTICS"
    }
    require("optical_gel_rtv27905" in materials, "missing RTV27905 material")
    require("optical_gel_rtv27905" in optics, "missing RTV27905 optics")
    require(
        "h6527_case_absorber_provisional" in materials,
        "missing RAT carrier material for H6527 case surface",
    )
    require(
        "h6527_case_absorber_provisional" in optics,
        "missing H6527 provisional case surface",
    )
    rtv_material = materials["optical_gel_rtv27905"]
    rtv_optics = optics["optical_gel_rtv27905"]
    close(float(rtv_material.get("density", 0.0)), 0.97, TOLERANCE_MM,
          "RTV27905 density proxy")
    require(rtv_material.get("state") == "solid", "RTV27905 cured state is not solid")
    require(
        numeric_list(rtv_optics.get("RINDEX_value1"), "RTV27905 wavelengths")
        == [200.0, 800.0],
        "RTV27905 RINDEX wavelength domain changed",
    )
    require(
        numeric_list(rtv_optics.get("RINDEX_value2"), "RTV27905 refractive index")
        == [1.405, 1.405],
        "RTV27905 provisional refractive index changed",
    )
    require(
        rtv_optics.get("PROPERTY_LIST") == ["RINDEX"],
        "RTV27905 must remain an explicit RINDEX-only provisional model",
    )
    require("ABSLENGTH" not in rtv_optics, "RTV27905 has an undocumented ABSLENGTH")

    def global_z(index: str) -> float:
        total = 0.0
        seen: set[str] = set()
        while index:
            require(index not in seen, f"mother cycle at GEO[{index}]")
            seen.add(index)
            record = records[index]
            total += vector(record.get("position", [0.0, 0.0, 0.0]), f"GEO[{index}].position")[2]
            mother = record.get("mother", "")
            require(isinstance(mother, str), f"GEO[{index}].mother is not a string")
            if mother and mother not in records:
                fail(f"unknown mother GEO[{mother}] for GEO[{index}]")
            index = mother
        return total

    full_macro = FULL_MACRO_PATH.read_text(encoding="utf-8")
    macro = UNDERFILL_MACRO_PATH.read_text(encoding="utf-8")
    rtv_override = (
        '/rat/db/set GEO[optical_coupling] material "optical_gel_rtv27905"'
    )
    require(rtv_override in full_macro, "full-fill macro does not select RTV27905")
    require(rtv_override in macro, "underfill macro does not select RTV27905")
    target_full_size = vector(records["target_GdLS"].get("size"), "full target size")
    target_size = macro_vector(macro, "target_GdLS", "size")
    target_position = macro_vector(macro, "target_GdLS", "position")
    headspace = records["air_headspace_underfill_2L"]
    headspace_size = vector(headspace.get("size"), "headspace size")
    headspace_position = vector(headspace.get("position"), "headspace position")

    require(headspace.get("enable") == 0, "headspace must be disabled in full-fill MD.geo")
    require(
        "/rat/db/set GEO[air_headspace_underfill_2L] enable 1" in macro,
        "underfill macro does not enable the explicit headspace",
    )
    require(
        "/rat/db/set GEO[ptfe_headspace_to_vessel] enable 1" in macro,
        "underfill macro does not enable the dry-wall PTFE border",
    )
    ptfe_borders = {
        "ptfe_target_to_vessel": ("target_GdLS", 1),
        "ptfe_end_plus_to_vessel": ("target_GdLS_port_plus", 1),
        "ptfe_end_minus_to_vessel": ("target_GdLS_port_minus", 1),
        "ptfe_headspace_to_vessel": ("air_headspace_underfill_2L", 0),
    }
    for index, (volume1, default_enable) in ptfe_borders.items():
        record = records[index]
        require(record.get("type") == "border", f"GEO[{index}] is not a border")
        require(record.get("volume1") == volume1, f"GEO[{index}] has the wrong volume1")
        require(
            record.get("volume2") == "stainless_vessel",
            f"GEO[{index}] has the wrong volume2",
        )
        require(record.get("reverse") == 0, f"GEO[{index}] must be directional")
        require(record.get("surface") == "ptfe_500um", f"GEO[{index}] has the wrong surface")
        require(record.get("enable") == default_enable, f"GEO[{index}] has the wrong default enable")

    coupling = records["optical_coupling"]
    require(
        coupling.get("material") == "optical_gel_rtv27905",
        "baseline optical coupling is not RTV27905",
    )
    close(float(coupling.get("r_max", 0.0)), 71.5, TOLERANCE_MM, "gel radius")
    close(float(coupling.get("size_z", 0.0)), 1.0, TOLERANCE_MM, "gel half-thickness")
    require(
        coupling.get("pos_table") == "COUPLINGINFO_MD_5inch",
        "optical coupling uses the wrong placement table",
    )

    coupling_info = placement_tables["COUPLINGINFO_MD_5inch"]
    pmt_info = placement_tables["PMTINFO_MD_5inch"]
    require(
        numeric_list(coupling_info.get("x"), "coupling x") == [508.0, -508.0],
        "2 mm gel disks are not centered at x=+/-508 mm",
    )
    require(
        numeric_list(coupling_info.get("z"), "coupling z") == [-13.0, -13.0],
        "coupling disks are not centered at global z=0",
    )
    require(
        numeric_list(pmt_info.get("x"), "H6527 x") == [513.0, -513.0],
        "H6527 origins do not put the glass at the gel outer planes",
    )

    h6527 = pmt_records["h6527"]
    rho_edge = numeric_list(h6527.get("rho_edge"), "H6527 rho_edge")
    rho_inner = numeric_list(h6527.get("rho_inner"), "H6527 rho_inner")
    z_edge = numeric_list(h6527.get("z_edge"), "H6527 z_edge")
    close(max(rho_edge), 66.5, TOLERANCE_MM, "H6527 nominal glass radius")
    close(max(rho_inner), 60.0, TOLERANCE_MM, "H6527 active-face radius")
    close(max(z_edge) - min(z_edge), 356.0, TOLERANCE_MM,
          "H6527 assembly axial envelope")

    case = records["h6527_magnetic_shield_case"]
    require(case.get("type") == "tubearray", "H6527 case is not a tube array")
    require(case.get("material") == "steel", "H6527 case bulk proxy changed")
    require(
        case.get("surface") == "h6527_case_absorber_provisional",
        "H6527 case does not use the explicit provisional optical surface",
    )
    close(float(case.get("r_min", 0.0)), 70.2, TOLERANCE_MM,
          "H6527 case inner radius")
    close(float(case.get("r_max", 0.0)), 71.0, TOLERANCE_MM,
          "H6527 case outer radius")
    close(float(case.get("size_z", 0.0)), 70.0, TOLERANCE_MM,
          "H6527 case half-length")
    case_info = placement_tables["H6527CASEINFO_MD_5inch"]
    require(
        numeric_list(case_info.get("x"), "H6527 case x") == [580.0, -580.0],
        "H6527 case does not implement the 1 mm front-setback envelope",
    )
    require(numeric_list(case_info.get("y"), "H6527 case y") == [0.0, 0.0],
            "H6527 case is not centered transversely")
    require(numeric_list(case_info.get("z"), "H6527 case z") == [-13.0, -13.0],
            "H6527 case is not centered at global z=0")
    require(numeric_list(case_info.get("dir_x"), "H6527 case dir_x") == [-1.0, 1.0],
            "H6527 case axes do not point toward the target")
    require(numeric_list(case_info.get("dir_y"), "H6527 case dir_y") == [0.0, 0.0]
            and numeric_list(case_info.get("dir_z"), "H6527 case dir_z") == [0.0, 0.0],
            "H6527 case has an unintended off-axis direction")
    close(580.0 - 70.0, 510.0, TOLERANCE_MM, "positive case front plane")
    close(580.0 + 70.0, 650.0, TOLERANCE_MM, "positive case rear plane")

    housing = records["h6527_socket_housing"]
    require(housing.get("type") == "tubearray", "H6527 housing is not a tube array")
    require(
        housing.get("material") == "acrylic_black",
        "H6527 housing bulk proxy changed",
    )
    require(
        housing.get("surface") == "h6527_case_absorber_provisional",
        "H6527 housing does not use the explicit provisional optical surface",
    )
    close(float(housing.get("r_min", 0.0)), 29.6, TOLERANCE_MM,
          "H6527 housing clearance radius")
    close(float(housing.get("r_max", 0.0)), 37.0, TOLERANCE_MM,
          "H6527 housing outer radius")
    close(float(housing.get("size_z", 0.0)), 28.0, TOLERANCE_MM,
          "H6527 housing half-length")
    housing_info = placement_tables["H6527HOUSINGINFO_MD_5inch"]
    require(
        numeric_list(housing_info.get("x"), "H6527 housing x") == [837.0, -837.0],
        "H6527 housing is not rear-aligned to the 356 mm assembly envelope",
    )
    require(numeric_list(housing_info.get("y"), "H6527 housing y") == [0.0, 0.0],
            "H6527 housing is not centered transversely")
    require(numeric_list(housing_info.get("z"), "H6527 housing z") == [-13.0, -13.0],
            "H6527 housing is not centered at global z=0")
    require(numeric_list(housing_info.get("dir_x"), "H6527 housing dir_x") == [-1.0, 1.0],
            "H6527 housing axes do not point toward the target")
    require(numeric_list(housing_info.get("dir_y"), "H6527 housing dir_y") == [0.0, 0.0]
            and numeric_list(housing_info.get("dir_z"), "H6527 housing dir_z") == [0.0, 0.0],
            "H6527 housing has an unintended off-axis direction")
    close(837.0 - 28.0, 809.0, TOLERANCE_MM, "positive housing front plane")
    close(837.0 + 28.0, 865.0, TOLERANCE_MM, "positive housing rear plane")

    case_optics = optics.get("h6527_case_absorber_provisional")
    require(case_optics is not None, "missing H6527 provisional case optics")
    require(case_optics.get("surface") == 1, "H6527 case optics is not a surface")
    require(
        numeric_list(case_optics.get("REFLECTIVITY_value2"), "H6527 case reflectivity")
        == [0.0, 0.0],
        "H6527 provisional case surface is no longer the declared R=0 bound",
    )
    for index in ("acrylic_window_plus", "acrylic_window_minus"):
        window = records[index]
        require(window.get("material") == "acrylic_RENE", f"GEO[{index}] is not acrylic")
        close(vector(window.get("size"), f"GEO[{index}].size")[2], 2.5, TOLERANCE_MM,
              f"GEO[{index}] axial half-thickness")
    plus_window_position = vector(
        records["acrylic_window_plus"].get("position"), "positive acrylic position"
    )
    minus_window_position = vector(
        records["acrylic_window_minus"].get("position"), "negative acrylic position"
    )
    plus_window_half = vector(
        records["acrylic_window_plus"].get("size"), "positive acrylic size"
    )[2]
    minus_window_half = vector(
        records["acrylic_window_minus"].get("size"), "negative acrylic size"
    )[2]
    close(plus_window_position[0] + plus_window_half, 507.0, TOLERANCE_MM,
          "positive acrylic outer plane")
    close(minus_window_position[0] - minus_window_half, -507.0, TOLERANCE_MM,
          "negative acrylic outer plane")

    close(target_size[0], 500.0, TOLERANCE_MM, "target half-x")
    close(target_size[1], 85.0, TOLERANCE_MM, "target half-y")
    close(headspace_size[0], target_size[0], TOLERANCE_MM, "headspace half-x")
    close(headspace_size[1], target_size[1], TOLERANCE_MM, "headspace half-y")

    full_main_volume = 8.0 * math.prod(target_full_size)
    underfill_main_volume = 8.0 * math.prod(target_size)
    removed_volume = full_main_volume - underfill_main_volume
    headspace_volume = 8.0 * math.prod(headspace_size)
    close(removed_volume, EXPECTED_REMOVED_MM3, TOLERANCE_MM3, "removed liquid volume")
    close(headspace_volume, EXPECTED_REMOVED_MM3, TOLERANCE_MM3, "air volume")

    cavity_global_z = global_z("shield_cavity")
    liquid_bottom = cavity_global_z + target_position[2] - target_size[2]
    liquid_top = cavity_global_z + target_position[2] + target_size[2]
    air_bottom = cavity_global_z + headspace_position[2] - headspace_size[2]
    air_top = cavity_global_z + headspace_position[2] + headspace_size[2]
    close(liquid_bottom, -85.0, TOLERANCE_MM, "liquid bottom")
    close(liquid_top, air_bottom, TOLERANCE_MM, "liquid/air interface")
    close(air_top, 85.0, TOLERANCE_MM, "headspace roof")

    expected_height = EXPECTED_REMOVED_MM3 / (1000.0 * 170.0)
    close(air_top - air_bottom, expected_height, TOLERANCE_MM, "headspace height")
    ports = [records["target_GdLS_port_plus"], records["target_GdLS_port_minus"]]
    port_crowns = [
        global_z(str(port["index"])) + float(port["r_max"]) for port in ports
    ]
    for index, port_crown in zip(("plus", "minus"), port_crowns):
        require(
            liquid_top > port_crown,
            f"2 L liquid surface does not fully submerge the {index} end port",
        )
    close(port_crowns[0], port_crowns[1], TOLERANCE_MM, "end-port crown symmetry")
    port = ports[0]
    port_crown = port_crowns[0]

    port_length = 2.0 * float(port["size_z"])
    port_pair_volume = 2.0 * math.pi * float(port["r_max"]) ** 2 * port_length
    full_total_l = (full_main_volume + port_pair_volume) / 1.0e6
    underfill_total_l = (underfill_main_volume + port_pair_volume) / 1.0e6
    close(full_total_l - underfill_total_l, 2.0, 1.0e-10, "total Gd-LS difference")

    print("2 L-underfill geometry contract passed")
    print(f"  headspace height: {air_top - air_bottom:.12f} mm")
    print(f"  liquid surface:  global z={liquid_top:.12f} mm")
    print(f"  port margin:     {liquid_top - port_crown:.12f} mm")
    print(f"  Gd-LS volume:    {full_total_l:.12f} -> {underfill_total_l:.12f} L")
    print(f"  volume ratio:    {underfill_total_l / full_total_l:.12f}")
    gel_pair_volume_cm3 = 2.0 * math.pi * 71.5**2 * 2.0 / 1000.0
    print("  RTV27905 layers: diameter 143.000 mm x 2.000 mm, x=+/-508.000 mm")
    print(f"  gel pair volume: {gel_pair_volume_cm3:.9f} cm3")
    print(f"  gel pair mass:   {gel_pair_volume_cm3 * 0.97:.9f} g (0.97 g/cm3 proxy)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
