// Simplified MD detector baseline.
// All dimensions are in mm; box "size" values are Geant4 half-lengths.
// Global coordinates: x = detector long axis, y = horizontal transverse,
// z = physical vertical.

{
  name: "GEO",
  index: "world",
  valid_begin: [0, 0],
  valid_end: [0, 0],
  mother: "",
  type: "box",
  size: [1350.0, 1200.0, 1200.0],
  material: "air",
  invisible: 1,
}

// Passive shielding around a 2000 (x) x 200 (y) x 200 (z) mm internal air
// volume. The shield stack is shifted +13 mm in global z while the detector
// remains centered at global z=0. This puts the 174 mm-tall vessel/window
// bottoms at z=-87 mm, exactly on the HDPE inner floor. Nested daughter boxes
// leave exactly 50 mm of lead outside 100 mm of HDPE on every face.
{
  name: "GEO",
  index: "lead_shield",
  valid_begin: [0, 0],
  valid_end: [0, 0],
  mother: "world",
  type: "box",
  size: [1150.0, 250.0, 250.0],
  position: [0.0, 0.0, 13.0],
  material: "lead",
  color: [0.35, 0.38, 0.45, 1.0],
  drawstyle: "wireframe",
}

{
  name: "GEO",
  index: "hdpe_shield",
  valid_begin: [0, 0],
  valid_end: [0, 0],
  mother: "lead_shield",
  type: "box",
  size: [1100.0, 200.0, 200.0],
  position: [0.0, 0.0, 0.0],
  material: "hdpe",
  color: [0.25, 0.85, 0.95, 1.0],
  drawstyle: "wireframe",
}

{
  name: "GEO",
  index: "shield_cavity",
  valid_begin: [0, 0],
  valid_end: [0, 0],
  mother: "hdpe_shield",
  type: "box",
  size: [1000.0, 100.0, 100.0],
  position: [0.0, 0.0, 0.0],
  material: "air",
  invisible: 1,
}

// Requested Gd-LS volume: 1000 (x) x 170 (y) x 170 (z) mm.
{
  name: "GEO",
  index: "target_GdLS",
  valid_begin: [0, 0],
  valid_end: [0, 0],
  mother: "shield_cavity",
  type: "box",
  size: [500.0, 85.0, 85.0],
  position: [0.0, 0.0, -13.0],
  material: "GdLS_RENE",
  color: [0.0, 0.2, 1.0, 0.35],
  drawstyle: "solid",
}

// Explicit headspace for the 2 L-underfill study.  Removing 2,000,000 mm3
// from the 1000 x 170 mm horizontal area gives 11.764705882353 mm of air.
// It is disabled for the baseline full-fill geometry and enabled by
// initialize_underfill_2L.mac after the target is shortened.  Its material is
// the same air as the mother volume, but making it a physical volume lets us
// attach PTFE only to the dry, inward-facing stainless boundary.
{
  name: "GEO",
  index: "air_headspace_underfill_2L",
  valid_begin: [0, 0],
  valid_end: [0, 0],
  enable: 0,
  mother: "shield_cavity",
  type: "box",
  size: [500.0, 85.0, 5.88235294117647],
  position: [0.0, 0.0, 66.1176470588235],
  material: "air",
  invisible: 1,
}

// The two 2 mm-long plugs fill the end-cap apertures so Gd-LS is in direct
// optical contact with each acrylic window. IBD comparison macros include
// these plugs in their volume-weighted uniform vertex generation.
{
  name: "GEO",
  index: "target_GdLS_port_plus",
  valid_begin: [0, 0],
  valid_end: [0, 0],
  mother: "shield_cavity",
  type: "tube",
  r_max: 71.5,
  size_z: 1.0,
  position: [501.0, 0.0, -13.0],
  rotation: [0.0, -90.0, 0.0],
  material: "GdLS_RENE",
  color: [0.0, 0.2, 1.0, 0.35],
  drawstyle: "solid",
}

