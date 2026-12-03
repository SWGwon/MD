#!/usr/bin/env python3

import importlib.util
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest


SCRIPT_DIR = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location(
    "md_optical_scan", SCRIPT_DIR / "optical_scan.py"
)
assert SPEC and SPEC.loader
SCAN = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SCAN)


class OpticalScanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.curves = SCAN.load_base_curves()
        optics_text = SCAN.OPTICS_PATH.read_text(encoding="utf-8")
        cls.gdls_record = SCAN.find_record(optics_text, "OPTICS", "GdLS_RENE")

    def test_phase2_matrix_has_expected_28_unique_points(self):
        grid = json.loads(
            (SCRIPT_DIR / "grid_phase2_r_abs.json").read_text(encoding="utf-8")
        )
        points = SCAN.expand_points(grid)
        self.assertEqual(len(points), 28)
        pairs = {
            (
                point["parameters"]["ptfe_wet_flat_reflectivity"],
                point["parameters"]["gdls_attenuation_scale"],
            )
            for point in points
        }
        self.assertEqual(len(pairs), 28)
        self.assertIn((0.56, 0.25), pairs)
        self.assertIn((0.68, 2.0), pairs)

    def test_full_record_override_scales_attenuation_and_retains_physics(self):
        parameters = dict(SCAN.PARAMETER_DEFAULTS)
        parameters["gdls_attenuation_scale"] = 0.25
        parameters["gdls_force_full_record_override"] = True
        override = SCAN.build_gdls_override(
            self.gdls_record, parameters, self.curves
        )
        record = SCAN.find_record(override, "OPTICS", "GdLS_RENE")
        wavelengths = SCAN.parse_numeric_array(record, "ABSLENGTH_value1")
        lengths = SCAN.parse_numeric_array(record, "ABSLENGTH_value2")
        self.assertEqual(wavelengths, self.curves["gdls_abs_wavelength_nm"])
        self.assertEqual(len(lengths), len(self.curves["gdls_abs_length_mm"]))
        for actual, expected in zip(lengths, self.curves["gdls_abs_length_mm"]):
            self.assertAlmostEqual(actual, expected * 0.25, places=9)
        for retained_field in (
            "SCINTILLATION_value1",
            "SCINTILLATION_value2",
            "SCINTWAVEFORM_value1",
            "REEMISSION_PROB_value2",
            "PROPERTY_LIST",
        ):
            self.assertIn(retained_field, record)

    def test_initializer_uses_full_record_load_not_array_element_commands(self):
        parameters = dict(SCAN.PARAMETER_DEFAULTS)
        parameters["gdls_attenuation_scale"] = 0.5
        with tempfile.TemporaryDirectory() as temporary:
            override_path = Path(temporary) / "GdLS_RENE_override.ratdb"
            initializer, diagnostics = SCAN.build_initializer(
                parameters, self.curves, override_path
            )
        self.assertIn(f"/rat/db/load {override_path}", initializer)
        self.assertNotIn("ABSLENGTH_value2[", initializer)
        self.assertEqual(diagnostics["gdls_abs_length_at_420nm"], 1170.065)

    def test_zero_coverage_uses_exact_stainless_surface(self):
        parameters = dict(SCAN.PARAMETER_DEFAULTS)
        parameters["ptfe_wet_coverage"] = 0.0
        parameters["ptfe_dry_coverage"] = 0.0
        # The scan's 8000 photons/MeV default differs from the MD default, so
        # every legacy point carries the full GdLS record override.
        initializer, diagnostics = SCAN.build_initializer(
            parameters, self.curves, Path("GdLS_RENE_override.ratdb")
        )
        self.assertIn(
            '/rat/db/set GEO[ptfe_target_to_vessel] surface "stainless_steel"',
            initializer,
        )
        self.assertEqual(
            diagnostics["wet_surface_mode"], "exact_RAT_stainless_surface"
        )

    def test_initializer_applies_individual_pmt_efficiency_corrections(self):
        parameters = dict(SCAN.PARAMETER_DEFAULTS)
        parameters["pmt0_efficiency_corr"] = 1.25
        parameters["pmt1_efficiency_corr"] = 0.95
        initializer, diagnostics = SCAN.build_initializer(
            parameters, self.curves, Path("GdLS_RENE_override.ratdb")
        )
        self.assertIn(
            "/rat/db/set PMTINFO_MD_5inch efficiency_corr [1.25,0.95]",
            initializer,
        )
        self.assertEqual(diagnostics["pmt0_efficiency_corr"], 1.25)
        self.assertEqual(diagnostics["pmt1_efficiency_corr"], 0.95)

    def test_legacy_defaults_stay_explicit_under_tuned_md_defaults(self):
        parameters = dict(SCAN.PARAMETER_DEFAULTS)
        self.assertEqual(SCAN.base_gdls_light_yield(), 10000.0)
        with self.assertRaises(SCAN.ScanError):
            SCAN.build_initializer(parameters, self.curves)
        initializer, _ = SCAN.build_initializer(
            parameters, self.curves, Path("GdLS_RENE_override.ratdb")
        )
        self.assertIn("/rat/db/set PMTINFO_MD_5inch efficiency_corr [1,1]", initializer)

    def test_metrics_cache_requires_both_content_hashes(self):
        current = {
            "provenance": {
                "input_root_sha256": "root-hash",
                "extractor_sha256": "extractor-hash",
            }
        }
        self.assertTrue(
            SCAN.metrics_cache_is_current(current, "root-hash", "extractor-hash")
        )
        self.assertFalse(
            SCAN.metrics_cache_is_current(current, "changed", "extractor-hash")
        )
        self.assertFalse(
            SCAN.metrics_cache_is_current(current, "root-hash", "changed")
        )
        self.assertFalse(
            SCAN.metrics_cache_is_current({}, "root-hash", "extractor-hash")
        )

    def test_metrics_payload_rejects_wrong_entries_and_nonzero_qa(self):
        metrics = {
            "schema_version": 1,
            "generated_entries": 20,
            "qa": {
                "malformed_pmt_vector_entries": 0,
                "unknown_pmt_id_occurrences": 0,
                "pmt_sum_mismatch_entries": 0,
            },
        }
        SCAN.validate_metrics_payload(metrics, 20, Path("metrics.json"))
        wrong_entries = json.loads(json.dumps(metrics))
        wrong_entries["generated_entries"] = 19
        with self.assertRaises(SCAN.ScanError):
            SCAN.validate_metrics_payload(wrong_entries, 20, Path("metrics.json"))
        failed_qa = json.loads(json.dumps(metrics))
        failed_qa["qa"]["pmt_sum_mismatch_entries"] = 1
        with self.assertRaises(SCAN.ScanError):
            SCAN.validate_metrics_payload(failed_qa, 20, Path("metrics.json"))

    def test_run_spec_index_and_output_path_are_strict(self):
        duplicate = {
            "runs": [
                {"point": "p", "source": "Cs137"},
                {"point": "p", "source": "Cs137"},
            ]
        }
        with self.assertRaises(SCAN.ScanError):
            SCAN.index_run_specs(duplicate)
        with tempfile.TemporaryDirectory() as temporary:
            expected = Path(temporary) / "expected.root"
            SCAN.require_matching_output_path(
                {"output": str(expected)}, expected, "p", "Cs137"
            )
            with self.assertRaises(SCAN.ScanError):
                SCAN.require_matching_output_path(
                    {"output": str(Path(temporary) / "other.root")},
                    expected,
                    "p",
                    "Cs137",
                )

    def test_schema_v2_design_locks_generated_artifacts(self):
        with tempfile.TemporaryDirectory() as temporary:
            temporary_path = Path(temporary)
            grid_path = temporary_path / "grid.json"
            grid_path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "description": "lock test",
                        "include_baseline": True,
                    }
                ),
                encoding="utf-8",
            )
            output_dir = temporary_path / "generated"
            SCAN.command_design(
                SimpleNamespace(grid=grid_path, output_dir=output_dir)
            )
            design_path = output_dir / "design.json"
            design = json.loads(design_path.read_text(encoding="utf-8"))
            self.assertEqual(design["schema_version"], 2)
            self.assertEqual(
                SCAN.verify_design_locks(design, design_path),
                "schema_v2_input_and_artifact_sha256_locked",
            )
            source_path = Path(design["points"][0]["source_macros"]["Cs137"])
            source_path.write_text(
                source_path.read_text(encoding="utf-8") + "# tampered\n",
                encoding="utf-8",
            )
            with self.assertRaises(SCAN.ScanError):
                SCAN.verify_design_locks(design, design_path)


if __name__ == "__main__":
    unittest.main()
