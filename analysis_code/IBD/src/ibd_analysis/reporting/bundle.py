"""Portable, immutable-result copy with figures, report and a verified CSV."""

import csv
import html
import json
import os
import re
import shutil
import tempfile
from pathlib import Path

from ibd_analysis.contracts import content_hash
from ibd_analysis.io.cache import sha256_file
from ibd_analysis.jobs.access import open_result
from ibd_analysis.jobs.storage import checked_file, read_json

from .csvio import encode, verify_candidates, write_candidates
from .plots import make_plots

VERSION = "s08-reporting-1"
REASONS = {
    "INPUT_TIME": "invalid ordering, self-pair or unusable time",
    "MAIN_QUALITY": "main ch0/ch1 quality selection failed",
    "CALIBRATION": "requested quantity/calibration unavailable or invalid",
    "PROMPT_RANGE": "prompt role fails configured low ≤ prompt < high",
    "DELAYED_RANGE": "delayed role fails configured low ≤ delayed < high",
    "PROMPT_PSD": "prompt role fails the source-trained PSD condition",
    "DELAYED_PSD": "delayed role fails the source-trained PSD/optional score condition",
    "DT_WINDOW": "dt fails dt_min_ns ≤ dt_ns < dt_max_ns",
    "SAME_RECORD_TAG": "same source record has ch2 OR ch3 veto tag",
    "OBSERVED_VETO_WINDOW": "endpoint lies in observed veto interval union",
    "VETO_UNKNOWN": "veto signal observation unknown, configured unknown policy applies",
    "CONTEXT_TRUNCATED": "required context unavailable across GTI/part boundary",
    "MULTIPLICITY": "extra configured main-like records in configured pair context",
    "SHARED_EVENT": "pair reuses source under configured shared-event policy",
}
LIMITS = [
    "탐색 prompt–delayed 후보이며 확정 IBD 수가 아니다.",
    "Main ch0/1, veto ch2 OR ch3. recorded_peak_or와 legacy_inband_veto는 별도 정책이다.",
    "ADC_sample, 명목 NPE, 교정 MeV를 구분한다. "
    "교정 상태는 capabilities와 각 energy cell에 보존한다.",
    "schema3 signed charge 적분창은 -20 ≤ t − t_peak < +40 ns. "
    "ShortCharge alias로 PSD를 만들 수 없다.",
    "PulseStart_T0는 peak sample index이며 onset/절대시각이 아니다.",
    "RAW/cache는 묶음에 포함하지 않는다. 연결되지 않은 사건 파형은 missing이며 생성하지 않는다.",
    "DAQ live time unknown. elapsed와 observed-veto-subtracted analysis exposure는 "
    "DAQ live time이 아니다.",
    "Observed muon history는 record-only ch2/3 때문에 불완전하다. 미관측을 무신호로 바꾸지 않는다.",
    "Pair acceptance와 excess의 상태는 저장값을 따른다. "
    "기하학적 opportunity [s²]는 검출 효율이 아니다.",
    "Correlated excess는 순수 IBD 수 또는 검출 유의도가 아니다. 절대 IBD rate는 제공하지 않는다.",
    "표시/검색 필터와 편집 중 config는 export에 적용되지 않는다. "
    "저장된 전체 후보와 config를 내보낸다.",
]


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def write_table(path, rows):
    if not rows:
        Path(path).write_text("")
        return
    with Path(path).open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(rows[0])
        writer.writerows([encode(row.get(key)) for key in rows[0]] for row in rows)


def safe_file(root, relative):
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError(f"missing/escaping export artifact: {relative}")
    return path


def readable_table(headers, rows):
    def cell(value):
        return "null" if value is None else str(value)

    markdown = ["|" + "|".join(headers) + "|", "|" + "|".join("---" for _ in headers) + "|"]
    markdown += ["|" + "|".join(cell(v) for v in row) + "|" for row in rows]
    markup = "<table><tr>" + "".join(f"<th>{html.escape(h)}</th>" for h in headers) + "</tr>"
    markup += "".join(
        "<tr>" + "".join(f"<td>{html.escape(cell(v))}</td>" for v in row) + "</tr>" for row in rows
    )
    return markdown, markup + "</table>"


