# IBD Gd-LS fill-level comparison

This study compares the prompt total-photoelectron response of two MD detector
configurations:

1. full fill: the main `1000 × 170 × 170 mm` target is Gd-LS;
2. exact 2 L underfill: Gd-LS spans global
   `z=-85...+73.235294118 mm`, leaving `11.764705882 mm` of air below the
   vessel's inner roof at `z=+85 mm`.

The headspace is derived from the requested missing volume, not chosen as an
independent dimension: `2,000,000 mm³ / (1000 mm × 170 mm) =
11.764705882 mm`.

The second geometry is made with pre-initialization RATDB overrides rather than
a duplicate geometry file. The liquid stays on the detector floor. The two
diameter-143 mm end-port plugs remain liquid because their upper edge is only
`z=+71.5 mm`, below the `z=+73.235294118 mm` liquid surface. An explicit air
daughter occupies global `z=+73.235294118...+85 mm`; it has the same material
as its air mother but provides an addressable dry inner-wall boundary. The
remaining `1.735294 mm` submergence assumes a level detector and a horizontal,
planar free surface; long-axis tilt of about `0.20°` would begin to expose the
top of one end port and is not represented by this simplified geometry.

## Physics definition

`ibd_prompt.mac` uses RAT-PAC 2.1.3's `ibd` vertex generator with
`IBD[default]`. That legacy generic reactor-antineutrino table covers
`1.85–8.15 MeV`, is labeled in RATDB as originating from Vogel/Gratta RMP, and
is sampled together with RAT's first-order differential IBD cross section and
finite-nucleon-mass positron kinematics. It is not a site-specific reactor,
burnup, baseline, or oscillation prediction.

Only the positron primary is enabled. Its annihilation photons are transported,
so the prompt IBD response is retained; the neutron is disabled so delayed
capture light cannot enter total NPE. The incoming antineutrino direction is
isotropic. Vertices uniformly fill the main `target_GdLS` box and both liquid
end-port plugs. RAT's `regexfill` generator weights the three matched physical
volumes by their Geant4 volumes.

