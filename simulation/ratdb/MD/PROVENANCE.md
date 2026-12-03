# MD RATDB provenance

The optical, material, elemental, shape, and PMT response inputs originated
from the working local MD configuration under
`/home/sgwon/renesim/ratdb/RENE`, captured on 2026-07-16. Its parent
`cpnr/renesim` checkout was at commit
`0e2c20173c87c9802946c02500b12a6864552021` with local detector-development
changes, so these experiment inputs are tracked here instead of being fetched
from that Git commit.

`MD.geo` is no longer the imported legacy geometry. It was rewritten in this
project from the detector dimensions supplied on 2026-07-16 and extended with
the passive shielding dimensions supplied on 2026-07-20 and 2026-07-28. On
2026-08-14, directional optical border surfaces were added to represent PTFE
on only the liquid- and headspace-facing stainless interior. The disabled
study headspace was recalculated on 2026-08-19 from an exact 2 L underfill
rather than an assumed 10 mm height. The
`PMTINFO_MD_5inch` record was likewise updated locally to place the two H6527
PMTs behind explicit coupling layers. On 2026-08-19, the H6527 model was
corrected against the official assembly outline: the optical surrogate radii
were updated and separate magnetic-case and rear-housing geometry was added.
This means `PMT.ratdb` is no longer an unchanged imported record. On the same
date, the coupling material was
changed from the earlier EJ-500 study assumption to the user-identified
TECHSiL RTV27905 silicone gel. `MATERIALS.ratdb` retains its captured records
and adds the project-authored generic `hdpe`, effective EJ-500, and effective
RTV27905 materials described below. `OPTICS.ratdb` adds their matching
refractive-index records and the provisional `R=0` H6527 case/housing skin.
Other response tables retain their captured contents.

On 2026-11-09 the data-tuned optical parameters of the MD-single-module paper
(tuned model `wet050light125`, `main.tex` Table `tab:tuned_parameters`) became
the MD defaults: `OPTICS[GdLS_RENE].LIGHT_YIELD` 8000 → 10000 photons/MeV; a
new flat-R=0.50 ground-GLISUR surface `ptfe_md_tuned_r050` (with its companion
`MATERIAL` record) replaces `ptfe_500um` on all four inner `MD.geo` borders;
and `PMTINFO_MD_5inch.efficiency_corr` = [1.15454795159, 0.866139859003].
The `ptfe_500um` record itself is unchanged. See the simulation README section
"MC tuning defaults" for scope and the settings deliberately not carried over.

| File | Origin / role | SHA-256 |
|---|---|---|
| `ELEMENTS.ratdb` | imported, unchanged | `dfb7b57e08f1de75ae5b81e9c87b3ed2329a8bb2f071818035e3e0e41cbd6244` |
| `MATERIALS.ratdb` | imported basis plus project-authored `hdpe`, EJ-500, RTV27905, and H6527 surface-carrier models | `db77092413d09db9eb1d1b5932e023927eff223cba327e318e16957a4b014bdd` |
| `MD.geo` | project-authored geometry, shielding, inner PTFE borders, exact 2 L study headspace, RTV27905 coupling, and H6527 sibling case/housing | `2565c1a9c3421615ef6917198e09be1f9b7c8075891026b4a55c26d1e55ff388` |
| `OPTICS.ratdb` | imported basis plus effective EJ-500/RTV27905 coupling optics, provisional `R=0` H6527 case/housing skin, paper-tuned `ptfe_md_tuned_r050` surface and GdLS light yield 10000 | `fd7443d0de68cd1dc96242d474749a7309d9120b616da40d230d8617d5c5b099` |
| `PMT.ratdb` | imported response basis; H6527 glass-face and photocathode radii corrected locally while retaining the legacy long-body internal surrogate | `799953b39d65c37eb15e173fb10a9710bb32454861a94f352255b1d4e38f5984` |
| `PMTINFO.ratdb` | source-derived; MD PMT, coupling, case, and rear-housing placements updated locally; paper PMT efficiency factors | `a7d3c24ae4ca279c0191bbdab36dc3d2f4f8e85a1ff46012ab68a373d78ce730` |
| `SHAPES.ratdb` | imported legacy shapes; not referenced by new `MD.geo` | `d0e20832869b6368667dda9905573a0378cb0657b74b3ea40ab04ad76141ea63` |

