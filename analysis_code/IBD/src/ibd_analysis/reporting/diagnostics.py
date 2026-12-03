"""Bounded, reproducible plot data from completed results, prepared outside Qt.

These are presentations of saved selections. In particular, a global off-time
normalization is not a measurement of bin-dependent acceptance or IBD purity.
"""

from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from .control_diagnostics import build_control_catalog

VERSION = "ibd-diagnostic-plots-5"
BINS = 80
ADC_2D_RANGE = (0.0, 100000.0)


def histogram(values, edges):
    values = np.asarray(values, dtype=float)
    finite = np.isfinite(values)
    counts = np.histogram(values[finite], edges)[0]
    return counts, int((~finite).sum()), int(finite.sum() - counts.sum())


def build_plot_catalog(directory, value):
    """Call after open_result has verified the sealed bundle. Never edit it."""
    root = Path(directory)
    result, bg, manifest = value["result"], value["background"], value["manifest"]
    config = result["config"]
    dt_edges = np.linspace(config["dt_min_ns"] / 1000, config["dt_max_ns"] / 1000, BINS + 1)
    edges = {
        role: np.linspace(config[role]["low"], config[role]["high"], BINS + 1)
        for role in ("prompt", "delayed")
    }
    pd_edges = {
        role: np.linspace(*ADC_2D_RANGE, BINS + 1)
        if config[role]["unit"] == "ADC_sample"
        else edges[role]
        for role in ("prompt", "delayed")
    }
    counts = {key: np.zeros(BINS, dtype=np.int64) for key in ("prompt", "delayed", "dt")}
    missing = {key: 0 for key in counts}
    outside = dict(missing)
    maps = {key: np.zeros((BINS, BINS), dtype=np.int64) for key in ("pd", "dt_delayed")}
    map_missing = dict.fromkeys(maps, 0)
    map_outside = dict.fromkeys(maps, 0)
    columns = ["dt_ns", "prompt_energy", "delayed_energy", "selection_state"]
    accepted_count = 0
    for batch in pq.ParquetFile(root / "candidates.parquet").iter_batches(
        batch_size=65536, columns=columns, use_threads=False
    ):
        selected = np.asarray(batch.column("selection_state")) == "accepted"
        accepted_count += int(selected.sum())
        arrays = {"dt": batch.column("dt_ns").to_numpy()[selected] / 1000}
        for role in ("prompt", "delayed"):
            energy = batch.column(f"{role}_energy")
            units = np.asarray(energy.field("unit"))[selected]
            if np.any(units != config[role]["unit"]):
                raise ValueError("plot energy units differ from the saved selection")
            arrays[role] = energy.field("value").to_numpy(zero_copy_only=False)[selected]
        for key, data in arrays.items():
            hist, invalid, clipped = histogram(data, dt_edges if key == "dt" else edges[key])
            counts[key] += hist
            missing[key] += invalid
            outside[key] += clipped
        for key, x, y, xe, ye in (
            ("pd", arrays["prompt"], arrays["delayed"], pd_edges["prompt"], pd_edges["delayed"]),
            ("dt_delayed", arrays["dt"], arrays["delayed"], dt_edges, edges["delayed"]),
        ):
            finite = np.isfinite(x) & np.isfinite(y)
            hist = np.histogram2d(x[finite], y[finite], bins=(xe, ye))[0].astype(np.int64)
            maps[key] += hist
            map_missing[key] += int((~finite).sum())
            map_outside[key] += int(finite.sum() - hist.sum())

    # Only use files explicitly sealed in the input index, never unlisted glob matches.
    from ibd_analysis.jobs.storage import read_json

    index = read_json(root / "index.json")
    control_data = build_control_catalog(
        root, value, index, dt_edges, edges, np.linspace(*ADC_2D_RANGE, BINS + 1)
    )
    controls = {name: np.asarray(h) for name, h in control_data["controls"].items()}

    summary = next((b for b in result["backgrounds"] if b["control"] == "off_time"), {})
    shifts = [name for name in bg["opportunity_order"] if name.startswith("shift_")]
    complete_controls = control_data["complete_controls"]
    off = sum((controls[name] for name in shifts if name in controls), np.zeros(BINS))
    if complete_controls:
        if int(controls["forward"].sum()) != summary.get("on_count"):
            raise ValueError("forward plot count differs from background summary")
        if int(off.sum()) != summary.get("off_count"):
            raise ValueError("off-time plot count differs from background summary")

    files = {f["file_id"]: f["part"] for f in manifest["files"]}
    parts = {s["segment_id"]: files[s["file_id"]] for s in manifest["segments"]}
    blocks = [dict(b, part=parts[b["segment_id"]]) for b in bg["blocks"]]
    # Aggregate by a factor in the GUI, never rescan or thin events on its thread.
    from .pulse import aggregate_pulses

    pulse = aggregate_pulses(root) if config.get("waveform") else {}
    return {
        "pulse": pulse,
        "version": VERSION,
        "source_directory": str(root.resolve()),
        "dataset_id": manifest["dataset_id"],
        "result_kind": result["result_kind"],
        "result_status": result["status"],
        "config_hash": result["config_hash"],
        "manifest_hash": result["manifest_hash"],
        "parts": sorted(files.values()),
        "candidate_count": result["candidate_count"],
        "accepted_count": accepted_count,
        "config": config,
        "dt_edges": dt_edges.tolist(),
        "observable_edges": {k: v.tolist() for k, v in edges.items()},
        "pd_edges": {k: v.tolist() for k, v in pd_edges.items()},
        "counts": {k: v.tolist() for k, v in counts.items()},
        "missing": missing,
        "outside": outside,
        "maps": {k: v.tolist() for k, v in maps.items()},
        "map_missing": map_missing,
        "map_outside": map_outside,
        "controls": {k: v.tolist() for k, v in controls.items()},
        "off_counts": off.tolist(),
        "complete_controls": complete_controls,
        "control_spectra": control_data["control_spectra"],
        "multiplicity_dt": control_data["multiplicity_dt"],
        "time_only_adc": control_data["time_only_adc"],
        "background_summary": summary,
        "shift_normalizations": bg["shift_normalizations"],
        "blocks": blocks,
        "cutflow": result["cutflow"],
    }