{
  name: "GEO",
  index: "target_GdLS_port_minus",
  valid_begin: [0, 0],
  valid_end: [0, 0],
  mother: "shield_cavity",
  type: "tube",
  r_max: 71.5,
  size_z: 1.0,
  position: [-501.0, 0.0, -13.0],
  rotation: [0.0, -90.0, 0.0],
  material: "GdLS_RENE",
  color: [0.0, 0.2, 1.0, 0.35],
  drawstyle: "solid",
}

// 2 mm stainless shell. Outer dimensions are
// 1004 (x) x 174 (y) x 174 (z) mm;
// subtracting the 2 mm inner layer leaves the requested target cavity.
// One axial cutter makes a diameter-143 mm opening in both end caps.  The
// bare-stainless skin remains as the fallback for exterior/non-target faces;
// the directional PTFE border surfaces below take precedence only at the
// inward-facing target and headspace boundaries.
{
  name: "GEO",
  index: "stainless_vessel",
  valid_begin: [0, 0],
  valid_end: [0, 0],
  mother: "shield_cavity",
  type: "perfbox",
  size: [87.0, 87.0, 502.0],
  thickness: 2.0,
  r_hole: [71.5],
  x_hole: [0.0],
  y_hole: [0.0],
  position: [0.0, 0.0, -13.0],
  rotation: [0.0, -90.0, 0.0],
  material: "stainless_steel",
  surface: "stainless_steel",
  color: [0.45, 0.48, 0.52, 0.65],
  drawstyle: "solid",
}

// Effective inner-wall PTFE coating.  These are zero-thickness Geant4 optical
// border surfaces, not solid PTFE liners, so the active Gd-LS dimensions and
// mass are unchanged.  Since 2026-11-09 the default is ptfe_md_tuned_r050:
// common effective R=0.50 on liquid- and gas-contact walls from the
// MD-single-module paper tuned model wet050light125 (see OPTICS.ratdb and
// PROVENANCE.md).  The legacy ptfe_500um curve (~0.898 at 420 nm) remains in
// OPTICS.ratdb.  reverse=0 deliberately leaves the vessel exterior and acrylic
// contacts uncoated.
{
  name: "GEO",
  index: "ptfe_target_to_vessel",
  valid_begin: [0, 0],
  valid_end: [0, 0],
  enable: 1,
  mother: "shield_cavity",
  type: "border",
  volume1: "target_GdLS",
  volume2: "stainless_vessel",
  reverse: 0,
  surface: "ptfe_md_tuned_r050",
  invisible: 1,
}

{
  name: "GEO",
  index: "ptfe_end_plus_to_vessel",
  valid_begin: [0, 0],
  valid_end: [0, 0],
  enable: 1,
  mother: "shield_cavity",
  type: "border",
  volume1: "target_GdLS_port_plus",
  volume2: "stainless_vessel",
  reverse: 0,
  surface: "ptfe_md_tuned_r050",
  invisible: 1,
}

{
  name: "GEO",
  index: "ptfe_end_minus_to_vessel",
  valid_begin: [0, 0],
  valid_end: [0, 0],
  enable: 1,
  mother: "shield_cavity",
  type: "border",
  volume1: "target_GdLS_port_minus",
  volume2: "stainless_vessel",
  reverse: 0,
  surface: "ptfe_md_tuned_r050",
  invisible: 1,
}

{
  name: "GEO",
  index: "ptfe_headspace_to_vessel",
  valid_begin: [0, 0],
  valid_end: [0, 0],
  enable: 0,
  mother: "shield_cavity",
  type: "border",
  volume1: "air_headspace_underfill_2L",
  volume2: "stainless_vessel",
  reverse: 0,
  surface: "ptfe_md_tuned_r050",
  invisible: 1,
}

// Full 5 (x) x 174 (y) x 174 (z) mm acrylic plates immediately outside
// the end caps.
{
  name: "GEO",
  index: "acrylic_window_plus",
  valid_begin: [0, 0],
  valid_end: [0, 0],
  mother: "shield_cavity",
  type: "box",
  size: [87.0, 87.0, 2.5],
  position: [504.5, 0.0, -13.0],
  rotation: [0.0, -90.0, 0.0],
  material: "acrylic_RENE",
  color: [0.75, 0.9, 1.0, 0.35],
  drawstyle: "solid",
}