The simplified detector is a 170 × 170 × 1000 mm Gd-loaded
liquid-scintillator target inside a 2 mm stainless shell. Both end caps have a
diameter-143 mm aperture, a 174 × 174 × 5 mm acrylic window, and one centered
H6527 5-inch assembly: an R1250 optical surrogate with separate case and rear
housing. Aperture bores are filled with Gd-LS. A diameter-143 mm,
2 mm-thick optical-coupling volume covers each complete window aperture between
the acrylic plate and PMT glass face; its baseline material is
`optical_gel_rtv27905` and can be changed through the single
`GEO[optical_coupling].material` field.
The detector stays centered at global z=0 while the concentric shielding stack
is centered at global z=+13 mm. Its 174 mm-tall vessel and acrylic plates
therefore rest on the HDPE inner floor at z=-87 mm, leaving 26 mm of air above.
The gel's central diameter-133 mm region contacts the modeled PMT glass face.
Its radius-66.5...71.5 mm outer annulus instead faces a 1 mm air recess before
the mechanical case because a retaining gasket and meniscus are not modeled.
After that setback, the 0.8 mm shell occupies radius 70.2...71.0 mm; the gel's
outermost 0.5 mm radius and the remaining clearances open into cavity air.
The 2000 × 200 × 200 mm air cavity is surrounded first by 100 mm of HDPE and
then by 50 mm of lead. Their respective outside dimensions are
2200 × 400 × 400 mm and 2300 × 500 × 500 mm. The cavity leaves 135 mm between
each modeled H6527 rear end and its end wall; cables and feedthroughs are not
explicitly modeled, although the case and rear housing are. The generic HDPE
model is project-authored with density 0.95 g/cm³ and C/H mass fractions
0.8563/0.1437, representing a C₂H₄ repeat unit; its density should be updated
when the manufactured grade is known. The `lead` material is taken unchanged
from the locked RAT-PAC base database at 11.35 g/cm³. In this homogeneous
nested-box model, the HDPE occupies 0.272 m³ and has mass 258.40 kg; the lead
occupies 0.223 m³ and has mass 2531.05 kg. The combined modeled shield mass is
2789.45 kg before subtracting any brick joints, penetrations, or supports.
The global x axis follows the 1000 mm detector length, global z is physical
vertical, and global y completes the right-handed horizontal frame.
RAT's PMTINFO inputs are global, but its run-level DS PMT metadata stores the
positions transformed into the shifted cavity's local frame (z=-13 mm). The
physical PMTs remain at global z=0; position-based reconstruction must account
for that upstream RAT-PAC implementation behavior.

