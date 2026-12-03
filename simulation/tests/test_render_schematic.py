#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import io
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock
from xml.etree import ElementTree


SIMULATION_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = SIMULATION_DIR.parent
GEO_PATH = SIMULATION_DIR / "ratdb" / "MD" / "MD.geo"
sys.path.insert(0, str(SIMULATION_DIR))

import render_schematic as schematic  # noqa: E402


class RatdbParserTest(unittest.TestCase):
    def test_comments_trailing_commas_double_suffix_and_repetition(self) -> None:
        source = Path("synthetic.ratdb")
        records = schematic.RatdbParser(
            """
            // line comment with { punctuation
            {
              name: "TEST"
              index: "sample",
              values: [.929d, 1e2, 0x10, 7:2,],
              /* block comment */ enabled: true,
            }
            """,
            source,
        ).parse_all()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["name"], "TEST")
        self.assertEqual(records[0]["values"], [0.929, 100.0, 16, 7, 7])
        self.assertIs(records[0]["enabled"], True)

    def test_single_quoted_strings_are_rejected(self) -> None:
        with self.assertRaisesRegex(
            schematic.SchematicError, "must use double quotes"
        ):
            schematic.RatdbParser(
                "{name: 'TEST', index: \"sample\"}", Path("synthetic.ratdb")
            ).parse_all()


class DetectorModelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.model = schematic.build_detector_model(GEO_PATH)

    def test_geometry_dimensions_are_derived_from_input(self) -> None:
        self.assertEqual(self.model.lead.full_size, (2300.0, 500.0, 500.0))
        self.assertEqual(self.model.hdpe.full_size, (2200.0, 400.0, 400.0))
        self.assertEqual(self.model.cavity.full_size, (2000.0, 200.0, 200.0))
        self.assertEqual(self.model.target.full_size, (1000.0, 170.0, 170.0))
        self.assertEqual(self.model.vessel.full_size, (1004.0, 174.0, 174.0))

    def test_shield_shell_thicknesses_and_volumes(self) -> None:
        def box_volume_m3(full_size: tuple[float, float, float]) -> float:
            return full_size[0] * full_size[1] * full_size[2] / 1.0e9

        for outer, inner, expected_thickness in (
            (self.model.hdpe, self.model.cavity, 100.0),
            (self.model.lead, self.model.hdpe, 50.0),
        ):
            thicknesses = tuple(
                (outer.full_size[axis] - inner.full_size[axis]) / 2.0
                for axis in range(3)
            )
            self.assertEqual(thicknesses, (expected_thickness,) * 3)

        hdpe_volume = box_volume_m3(self.model.hdpe.full_size) - box_volume_m3(
            self.model.cavity.full_size
        )
        lead_volume = box_volume_m3(self.model.lead.full_size) - box_volume_m3(
            self.model.hdpe.full_size
        )
        self.assertAlmostEqual(hdpe_volume, 0.272)
        self.assertAlmostEqual(lead_volume, 0.223)

    def test_detector_global_position_and_hdpe_floor_contact(self) -> None:
        self.assertEqual(self.model.lead.center, (0.0, 0.0, 13.0))
        self.assertEqual(self.model.hdpe.center, (0.0, 0.0, 13.0))
        self.assertEqual(self.model.cavity.center, (0.0, 0.0, 13.0))
        self.assertEqual(
            self.model.lead.bounds,
            ((-1150.0, -250.0, -237.0), (1150.0, 250.0, 263.0)),
        )
        self.assertEqual(
            self.model.hdpe.bounds,
            ((-1100.0, -200.0, -187.0), (1100.0, 200.0, 213.0)),
        )
        self.assertEqual(
            self.model.cavity.bounds,
            ((-1000.0, -100.0, -87.0), (1000.0, 100.0, 113.0)),
        )
        self.assertEqual(self.model.target.center, (0.0, 0.0, 0.0))
        self.assertEqual(self.model.vessel.center, (0.0, 0.0, 0.0))
        self.assertTrue(all(window.center[2] == 0.0 for window in self.model.acrylic))
        self.assertTrue(
            all(
                instance.origin[2] == 0.0
                for instance in self.model.coupling_instances
            )
        )
        self.assertTrue(
            all(instance.origin[2] == 0.0 for instance in self.model.pmt_instances)
        )
        self.assertTrue(
            all(
                instance.origin[2] == 0.0
                for instance in self.model.pmt_case_instances
            )
        )
        self.assertTrue(
            all(
                instance.origin[2] == 0.0
                for instance in self.model.pmt_housing_instances
            )
        )
        assert self.model.cavity.bounds is not None
        assert self.model.vessel.bounds is not None
        cavity_bottom = self.model.cavity.bounds[0][2]
        self.assertEqual(cavity_bottom, -87.0)
        self.assertEqual(self.model.vessel.bounds[0][2], cavity_bottom)
        self.assertTrue(
            all(
                window.bounds is not None
                and window.bounds[0][2] == cavity_bottom
                for window in self.model.acrylic
            )
        )
        self.assertEqual(self.model.warnings, [])

    def test_arrays_and_h6527_profile_are_resolved(self) -> None:
        self.assertEqual(len(self.model.coupling_instances), 2)
        self.assertEqual(len(self.model.pmt_case_instances), 2)
        self.assertEqual(len(self.model.pmt_housing_instances), 2)
        self.assertEqual(len(self.model.pmt_instances), 2)
        self.assertEqual(self.model.coupling_volume.material, "optical_gel_rtv27905")
        self.assertEqual(self.model.coupling_volume.record.get("r_max"), 71.5)
        self.assertEqual(self.model.coupling_volume.record.get("size_z"), 1.0)
        self.assertEqual(max(self.model.pmt_rho_edge), 66.5)
        self.assertEqual(max(self.model.pmt_rho_inner), 60.0)
        self.assertEqual(max(self.model.pmt_z_edge) - min(self.model.pmt_z_edge), 356.0)

        self.assertEqual(self.model.pmt_case_volume.material, "steel")
        self.assertEqual(self.model.pmt_case_volume.record.get("r_min"), 70.2)
        self.assertEqual(self.model.pmt_case_volume.record.get("r_max"), 71.0)
        self.assertEqual(self.model.pmt_case_volume.record.get("size_z"), 70.0)
        self.assertEqual(
            self.model.pmt_case_volume.record.get("surface"),
            "h6527_case_absorber_provisional",
        )
        self.assertEqual(self.model.pmt_housing_volume.material, "acrylic_black")
        self.assertEqual(self.model.pmt_housing_volume.record.get("r_min"), 29.6)
        self.assertEqual(self.model.pmt_housing_volume.record.get("r_max"), 37.0)
        self.assertEqual(self.model.pmt_housing_volume.record.get("size_z"), 28.0)

        case_extents = [
            schematic._instance_axial_interval(instance, 0, 2, 70.0)
            for instance in self.model.pmt_case_instances
        ]
        housing_extents = [
            schematic._instance_axial_interval(instance, 0, 2, 28.0)
            for instance in self.model.pmt_housing_instances
        ]
        self.assertEqual(case_extents, [(510.0, 650.0), (-650.0, -510.0)])
        self.assertEqual(housing_extents, [(809.0, 865.0), (-865.0, -809.0)])

        extents = []
        for instance in self.model.pmt_instances:
            positions = [
                instance.origin[0] + instance.direction[0] * value
                for value in self.model.pmt_z_edge
            ]
            extents.append((min(positions), max(positions)))
        self.assertEqual(extents, [(509.0, 865.0), (-865.0, -509.0)])
        assert self.model.cavity.bounds is not None
        self.assertEqual(self.model.cavity.bounds[1][0] - extents[0][1], 135.0)
        self.assertEqual(extents[1][0] - self.model.cavity.bounds[0][0], 135.0)

        assembly = schematic.model_summary(self.model)["h6527_assembly"]
        self.assertEqual(assembly["outer_diameter_mm"], 142.0)
        self.assertEqual(assembly["glass_envelope_diameter_mm"], 133.0)
        self.assertEqual(assembly["photocathode_minimum_diameter_mm"], 120.0)
        self.assertAlmostEqual(assembly["magnetic_case_wall_mm"], 0.8)
        self.assertEqual(assembly["magnetic_case_length_mm"], 140.0)
        self.assertEqual(assembly["socket_housing_outer_diameter_mm"], 74.0)
        self.assertEqual(assembly["socket_housing_length_mm"], 56.0)
        self.assertIn("provisional", assembly["surface_status"])

        coupling_half = float(self.model.coupling_volume.record["size_z"])
        positive_coupling = next(
            instance
            for instance in self.model.coupling_instances
            if instance.origin[0] > 0.0
        )
        negative_coupling = next(
            instance
            for instance in self.model.coupling_instances
            if instance.origin[0] < 0.0
        )
        self.assertEqual(
            (positive_coupling.origin[0] - coupling_half,
             positive_coupling.origin[0] + coupling_half),
            (507.0, 509.0),
        )
        self.assertEqual(
            (negative_coupling.origin[0] - coupling_half,
             negative_coupling.origin[0] + coupling_half),
            (-509.0, -507.0),
        )

    def test_ports_exclude_nonphysical_border_records(self) -> None:
        self.assertEqual(
            [volume.index for volume in self.model.ports],
            ["target_GdLS_port_minus", "target_GdLS_port_plus"],
        )
        self.assertTrue(
            all(
                volume.type == "tube" and "gdls" in volume.material.lower()
                for volume in self.model.ports
            )
        )
        misleading_border = schematic.Volume(
            index="ptfe_port_border_only",
            type="border",
            material="",
            mother="shield_cavity",
            record={},
            center=(0.0, 0.0, 0.0),
            rotation=schematic.identity_matrix(),
            half_extent=None,
        )
        self.assertFalse(schematic._is_gdls_port(misleading_border))

    def test_active_inner_ptfe_surfaces_are_resolved(self) -> None:
        self.assertEqual(self.model.interior_ptfe_surfaces, ["ptfe_md_tuned_r050"])
        self.assertEqual(
            [border.index for border in self.model.interior_ptfe_borders],
            [
                "ptfe_end_minus_to_vessel",
                "ptfe_end_plus_to_vessel",
                "ptfe_target_to_vessel",
            ],
        )
        self.assertNotIn(
            "ptfe_headspace_to_vessel",
            [border.index for border in self.model.interior_ptfe_borders],
        )
        summary = schematic.model_summary(self.model)["optical_surfaces"]
        self.assertEqual(
            summary["interior_ptfe"]["geometric_thickness_mm"], 0.0
        )
        self.assertEqual(summary["exterior_steel"], "bare stainless fallback")

    def test_input_is_not_modified(self) -> None:
        expected = hashlib.sha256(GEO_PATH.read_bytes()).hexdigest()
        self.assertEqual(self.model.source_sha256, expected)