def report(root, value, plots, provenance):
    from ibd_analysis.campaign.models import manifest_context
    from ibd_analysis.contracts import DatasetManifest

    measurement = manifest_context(DatasetManifest.model_validate(value["manifest"]))
    result, bg = value["result"], value["background"]
    limits = list(LIMITS)
    if result["config"].get("waveform"):
        limits[3] = (
            "charge = sqrt(Q0_220 × Q1_220), baseline first 100 samples; "
            "PSD = mean(1 − Q40/Q220). Native ShortCharge alias is not used. "
            "Source score is empirical and can impose a charge boundary; it is not IBD probability."
        )
    summary = {
        "candidate_count": result["candidate_count"],
        "status": result["status"],
        "result_kind": result["result_kind"],
        "config_hash": result["config_hash"],
        "manifest_hash": result["manifest_hash"],
        "exposure": result["exposure"],
        "backgrounds": result["backgrounds"],
        "capabilities": result["capabilities"],
        "cutflow": result["cutflow"],
        "warnings": result["warnings"],
        "alpha_uncertainty": {
            key: bg[key]
            for key in (
                "alpha_uncertainty",
                "alpha_uncertainty_scope",
                "alpha_total_uncertainty",
                "alpha_model_systematic_uncertainty",
            )
        },
        "uncertainty": bg["uncertainty"],
        "shift_normalizations": bg["shift_normalizations"],
        "opportunity_order": bg["opportunity_order"],
        "opportunity_s2": bg["opportunity_s2"],
        "control_exposure_definitions": bg["control_exposure_definitions"],
        "unvalidated_reasons": bg["unvalidated_reasons"],
        "notices": value["notices"],
        "limits": limits,
        "provenance": provenance,
    }
    if measurement is not None:
        summary["measurement_context"] = measurement.model_dump(mode="json")
    write_json(root / "summary.json", summary)
    write_json(root / "plot_data.json", plots)
    write_json(
        root / "reasons.json",
        {
            "bit_order": list(REASONS),
            "definitions": REASONS,
            "masks": "failed bit only meaningful when evaluated; unknown/context stored separately",
            "cutflow": "records checks parallel; pairs sequential; entered=passed+rejected+unknown",
            "diagnostics": "selection/diagnostic_pairs: compact source entries "
            "+ failed_mask/context; "
            "controls: base/effective masks, membership and boundary flags",
            "config": result["config"],
        },
    )
    write_table(root / "cutflow.csv", result["cutflow"])
    control_rows = [
        {
            k: b[k]
            for k in (
                "control",
                "on_count",
                "off_count",
                "alpha",
                "excess",
                "variance",
                "status",
                "alpha_definition",
                "uncertainty_method",
            )
        }
        for b in result["backgrounds"]
    ]
    write_table(root / "background_controls.csv", control_rows)
    shift_rows = [
        {
            **row,
            "excess": (
                row["on_count"] - row["alpha"] * row["off_count"]
                if row["alpha"] is not None
                else None
            ),
            "status": result["backgrounds"][0]["status"],
        }
        for row in bg["shift_normalizations"]
    ]
    write_table(root / "shift_normalizations.csv", shift_rows)
    exposure = result["exposure"]
    tables = [
        readable_table(
            ["Exposure", "Value", "Unit / meaning"],
            [
                [k, exposure[k], "s; observed stream"]
                for k in (
                    "elapsed_observed_s",
                    "good_time_s",
                    "observed_veto_excluded_s",
                    "analysis_exposure_s",
                )
            ]
            + [
                [
                    "daq_live_time_s",
                    exposure["daq_live_time_s"],
                    exposure["daq_live_time"]["status"],
                ],
                [
                    "pair_acceptance",
                    exposure["pair_acceptance"]["value"],
                    exposure["pair_acceptance"]["status"],
                ],
            ],
        ),
        readable_table(
            ["Control", "F", "C", "alpha", "Excess", "Variance", "Status"],
            [
                [
                    b[k]
                    for k in (
                        "control",
                        "on_count",
                        "off_count",
                        "alpha",
                        "excess",
                        "variance",
                        "status",
                    )
                ]
                for b in result["backgrounds"]
            ],
        ),
        readable_table(
            ["Capability", "Status", "Reason"],
            [
                [k, v["status"], v["reason"]]
                for k, v in result["capabilities"].items()
                if isinstance(v, dict)
            ],
        ),
        readable_table(
            ["Stage", "Population", "Entered", "Passed", "Rejected", "Unknown"],
            [
                [
                    row[k]
                    for k in ("stage", "population", "entered", "passed", "rejected", "unknown")
                ]
                for row in result["cutflow"]
            ],
        ),
    ]
    links = [
        "summary.json",
        "candidates.parquet",
        "candidates.csv",
        "candidate_schema.json",
        "manifest.json",
        "config.json",
        "job.json",
        "result.json",
        "background.json",
        "cutflow.csv",
        "reasons.json",
        "background_controls.csv",
        "shift_normalizations.csv",
        "plot_data.json",
        "provenance.json",
        "waveform_verification.json",
    ]
    links = [p for p in links if (root / p).is_file()]
    lines = [
        "# IBD 로컬 분석 결과",
        "",
        f"저장 상태 **{result['status']}**, "
        f"종류 **{result['result_kind']}**, 후보 **{result['candidate_count']:,}**.",
        "",
        f"Profile `{result['config']['profile_name']}`, config `{result['config_hash']}`.",
        f"Manifest `{result['manifest_hash']}`, backend `{result['code_revision']}`.",
        "",
        "TTT는 8 ns/count, 관측 분해능은 16 ns다. 정수 local_ns는 segment.first_ttt 기준이며 "
        "서로 다른 part 시계를 이어 붙이지 않는다. 시간/에너지 창의 하한 포함, 상한 제외.",
        "",
        "## 수치와 상태",
        "",
        "전체 정밀도의 GUI 공통 저장값을 아래에 수록했다. "
        "null은 0이 아닌 unavailable/unknown이며 설명 필드를 함께 읽는다.",
        "",
        *[line for table, _ in tables for line in [*table, ""]],
        "전체 source/segment 목록과 정밀한 수치는 manifest.json / summary.json을 참고한다. "
        "Shift별 excess는 저장된 on_count - alpha × off_count의 표시용 차이다.",
        "",
        "```json",
        json.dumps(
            {
                k: summary[k]
                for k in (
                    "candidate_count",
                    "alpha_uncertainty",
                )
            },
            ensure_ascii=False,
            indent=2,
        ),
        "```",
        "",
        "## 해석 범위",
        "",
        *[f"- {v}" for v in limits],
        "",
        *[f"- 저장 경고: {v}" for v in result["warnings"]],
        "",
        "통계 오차는 저장된 joint within-segment block bootstrap과 alpha 재추정을 따른다. "
        "사건/shift 공분산을 보존하지만 block 교환가능성·상관길이 가정과 acceptance model bias는 "
        "별개다. `background.json`의 assumptions, covariance, percentile 구간을 함께 읽는다. "
        "reverse/관측 muon 대조에 정당화되지 않은 alpha나 차감 오차를 만들지 않는다.",
        "",
        "## 그림",
        "",
    ]
    for name, data in plots.items():
        lines += [
            f"### {name}",
            "",
            data["scope"] + ". " + data["normalization"],
            "",
            f"![{name}](figures/{name}.png)",
            "",
            f"[PDF](figures/{name}.pdf)",
            "",
        ]
    lines += [
        "## 파일과 재열기",
        "",
        *[f"- [{p}]({p})" for p in links],
        "",
        "이 디렉터리에서 `ibd-analysis verify-export .`, `ibd-analysis open .`, "
        "`ibd-gui --result .`를 실행한다. 원본/RAW/cache 없이 표와 그림을 열 수 있다. "
        "source scalar 상세 조회는 manifest의 원본 ROOT 경로가 필요하다. "
        "export.json은 원래 index.json에 더하여 추가 파일의 checksum을 기록한다.",
        "",
    ]
    if measurement is not None:
        lines += [
            "## 측정 조건",
            "",
            f"프로젝트 {measurement.campaign_id} · run {measurement.run_id} · {measurement.role}",
            f"검출기 구성 {measurement.detector.configuration_id} · "
            f"Gd {measurement.detector.gd_percent}% ({measurement.detector.gd_basis}) · "
            f"DIN {measurement.detector.din_percent}% ({measurement.detector.din_basis})",
            f"위치 {measurement.position.label} · 거리 {measurement.position.distance_m} m · "
            f"거리 불확실성 {measurement.position.distance_uncertainty_m} m",
            f"원자로 열출력 {measurement.reactor_power_mw} MW",
            "",
            *measurement.notices(),
            "",
            "전체 조건과 교정 적용 근거는 summary.json의 measurement_context에 보존됩니다.",
            "",
        ]
    markdown = "\n".join(lines)
    (root / "report.md").write_text(markdown)
    # A dependency-free HTML with escaped report text and real local image/file links.
    gallery = "".join(
        f'<figure><img src="figures/{name}.png" alt="{name}">'
        f"<figcaption>{html.escape(data['normalization'])} "
        f'<a href="figures/{name}.pdf">PDF</a></figcaption></figure>'
        for name, data in plots.items()
    )
    link_html = " ".join(f'<a href="{p}">{p}</a>' for p in ["report.md", *links])
    (root / "report.html").write_text(
        '<!doctype html><html lang="ko"><meta charset="utf-8"><title>IBD result</title>'
        "<style>body{max-width:1100px;margin:2em auto;font:16px sans-serif;padding:1em}"
        "pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f4f5f7;padding:1em}"
        "img{max-width:100%}a{margin-right:1em}figure{margin:2em 0}"
        "table{border-collapse:collapse;margin:1em 0;font-size:13px}"
        "td,th{border:1px solid #bbb;padding:5px;text-align:left}</style>"
        f"<h1>IBD 저장 결과</h1><nav>{link_html}</nav>"
        + "".join(markup for _, markup in tables)
        + gallery
        + f"<pre>{html.escape(markdown)}</pre></html>"
    )
    return summary