The H6527 mechanical envelope is grounded in Hamamatsu's official
[product record](https://www.hamamatsu.com/jp/en/product/optical-sensors/pmt/pmt-assembly/head-on-type/H6527.html)
and [photomultiplier-tube assemblies catalog](https://www.hamamatsu.com/content/dam/hamamatsu-photonics/sites/documents/99_SALES_LIBRARY/etd/PMT_TPMZ1036E.pdf).
The published assembly combines an R1250 with a diameter-133 mm glass face and
diameter-120 mm photocathode, a diameter-142 mm magnetic-shield case with
nominal 0.8 mm wall, a diameter-74 mm rear socket housing, and a 356 mm overall
envelope. The RAT revolution solid remains a fast optical surrogate: its face
and photocathode radii now follow the drawing, but its legacy long-body
internal profile is intentionally retained rather than presented as an exact
R1250 vacuum/dynode model. Sibling solids provide a 140 mm-long case and 56
mm-long rear housing, with the case front set back 1 mm from the glass. Those
axial subdivisions are conservative drawing-derived mappings, not separately
specified manufacturer dimensions. The case uses steel and the housing black
acrylic as transport proxies because the exact installed alloy, housing
polymer, tape, and surface finish are unknown. Both have an explicit
provisional `R=0` skin so they act as opaque black mechanical parts
instead of inheriting an undocumented optical response. No magnetic field or
magnetic-shielding calculation is performed.
The generic `stainless_steel` material and optical surface come from the locked
RAT-PAC base database rather than this captured directory. That bare-stainless
surface was already reflective (about 0.56 at 420 nm); it was not a black or
unmodeled boundary. It remains as a skin-surface fallback on the vessel, while
directional `G4LogicalBorderSurface` records take precedence at the inward
target boundaries. The full-fill configuration constructs three such borders:
the rectangular target and the two liquid aperture plugs to the stainless
vessel. The exact 2 L-underfill configuration shortens the rectangular liquid
volume by `2,000,000 mm³ / (1000 × 170 mm²) = 11.764705882 mm`, putting its
surface at global z=73.235294118 mm. It additionally enables an explicit air
box at global z=73.235294118...85 mm and a fourth air-to-vessel border. The
143 mm aperture plugs remain completely liquid-filled, with their crowns
1.735294 mm below the ideal planar surface. This assumes a level detector;
tilt and meniscus shape are not modeled. The exterior, acrylic contacts, and
other stainless faces retain the base stainless model.

Those four borders use the captured `ptfe_500um` optics record: a ground,
GLISUR, dielectric-metal surface with polish 0.01 and an imported reflectivity
curve of about 0.898 at 420 nm. The original source and immersion conditions of
that captured curve are not sufficiently documented in the legacy input, so it
must be treated as an experimental model assumption. The name is retained only
as a legacy table identifier and does not establish the unknown installed
product or coating thickness. The implementation is a zero-geometric-thickness
optical surface. It therefore does not displace
Gd-LS, add PTFE mass, or model mechanical seams. A future calibrated coating
can be tested by changing the four border `surface` fields without changing the
solids.

`optical_gel_rtv27905` is an effective model added on 2026-08-19 after the user
identified TECHSiL RTV27905 as the installed silicone optical gel. The
formulation is proprietary, so the material record uses 0.97 g/cm³ as a
product-data density proxy and a PDMS repeat-unit (`C2H6OSi`) elemental
surrogate. The optics record uses constant `n=1.405` over 200--800 nm, as
reported for RTV27905 in the BUTTON-30 optical-module characterization
(doi:10.1140/epjp/s13360-025-07266-0). It deliberately has no `ABSLENGTH`:
available public transmission information does not provide a gel-only numeric
spectrum with the path length needed to derive one without conflating bulk and
Fresnel losses. Consequently, the layer has Fresnel boundaries but no bulk
attenuation in the present simulation. This is an explicit absolute-NPE
systematic to replace when a cured-sample transmission measurement becomes
available.

`optical_cement_ej500` is the earlier effective Eljen EJ-500 alternative added
for the
2026-08-14 Gd-LS fill-level study. Eljen's data sheet specifies a cured specific
gravity of 1.17 and refractive index 1.57 for this acrylic-to-glass epoxy
cement. The material record uses the existing C21H24O4 epoxy elemental
surrogate. The optics record extends `n=1.57` as a constant over 60–800 nm and
does not specify bulk absorption because the manufacturer publishes only a
transmission plot for a 0.125 mm sample. Consequently, any run that explicitly
selects this record models the layer as perfectly transparent apart from
Fresnel boundaries. It is no longer the project or IBD-study default.

These optical, material, and PMT response inputs remain experimental model
assumptions and should be reviewed as calibration knowledge changes.

Total-NPE results generated before this H6527 window/case correction are
historical. The corrected optical contact and nearby opaque geometry change
photon transport, so a new simulation is required; older spectra must not be
silently relabeled, rescaled, or compared as though they used this model.