class OutputTest(unittest.TestCase):
    @staticmethod
    def _main_quiet(arguments: list[str]) -> int:
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return schematic.main(arguments)

    def test_svg_and_pdf_are_vector_outputs(self) -> None:
        try:
            schematic._load_cairo()
        except schematic.SchematicError as exc:
            self.skipTest(str(exc))
        with tempfile.TemporaryDirectory(prefix="md-schematic-test.") as temporary:
            prefix = Path(temporary) / "figure"
            status = self._main_quiet(
                [str(GEO_PATH), "--output-prefix", str(prefix), "--force"]
            )
            self.assertEqual(status, 0)
            svg_path = prefix.with_suffix(".svg")
            pdf_path = prefix.with_suffix(".pdf")
            self.assertTrue(svg_path.is_file())
            self.assertTrue(pdf_path.is_file())
            root = ElementTree.parse(svg_path).getroot()
            self.assertTrue(root.tag.endswith("svg"))
            svg_text = svg_path.read_text(encoding="utf-8")
            self.assertNotIn("<image", svg_text)
            self.assertNotIn("http://", svg_text.replace("http://www.w3.org/2000/svg", ""))
            self.assertIn("Brick face 200 x 100 mm, depth 50 mm", svg_text)
            pdf_bytes = pdf_path.read_bytes()
            self.assertTrue(pdf_bytes.startswith(b"%PDF-1.5"))
            self.assertNotIn(b"/Subtype /Image", pdf_bytes)

    def test_suffix_in_output_prefix_is_preserved(self) -> None:
        with tempfile.TemporaryDirectory(prefix="md-schematic-test.") as temporary:
            prefix = Path(temporary) / "figure.v2"
            status = self._main_quiet(
                [
                    str(GEO_PATH),
                    "--format",
                    "svg",
                    "--output-prefix",
                    str(prefix),
                ]
            )
            self.assertEqual(status, 0)
            self.assertTrue(Path(f"{prefix}.svg").is_file())
            self.assertFalse((Path(temporary) / "figure.svg").exists())

    def test_cjk_svg_text_selects_an_explicit_cjk_font(self) -> None:
        scene = schematic.build_scene(
            DetectorModelTest.model,
            title="MD 검출기 차폐 구조",
            theme="color",
            brick_seams="none",
            long_axis="x",
            vertical_axis="z",
        )
        svg = schematic.render_svg(scene)
        title_line = next(
            line for line in svg.splitlines() if ">MD 검출기 차폐 구조</text>" in line
        )
        self.assertIn('font-family="Noto Sans CJK KR"', title_line)

    def test_ptfe_surface_is_annotated_as_zero_thickness(self) -> None:
        scene = schematic.build_scene(
            DetectorModelTest.model,
            title="MD detector geometry",
            theme="color",
            brick_seams="none",
            long_axis="x",
            vertical_axis="z",
        )
        svg = schematic.render_svg(scene)
        self.assertIn(
            ">Provisional PTFE optical surface (zero geometric thickness; "
            "product/thickness unknown)</text>",
            svg,
        )
        self.assertIn(
            ">Tuned table: ptfe_md_tuned_r050; R=0.50 wet/dry (paper-tuned) | "
            "exterior steel: bare stainless fallback</text>",
            svg,
        )
        self.assertIn(">RTV27905 gel</text>", svg)
        self.assertIn(">magnetic case</text>", svg)
        self.assertIn(">socket housing</text>", svg)
        self.assertIn("H6527 assembly Ø142", svg)
        self.assertIn("Glass Ø133; active ≥Ø120; case t=0.8 × 140", svg)
        self.assertIn("surface provisional", svg)
        self.assertGreaterEqual(svg.count('fill="#46536A"'), 5)
        self.assertGreaterEqual(svg.count('fill="#202633"'), 4)
        self.assertTrue(
            any(
                item.data.get("stroke") == "#FFFFFF"
                and item.data.get("dash") == [3.0, 2.0]
                for item in scene.items
            )
        )
        self.assertIn('stroke="#FFFFFF"', svg)
        self.assertIn('stroke-dasharray="3 2"', svg)

    def test_dump_cannot_overwrite_a_resolved_input_even_with_force(self) -> None:
        with tempfile.TemporaryDirectory(prefix="md-schematic-test.") as temporary:
            copied_ratdb = Path(temporary) / "MD"
            shutil.copytree(GEO_PATH.parent, copied_ratdb)
            copied_geo = copied_ratdb / GEO_PATH.name
            before = hashlib.sha256(copied_geo.read_bytes()).hexdigest()
            status = self._main_quiet(
                [
                    str(copied_geo),
                    "--validate-only",
                    "--dump-model",
                    str(copied_geo),
                    "--force",
                ]
            )
            self.assertEqual(status, 2)
            self.assertEqual(hashlib.sha256(copied_geo.read_bytes()).hexdigest(), before)

    def test_dump_and_artwork_destinations_must_be_distinct(self) -> None:
        with tempfile.TemporaryDirectory(prefix="md-schematic-test.") as temporary:
            prefix = Path(temporary) / "collision"
            collision = Path(f"{prefix}.svg")
            collision.write_text("sentinel\n", encoding="utf-8")
            status = self._main_quiet(
                [
                    str(GEO_PATH),
                    "--format",
                    "svg",
                    "--output-prefix",
                    str(prefix),
                    "--dump-model",
                    str(collision),
                    "--force",
                ]
            )
            self.assertEqual(status, 2)
            self.assertEqual(collision.read_text(encoding="utf-8"), "sentinel\n")

    def test_scene_failure_does_not_write_dump_or_artwork(self) -> None:
        with tempfile.TemporaryDirectory(prefix="md-schematic-test.") as temporary:
            prefix = Path(temporary) / "invalid-axes"
            dump = Path(temporary) / "resolved.json"
            status = self._main_quiet(
                [
                    str(GEO_PATH),
                    "--format",
                    "svg",
                    "--output-prefix",
                    str(prefix),
                    "--dump-model",
                    str(dump),
                    "--long-axis",
                    "x",
                    "--vertical-axis",
                    "x",
                ]
            )
            self.assertEqual(status, 2)
            self.assertFalse(dump.exists())
            self.assertFalse(Path(f"{prefix}.svg").exists())

    def test_missing_pdf_backend_does_not_leave_partial_outputs(self) -> None:
        with tempfile.TemporaryDirectory(prefix="md-schematic-test.") as temporary:
            prefix = Path(temporary) / "no-backend"
            dump = Path(temporary) / "resolved.json"
            with mock.patch.object(
                schematic,
                "_load_cairo",
                side_effect=schematic.SchematicError("PDF backend unavailable"),
            ):
                status = self._main_quiet(
                    [
                        str(GEO_PATH),
                        "--output-prefix",
                        str(prefix),
                        "--dump-model",
                        str(dump),
                    ]
                )
            self.assertEqual(status, 2)
            self.assertFalse(dump.exists())
            self.assertFalse(Path(f"{prefix}.svg").exists())
            self.assertFalse(Path(f"{prefix}.pdf").exists())

    def test_existing_one_of_multiple_outputs_prevents_all_writes(self) -> None:
        with tempfile.TemporaryDirectory(prefix="md-schematic-test.") as temporary:
            prefix = Path(temporary) / "existing"
            pdf_path = Path(f"{prefix}.pdf")
            pdf_path.write_bytes(b"sentinel")
            status = self._main_quiet(
                [str(GEO_PATH), "--output-prefix", str(prefix)]
            )
            self.assertEqual(status, 2)
            self.assertEqual(pdf_path.read_bytes(), b"sentinel")
            self.assertFalse(Path(f"{prefix}.svg").exists())

    def test_directory_destination_is_rejected_before_any_write(self) -> None:
        with tempfile.TemporaryDirectory(prefix="md-schematic-test.") as temporary:
            prefix = Path(temporary) / "directory-output"
            svg_path = Path(f"{prefix}.svg")
            svg_path.mkdir()
            dump = Path(temporary) / "sentinel.json"
            dump.write_text("sentinel\n", encoding="utf-8")
            status = self._main_quiet(
                [
                    str(GEO_PATH),
                    "--format",
                    "svg",
                    "--output-prefix",
                    str(prefix),
                    "--dump-model",
                    str(dump),
                    "--force",
                ]
            )
            self.assertEqual(status, 2)
            self.assertEqual(dump.read_text(encoding="utf-8"), "sentinel\n")
            self.assertTrue(svg_path.is_dir())

    def test_commit_failure_rolls_back_every_destination(self) -> None:
        with tempfile.TemporaryDirectory(prefix="md-schematic-test.") as temporary:
            first = Path(temporary) / "first.txt"
            second = Path(temporary) / "second.txt"
            first.write_text("old first\n", encoding="utf-8")
            second.write_text("old second\n", encoding="utf-8")
            real_replace = schematic.os.replace
            failed = False

            def fail_second_install(source: object, destination: object) -> None:
                nonlocal failed
                source_path = Path(source)  # type: ignore[arg-type]
                destination_path = Path(destination)  # type: ignore[arg-type]
                if (
                    not failed
                    and destination_path == second
                    and ".tmp." in source_path.name
                ):
                    failed = True
                    raise OSError("injected commit failure")
                real_replace(source, destination)

            with mock.patch.object(schematic.os, "replace", fail_second_install):
                with self.assertRaisesRegex(
                    schematic.SchematicError, "injected commit failure"
                ):
                    schematic._write_outputs(
                        [
                            ("text", first, "new first\n"),
                            ("text", second, "new second\n"),
                        ]
                    )
            self.assertEqual(first.read_text(encoding="utf-8"), "old first\n")
            self.assertEqual(second.read_text(encoding="utf-8"), "old second\n")
            self.assertEqual(
                sorted(path.name for path in Path(temporary).iterdir()),
                ["first.txt", "second.txt"],
            )

    def test_interrupt_during_commit_restores_existing_output(self) -> None:
        with tempfile.TemporaryDirectory(prefix="md-schematic-test.") as temporary:
            destination = Path(temporary) / "figure.svg"
            destination.write_text("old figure\n", encoding="utf-8")
            real_replace = schematic.os.replace

            def interrupt_install(source: object, target: object) -> None:
                source_path = Path(source)  # type: ignore[arg-type]
                target_path = Path(target)  # type: ignore[arg-type]
                if target_path == destination and ".tmp." in source_path.name:
                    raise KeyboardInterrupt
                real_replace(source, target)

            with mock.patch.object(schematic.os, "replace", interrupt_install):
                with self.assertRaises(KeyboardInterrupt):
                    schematic._write_outputs(
                        [("text", destination, "new figure\n")]
                    )
            self.assertEqual(
                destination.read_text(encoding="utf-8"), "old figure\n"
            )
            self.assertEqual(
                [path.name for path in Path(temporary).iterdir()],
                ["figure.svg"],
            )

    def test_interrupt_during_rollback_preserves_recovery_backup(self) -> None:
        with tempfile.TemporaryDirectory(prefix="md-schematic-test.") as temporary:
            first = Path(temporary) / "first.txt"
            second = Path(temporary) / "second.txt"
            first.write_text("old first\n", encoding="utf-8")
            second.write_text("old second\n", encoding="utf-8")
            real_replace = schematic.os.replace
            install_failed = False
            rollback_interrupted = False

            def fail_install_and_rollback(source: object, target: object) -> None:
                nonlocal install_failed, rollback_interrupted
                source_path = Path(source)  # type: ignore[arg-type]
                target_path = Path(target)  # type: ignore[arg-type]
                if (
                    not install_failed
                    and target_path == second
                    and ".tmp." in source_path.name
                ):
                    install_failed = True
                    raise OSError("injected install failure")
                if (
                    install_failed
                    and not rollback_interrupted
                    and target_path == second
                    and ".backup." in source_path.name
                ):
                    rollback_interrupted = True
                    raise KeyboardInterrupt
                real_replace(source, target)

            with mock.patch.object(
                schematic.os, "replace", fail_install_and_rollback
            ):
                with self.assertRaisesRegex(
                    schematic.SchematicError, "rollback incomplete"
                ):
                    schematic._write_outputs(
                        [
                            ("text", first, "new first\n"),
                            ("text", second, "new second\n"),
                        ]
                    )
            self.assertEqual(first.read_text(encoding="utf-8"), "old first\n")
            self.assertFalse(second.exists())
            backups = list(Path(temporary).glob(".second.txt.backup.*"))
            self.assertEqual(len(backups), 1)
            self.assertEqual(backups[0].read_text(encoding="utf-8"), "old second\n")


if __name__ == "__main__":
    unittest.main()