{
  name: "GEO",
  index: "acrylic_window_minus",
  valid_begin: [0, 0],
  valid_end: [0, 0],
  mother: "shield_cavity",
  type: "box",
  size: [87.0, 87.0, 2.5],
  position: [-504.5, 0.0, -13.0],
  rotation: [0.0, -90.0, 0.0],
  material: "acrylic_RENE",
  color: [0.75, 0.9, 1.0, 0.35],
  drawstyle: "solid",
}

// Explicit 2 mm RTV27905 optical-gel layers cover the full diameter-143 mm
// circular window apertures.  The central diameter-133 mm region meets the
// nominal R1250 glass face.  The outer 5 mm radial annulus terminates at the
// glass plane in the official <=1 mm front recess, ahead of the diameter-142
// magnetic-shield case; a retaining gasket and the real gel meniscus are not
// modeled.  Both layers share one logical volume so material scans only need
// to change the field below.
{
  name: "GEO",
  index: "optical_coupling",
  valid_begin: [0, 0],
  valid_end: [0, 0],
  mother: "shield_cavity",
  type: "tubearray",
  r_max: 71.5,
  size_z: 1.0,
  pos_table: "COUPLINGINFO_MD_5inch",
  orientation: "manual",
  material: "optical_gel_rtv27905", // Change only this field for a material scan.
  color: [1.0, 0.65, 0.1, 0.5],
  drawstyle: "solid",
}

// Hamamatsu H6527 is a complete PMT assembly, not a bare R1250 glass tube.
// This 0.8 mm annular shell adds the documented diameter-142 magnetic-shield
// case as an actual passive Geant4 solid.  The 140 mm axial mapping and 1 mm
// front setback are conservative readings of the dimensional outline; the
// exact installed case alloy and exterior reflectance are unavailable.  The
// steel bulk and R=0 skin below are therefore explicit transport/optical
// proxies.  Magnetic-field shielding itself is not simulated.
{
  name: "GEO",
  index: "h6527_magnetic_shield_case",
  valid_begin: [0, 0],
  valid_end: [0, 0],
  mother: "shield_cavity",
  type: "tubearray",
  r_min: 70.2,
  r_max: 71.0,
  size_z: 70.0,
  pos_table: "H6527CASEINFO_MD_5inch",
  orientation: "manual",
  material: "steel",
  surface: "h6527_case_absorber_provisional",
  color: [0.12, 0.14, 0.18, 0.9],
  drawstyle: "solid",
}

// Diameter-74 x 56 mm rear socket-housing envelope, rear-aligned to the
// official 356 mm assembly length.  It is an annulus around the retained
// legacy PMT optical-core surrogate, with a 0.1 mm navigation clearance.
// Generic black acrylic is a documented transport proxy because Hamamatsu
// does not publish the housing formulation in the dimensional outline.
{
  name: "GEO",
  index: "h6527_socket_housing",
  valid_begin: [0, 0],
  valid_end: [0, 0],
  mother: "shield_cavity",
  type: "tubearray",
  r_min: 29.6,
  r_max: 37.0,
  size_z: 28.0,
  pos_table: "H6527HOUSINGINFO_MD_5inch",
  orientation: "manual",
  material: "acrylic_black",
  surface: "h6527_case_absorber_provisional",
  color: [0.04, 0.04, 0.05, 0.95],
  drawstyle: "solid",
}

// The H6527 local front face is at +4 mm. Origins at x=+/-513 mm put the
// nominal diameter-133 glass against the outer coupling faces at x=+/-509 mm.
{
  name: "GEO",
  index: "pmts",
  valid_begin: [0, 0],
  valid_end: [0, 0],
  mother: "shield_cavity",
  type: "pmtarray",
  pmt_model: "h6527",
  pmt_detector_type: "idpmt",
  sensitive_detector: "/mydet/pmt/inner",
  pos_table: "PMTINFO_MD_5inch",
  orientation: "manual",
}