The two diameter-143 mm, 2 mm coupling layers use the effective
`optical_gel_rtv27905` material for
the user-identified TECHSiL RTV27905 silicone gel. It uses a 0.97 g/cm³ density
proxy, a PDMS elemental surrogate, and constant refractive index `n=1.405` over
200--800 nm; the latter is reported in the
[BUTTON-30 optical-module characterization](https://doi.org/10.1140/epjp/s13360-025-07266-0).
No path-length-resolved wavelength transmission data are available for a
defensible conversion to bulk attenuation length, so `ABSLENGTH` is
deliberately absent. The model includes Fresnel losses at acrylic/gel/glass
boundaries but no gel bulk absorption. This affects absolute NPE but is common
to both configurations and largely cancels in their ratio.

At each H6527, the gel's central diameter-133 mm area contacts the R1250 glass
face and its radius-66.5...71.5 mm annulus faces a 1 mm air recess before the
diameter-142 mm mechanical case. After the setback, the case shell occupies
radius 70.2...71.0 mm; the outermost 0.5 mm of gel radius and other clearances
remain cavity air. The optical fast surrogate models a diameter-120 mm flat
active inner face, matching the published minimum photocathode diameter.
Separate opaque sibling volumes represent the 0.8 mm-wall magnetic-shield case
and diameter-74 mm rear housing;
their steel and black-acrylic materials and `R=0` skins are
provisional transport proxies. The 140 mm case length, 56 mm rear-housing
length, and 1 mm setback are conservative mappings of Hamamatsu's outline.
Magnetic shielding itself is outside this optical/particle-transport model.

The detector interior uses directional PTFE border surfaces between the Gd-LS
and stainless vessel, including both aperture plugs. The underfill configuration
also enables a headspace-to-vessel border so its dry upper wall receives the
same treatment. The selected `ptfe_500um` record is a zero-thickness effective
coating model with a ground GLISUR finish, polish 0.01, and reflectivity about
0.898 at 420 nm. It does not reduce target volume or add physical PTFE mass.
The record name is only a legacy identifier and does not establish a 0.5 mm
installed thickness. The actual product and thickness, imported curve source,
and wet/dry measurement conditions are unknown, so the response is provisional
rather than a fabricated liner specification. The
underlying RAT-PAC bare-stainless skin remains active only on non-target-facing
surfaces.

## Run

The default production size is 100,000 events per configuration on 16 RAT
worker processes. A short pilot can be requested explicitly.

```bash
# Pilot
./simulation/studies/ibd_fill_comparison/run_comparison.sh \
  --events 1000 --jobs 16

# Example 10,000-event run
./simulation/studies/ibd_fill_comparison/run_comparison.sh \
  --events 10000 --jobs 16 --seed 30260814

# Default production
./simulation/studies/ibd_fill_comparison/run_comparison.sh
```

The runner first checks every placed volume with 100,000 overlap-test points
and 0.001 mm tolerance in both configurations. It then creates slim outntuple
files without per-photoelectron vectors. `mcpecount` remains the exact event
total, including zero-NPE events.

The comparison reports raw total-NPE sums, means, sample standard deviations,
standard errors, quantiles, zero fractions, independent-sample 95% confidence
intervals, and two-sample KS tests. A pooled-reference, 40-quantile-bin direct
standardization also compares NPE after matching the generated positron-energy
distribution between configurations. The analyzer validates every vertex
against the exact union of the rectangular target and both cylindrical port
plugs (not just their enclosing bounds), records observed versus expected port
fractions, and produces NPE, energy, and position diagnostic plots.

`comparison.manifest.json` is the study-wide provenance record. Its writer
requires the full-fill and underfill run manifests to have identical declared
input, simulation-chain, software, dependency-lock, repository, and validation
records. Only the selected user macro and its worker snapshot may differ in the
input block. The runner declares the three physics initialization/generator
macros individually, so transient ROOT/ACLiC build products in the study
directory cannot enter that input set. It independently re-hashes both raw
ROOT files and every comparison artifact—including the exact `compare_npe.C`
analysis source—verifies the
requested event counts and non-overlapping worker seed ranges, and records those
checks alongside the component hashes. The runner rejects result directories
inside either declared input tree so generated files cannot silently alter an
active simulation input snapshot.

The per-generated-event ratio measures optical response. For equal exposure,
the modeled liquid volume changes from `28.964242 L` to `26.964242 L`, including
the two unchanged end-port plugs. The corresponding target-volume (and mass)
ratio is `0.93094934`; the report also gives the NPE ratio after applying this
factor. This rate scaling assumes unchanged composition and uniform
antineutrino flux.

Results produced by the former `airgap_10mm` configuration are retained only
as historical `10 mm = 1.700 L underfill` simulations. They must not be
relabeled or reweighted as 2 L results because changing the optical interface
requires new photon transport. The active runner now writes
`underfill_2L.root` and uses `underfill_2L.mac`.

Likewise, any NPE result produced before the corrected H6527 glass/case model
is historical even if it already used the exact 2 L geometry. The modified
glass contact and nearby opaque case change photon transport, so those runs
must be repeated; a numeric rescaling cannot substitute for new tracking.

## One-slide summary

After a comparison run finishes, generate the three presentation plots and a
single 16:9 summary slide directly from that result directory:

```bash
python3 simulation/studies/ibd_fill_comparison/make_summary_slide.py \
  results/simulation/ibd_fill_comparison/<run-directory>
```

Use `--output-dir` to keep presentation artifacts in a separate directory.
The command writes normalized positron and total-NPE spectra, full/underfill `x-z`
vertex-density maps, and `ibd_fill_ptfe_summary_slide.{png,pdf,pptx}`. Slide
statistics are read from the final `comparison.json`; they are not copied into
the plotting code. The PTFE line in the custom geometry inset represents the
provisional `ptfe_500um` optical response only; the identifier does not assert
a physical 0.5 mm thickness. It has zero transport-geometry thickness, is
deliberately drawn wider for visibility, and explicitly notes
the bare-stainless fallback. The slide annotation records the configured
420 nm reflectivities (approximately 0.898 for PTFE and 0.56 for the fallback)
and the three full-fill versus four underfill internal border surfaces.