def verify_export(directory):
    root = Path(directory).resolve()
    catalog = read_json(root / "export.json")
    signed = {k: v for k, v in catalog.items() if k != "checksum"}
    if catalog.get("version") != VERSION or catalog.get("checksum") != content_hash(signed):
        raise ValueError("export catalog checksum/version mismatch")
    for relative, sha in catalog["files"].items():
        checked_file(safe_file(root, relative), sha)
    value = open_result(root)
    rows = verify_candidates(
        root / "candidates.parquet", root / "candidates.csv", root / "candidate_schema.json"
    )
    if rows != value["result"]["candidate_count"] or rows != catalog["candidate_count"]:
        raise ValueError("export candidate count mismatch")
    for name, pattern in (
        ("report.md", r"\]\(([^)]+)\)"),
        ("report.html", r'(?:href|src)="([^"]+)"'),
    ):
        for relative in re.findall(pattern, (root / name).read_text()):
            safe_file(root, relative)
    return {
        "status": "pass",
        "candidate_count": rows,
        "files_verified": len(catalog["files"]),
        "config_hash": value["result"]["config_hash"],
        "csv_comparison": "all rows, all flat fields, exact typed equality",
        "notices": value["notices"],
    }


def export_result(source, destination):
    source, target = Path(source).resolve(), Path(destination).resolve()
    if target.exists() or target.is_relative_to(source) or source.is_relative_to(target):
        raise ValueError("export requires a new directory outside the source result")
    value = open_result(source)
    index = read_json(source / "index.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=".ibd-export-", dir=target.parent))
    try:
        # Copy only the sealed result, even when re-exporting a bundle. Never copy external data.
        for relative in ["index.json", *index["files"]]:
            src = safe_file(source, relative)
            dst = temporary / relative
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
        open_result(temporary)  # rejects corruption or a source change during copying
        rows = write_candidates(
            temporary / "candidates.parquet",
            temporary / "candidates.csv",
            temporary / "candidate_schema.json",
        )
        provenance = {
            "reporting_version": VERSION,
            "reporting_code": {p.name: sha256_file(p) for p in Path(__file__).parent.glob("*.py")},
            "source_result": str(source),
            "source_index_sha256": sha256_file(source / "index.json"),
            "execution_id": value["background"]["provenance"]["run_execution_id"],
            "analysis_code_revision": value["result"]["code_revision"],
            "algorithm_versions": value["result"]["algorithm_versions"],
            "calibration_artifacts": value["result"]["calibration_artifacts"],
            "calibration_files": [],
            "source_metadata": "manifest.json includes source SHA/tree/cycle/entry ranges and GTIs",
        }
        for ref in value["result"]["calibration_artifacts"]:
            path = Path(ref["path"])
            if not path.is_absolute():
                path = Path(value["spec"]["calibration_base"]) / path
            entry = {"reference": ref, "copied_path": None, "status": "unavailable"}
            if path.is_file() and sha256_file(path) == ref["sha256"]:
                dst = temporary / "calibrations" / (ref["sha256"] + path.suffix)
                dst.parent.mkdir(exist_ok=True)
                shutil.copyfile(path, dst)
                checked_file(dst, ref["sha256"])
                entry.update(copied_path=str(dst.relative_to(temporary)), status="available")
            provenance["calibration_files"].append(entry)
        write_json(temporary / "provenance.json", provenance)
        plots = make_plots(temporary, value)
        report(temporary, value, plots, provenance)
        catalog = {
            "version": VERSION,
            "candidate_count": rows,
            "files": {
                str(p.relative_to(temporary)): sha256_file(p)
                for p in sorted(temporary.rglob("*"))
                if p.is_file()
            },
        }
        catalog["checksum"] = content_hash(catalog)
        write_json(temporary / "export.json", catalog)
        verification = verify_export(temporary)
        # Recheck destination immediately before publication; never overwrite an existing result.
        if target.exists():
            raise ValueError("export destination appeared during writing")
        os.rename(temporary, target)
        return {**verification, "directory": str(target), "report": str(target / "report.html")}
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