# The prose is deliberately separate from rendering so the GUI and exported data
# carry the same interpretation. No default capture-time fit or significance.
GUIDES = {
    "dt": (
        "01 · 시간차 Δt 분포",
        "첫 번째 사건(prompt) 뒤 두 번째 사건(delayed)이 얼마나 늦게 발생했는지 봅니다.",
        "가로축은 두 사건의 시간차, 세로축은 구간별 후보 쌍 수입니다. "
        "선택된 시간창 안의 분포이며, 짧은 시간에 몰린다고 IBD로 확정되지는 않습니다. "
        "빠른 중성자와 기록 손실도 모양에 영향을 줍니다. 포획시간 fit은 적용하지 않습니다.",
    ),
    "prompt": (
        "02 · Prompt 스펙트럼",
        "후보 쌍의 첫 번째 사건이 남긴 전하 또는 교정된 에너지 분포입니다.",
        "IBD에서는 양전자가 prompt를 만듭니다. 여기에는 배경도 섞여 있습니다. "
        "선택창 경계에서 잘린 모양과 좁은 구조를 살펴보세요. 한 쌍당 한 번 집계하며 "
        "고유한 단일 사건 수와는 다를 수 있습니다. ADC_sample은 MeV가 아닙니다.",
    ),
    "delayed": (
        "03 · Delayed 스펙트럼",
        "후보 쌍의 두 번째 사건이 남긴 전하 또는 교정된 에너지 분포입니다.",
        "중성자 포획 응답과 비교할 분포입니다. Gd 포획 감마선 일부가 검출기 밖으로 "
        "빠져나가면 낮은 에너지에도 나타납니다. 8 MeV 피크를 임의로 가정하지 않으며, "
        "현재 선택창과 중성자선원 교정 자료를 함께 확인해야 합니다.",
    ),
    "pd": (
        "04 · Prompt–Delayed 2차원 분포",
        "첫 번째와 두 번째 사건의 크기가 함께 어떻게 분포하는지 봅니다.",
        "색은 작은 사각형 안의 후보 수입니다. 띠·군집·선택창 경계를 확인할 수 있습니다. "
        "이 그림은 모든 선택을 통과한 후보만 포함하므로 선택 밖의 배경이나 효율을 "
        "보여주지 않습니다. 색의 로그 표시에서도 빈 칸의 실제 수는 0입니다.",
    ),
    "dt_delayed": (
        "05 · 시간차–Delayed 2차원 분포",
        "시간차에 따라 두 번째 사건의 크기가 달라지는지 확인합니다.",
        "특정 시간차에 생기는 띠나 큰 신호 뒤의 구조를 살펴보세요. "
        "물리적 포획, 후속 펄스, 트리거 회복을 구분하려면 파형과 교정 측정이 필요합니다.",
    ),
    "accidental": (
        "06 · 우연배경 비교·차이 (탐색)",
        "실제 시간 순서의 후보와 시간 이동으로 만든 우연배경 추정치를 비교합니다.",
        "위: 같은 block 경계를 적용한 forward와 α×off-time. 아래: 두 값의 차이입니다. "
        "음수도 그대로 표시합니다. 저장된 전체 정규화 α를 각 bin에 동일 적용한 "
        "탐색 그림이며, bin별 수용률·공분산·계통오차는 미검증입니다. "
        "오차막대나 검출 유의도는 만들지 않습니다. 남은 성분도 순수 IBD가 아닙니다. "
        "이 forward는 원래 후보표와 경계에서 조금 다를 수 있습니다.",
    ),
    "controls": (
        "07 · 배경 대조 표본의 시간차",
        "역방향·시간 이동·관측 뮤온 관련 표본의 시간차 모양을 비교합니다.",
        "각 표본의 원시 쌍 수이며 노출이나 면적을 맞추지 않았습니다. "
        "서로 다른 조건이므로 높이의 차이를 배경 기여율로 읽으면 안 됩니다. "
        "reverse도 양의 표시 시간차를 사용하고, 뮤온 표본은 일부 veto 조건을 풉니다.",
    ),
    "stability": (
        "08 · 시간에 따른 후보·배경 변화",
        "측정 도중 후보와 우연배경 추정치가 안정적인지 확인합니다.",
        "block별 쌍 수를 그 block의 경과시간으로 나눈 관측률입니다. "
        "DAQ live time이나 검출 효율로 보정한 중성미자율이 아닙니다. "
        "원자로 ON/OFF 상태는 이 그림에서 추정하지 않습니다. "
        "part별 독립 시간축이며 경계를 선으로 연결하지 않습니다. "
        "배경은 저장된 전체 α를 사용한 탐색 추정치입니다.",
    ),
    "veto": (
        "09 · Veto 신호 비율·기록률",
        "ch2, ch3와 OR 태그가 갑자기 늘거나 줄어드는 구간을 찾습니다.",
        "위는 관측 record 중 신호 비율, 아래는 경과시간당 기록 수입니다. "
        "OR는 두 채널 중 하나 이상에 신호가 있다는 뜻이며 두 수의 단순 합이 아닙니다. "
        "관측된 기록 안의 veto 신호만 집계합니다. 따라서 이 비율은 뮤온 검출 효율이 "
        "아니며, 증가는 잡음·환경 변화도 확인해야 합니다.",
    ),
    "cutflow": (
        "10 · 선택 조건별 통과·제외 수",
        "어떤 조건에서 사건과 후보가 많이 제외되는지 확인합니다.",
        "records는 단일 사건의 병렬 점검, pairs는 후보 쌍의 순차 선택입니다. "
        "둘의 분모가 다르며 통과 비율을 IBD 검출 효율로 읽으면 안 됩니다. "
        "판단할 수 없는 unknown도 제외된 사건과 구분해서 표시합니다.",
    ),
    "shifts": (
        "11 · 시간 이동값별 배경 추정",
        "우연배경 추정이 선택한 시간 이동값에 얼마나 민감한지 확인합니다.",
        "각 이동값에 저장된 개별 α를 적용합니다. 위는 배경 추정 수, 아래는 "
        "forward에서 뺀 차이입니다. 서로 같은 사건을 재사용하므로 독립 측정들이 "
        "아닙니다. 값이 비슷해도 배경 모형의 정확성을 입증하지는 않습니다.",
    ),
    "accidental_prompt": (
        "12 · Prompt 우연배경 스펙트럼·차이",
        "첫 번째 사건의 스펙트럼에서 우연배경이 어느 구간에 분포하는지 봅니다.",
        "같은 block 경계를 적용한 forward와 α×off-time을 비교하고 차이를 표시합니다. "
        "전하·에너지 단위는 저장된 설정을 따릅니다. 전체 α를 모든 bin에 적용한 "
        "탐색 비교이며, 남은 분포는 순수 IBD가 아닙니다. "
        "bin별 수용률·공분산·계통오차는 미검증이며 음수도 보존합니다.",
    ),
    "accidental_delayed": (
        "13 · Delayed 우연배경 스펙트럼·차이",
        "두 번째 사건의 스펙트럼에서 우연배경을 뺀 뒤 남는 구조를 봅니다.",
        "같은 block 경계의 forward와 α×off-time을 사용합니다. "
        "선택창 안의 차이이므로 포획 효율이나 중성자 포획 피크를 확정하지 않습니다. "
        "전체 α를 bin마다 동일 적용하며 bin별 오차막대나 fit은 제공하지 않습니다.",
    ),
    "shift_prompt_shape": (
        "14 · 시간 이동값별 Prompt 모양",
        "우연배경의 prompt 스펙트럼 모양이 시간 이동값에 따라 달라지는지 봅니다.",
        "각 이동값의 통과 표본을 따로 전체 합 1로 정규화합니다. "
        "총 배경량 비교는 11번, 스펙트럼 모양 비교는 이 그림을 사용하세요. "
        "사건을 공유하므로 독립 표본이 아니며, 모양의 일치가 모형 검증을 뜻하지 않습니다. "
        "표본이 0개인 이동값은 정규화할 수 없어 제외하고 저장 자료에 기록합니다.",
    ),
    "multiplicity_dt": (
        "15 · 다중·공유사건 조건 전후 시간차",
        "다중사건·공유사건 조건이 어떤 시간차의 쌍을 제외했는지 확인합니다.",
        "block-matched forward에서 다른 모든 조건을 통과한 쌍을 분모로 사용합니다. "
        "조건 전 = 최종 통과 + 다중/공유 조건에서 제외된 쌍입니다. "
        "두 조건을 함께 비교하며 제외 비율은 IBD 검출 효율이 아닙니다. "
        "이미 저장된 실패 사유를 집계하므로 새 cut으로 분석한 결과가 아닙니다.",
    ),
    "pd_time_only": (
        "16 · 시간 조건만 적용한 ADC 2차원 분포",
        "전하·품질·veto·고립 조건을 적용하기 전, 시간창 안의 모든 쌍을 봅니다.",
        "같은 segment에서 저장된 Δt 창을 만족하는 모든 ordered pair를 사용합니다. "
        "prompt/delayed 전하창, main 품질, 교정, veto, 관측 context, 다중·공유사건 컷을 "
        "적용하지 않습니다. 설정된 전하 관측량(native 합 또는 파형 기하평균)을 "
        "ADC_sample로 표시하며, "
        "x·y축은 0–100,000, 색상축은 기본 로그입니다. 전하값 누락과 표시 범위 밖 쌍은 "
        "따로 집계합니다. 같은 사건이 여러 쌍에 사용될 수 있으며 IBD 확정 후보 수가 아닙니다.",
    ),
    "pd_before_score": (
        "17 · L 컷 전 Prompt–Delayed 전하 분포",
        "최종 2D의 낮은 전하 경계가 경험적 선원 점수 컷에서 생기는지 확인합니다.",
        "같은 시간·품질·전하·veto 및 다중 조건에서 delayed L 컷만 제거합니다. "
        "gamma PSD 조건은 유지합니다. 고립 조건은 각 선택에서 다시 계산하며 "
        "차이는 순수 중성자/IBD 효율이 아닙니다.",
    ),
    "reactor": (
        "원자로 ON/OFF 비교 · 추가 자료 필요",
        "운전 여부에 따라 후보 에너지 분포와 관측률이 달라지는지 비교하는 그림입니다.",
        "동일 설정의 ON/OFF 데이터, 원자로 운전 로그, 노출 및 배경 변화 검증이 필요합니다. "
        "현재 결과 묶음에는 비교에 필요한 자료가 연결되어 있지 않습니다.",
    ),
    "psd": (
        "PSD–전하 분포",
        "펄스 모양으로 전자성 신호와 양성자 반동 등 배경을 구분할 수 있는지 보는 그림입니다.",
        "파형 프로필에서는 PSD = mean(1 − Q40/Q220), charge는 두 채널 Q220의 기하평균입니다. "
        "main 품질을 통과한 단일 사건이며 역할·veto·L 컷 전 분포입니다. "
        "기존 scalar-only 프로필의 ShortCharge alias에서는 PSD를 계산하지 않습니다.",
    ),
}
