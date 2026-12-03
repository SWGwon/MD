"""Validated cut editing with explicit units and immutable result comparison."""

from decimal import Decimal, InvalidOperation

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ibd_analysis.contracts import AnalysisConfig, validate_config_for_manifest

from .widgets import label, readonly_text


def microseconds(ns):
    return str(Decimal(ns) / 1000)


def nanoseconds(text):
    value = Decimal(text) * 1000
    if not value.is_finite() or value != value.to_integral_value():
        raise ValueError("시간창은 정수 ns로 표현 가능해야 합니다 (μs 소수 셋째 자리).")
    return int(value)


class ProfileEditor(QWidget):
    units = ("ADC_sample", "nominal_NPE", "calibrated_NPE", "calibrated_MeV")

    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self._loading = False
        layout = QVBoxLayout(self)
        self.fixed = label()
        layout.addWidget(self.fixed)
        self.capability = label()
        layout.addWidget(self.capability)
        group = QGroupBox("편집 중 cut · 하한 ≤ 값 < 상한")
        form = QFormLayout(group)
        self.fields = {}
        self.name = QLineEdit()
        self.name.setObjectName("profile_name")
        form.addRow("Profile 이름", self.name)
        self.unit = QComboBox()
        self.unit.addItems(self.units)
        form.addRow("Prompt / delayed / multiplicity 단위", self.unit)
        self.unit_note = label(
            "단위를 바꾸면 각 cut 값을 그 단위로 입력하세요. 자동 환산하지 않습니다."
        )
        form.addRow(self.unit_note)
        for key, title in (
            ("prompt_low", "Prompt 하한 · 이상 (≥)"),
            ("prompt_high", "Prompt 상한 · 미만 (<)"),
            ("delayed_low", "Delayed 하한 · 이상 (≥)"),
            ("delayed_high", "Delayed 상한 · 미만 (<)"),
            ("mult_low", "Multiplicity main-like 하한 · 이상 (≥)"),
            ("mult_high", "Multiplicity main-like 상한 · 미만 (<)"),
            ("dt_min", "Δt 하한 [μs] · 이상 (≥)"),
            ("dt_max", "Δt 상한 [μs] · 미만 (<)"),
            ("ch2", "ch2 peak threshold ≥ [ADC]"),
            ("ch3", "ch3 peak threshold ≥ [ADC]"),
            ("pre", "Observed muon pre [μs]"),
            ("post", "Observed muon post [μs]"),
            ("before", "Multiplicity before prompt [μs]"),
            ("after", "Multiplicity after delayed [μs]"),
            ("main0", "Main ch0 minimum height [ADC] · 빈칸=비활성"),
            ("main1", "Main ch1 minimum height [ADC] · 빈칸=비활성"),
            ("timing", "Main peak difference 최대 [ns] · 빈칸=비활성"),
        ):
            field = QLineEdit()
            field.setObjectName(key)
            self.fields[key] = field
            form.addRow(title, field)
            field.textChanged.connect(self._edited)
        self.rail = QCheckBox("main ADC rail proxy 제외 (파형 plateau 확인과 구분)")
        form.addRow(self.rail)
        self.psd = QCheckBox("PSD 상태 · 전체 JSON에서 선원 기준 편집")
        self.psd.setEnabled(False)
        form.addRow(self.psd)
        self.basis = label()
        form.addRow("Threshold / 교정 근거", self.basis)
        layout.addWidget(group)
        self.validation = label()
        layout.addWidget(self.validation)
        self.reset = QPushButton("결과 설정으로 되돌리기")
        self.reset.clicked.connect(lambda: self.restore(self.controller.snapshot.result.config))
        layout.addWidget(self.reset)
        layout.addWidget(
            label(
                "전체 profile JSON · quality / multiplicity / calibration 참조 / legacy mode도 "
                "동일 계약으로 검증합니다. 교정 artifact의 실제 검증은 backend가 담당합니다."
            )
        )
        self.json_editor = QPlainTextEdit()
        self.json_editor.setMinimumHeight(230)
        self.apply_json = QPushButton("JSON 검증 후 편집에 적용")
        self.apply_json.clicked.connect(self._apply_json)
        self.json_editor.textChanged.connect(self._json_edited)
        layout.addWidget(self.json_editor)
        layout.addWidget(self.apply_json)
        comparison = QHBoxLayout()
        self.result_config = readonly_text(
            self.controller.snapshot.result.config.model_dump_json(indent=2)
        )
        self.result_config.setMinimumHeight(160)
        box = QGroupBox("현재 표시 결과의 설정 · 읽기 전용")
        box_layout = QVBoxLayout(box)
        box_layout.addWidget(self.result_config)
        comparison.addWidget(box)
        layout.addLayout(comparison)
        self.name.textChanged.connect(self._edited)
        self.unit.currentIndexChanged.connect(self._edited)
        self.rail.toggled.connect(self._edited)
        controller.draft_changed.connect(self._status)
        self.populate()

    def restore(self, config):
        self.controller.set_draft(config)
        self.populate()

    def populate(self):
        self._loading = True
        try:
            config = self.controller.draft
            self.name.setText(config.profile_name)
            self.psd.setChecked(config.psd_enabled)
            self.psd.setText(
                f"파형 PSD 사용 · prompt={config.psd.prompt_role}, "
                f"delayed={config.psd.delayed_role}"
                if config.psd
                else "PSD 선택 없음 · native scalar alias에서 PSD를 계산하지 않음"
            )
            self.unit.setCurrentText(config.prompt.unit)
            self.fixed.setText(
                f"main ch0/1 · veto ch2 OR ch3 · {config.veto.mode} · {config.purpose}\n"
                "기본 recorded_peak_or: 기록창 전체 peak, main ±100 ns 필수 조건 없음. "
                "unknown은 제외 · observed_muon_tags · 모든 record에서 main cut 전에 tag 생성\n"
                f"pair: {config.final_selection} / {config.pair_generation} · "
                f"multiplicity: {config.multiplicity.population}, "
                f"extra ≤ {config.multiplicity.max_extra_events}, "
                f"shared={config.multiplicity.shared_event_policy}"
            )
            caps = self.controller.snapshot.manifest.capabilities
            self.capability.setText(
                f"MeV 교정: {caps.mev_calibration.status} · {caps.mev_calibration.reason}\n"
                "ADC_sample = signed peak-gate 전하 · nominal_NPE = 명목 가정 · "
                "calibrated_NPE / calibrated_MeV = 검증된 교정 참조 필요"
            )
            for i, unit in enumerate(self.units):
                data = config.model_dump(mode="json")
                for key in ("prompt", "delayed"):
                    data[key]["unit"] = unit
                if data["multiplicity"]["main_like_window"]:
                    data["multiplicity"]["main_like_window"]["unit"] = unit
                reason = ""
                try:
                    candidate = AnalysisConfig.model_validate(data)
                    validate_config_for_manifest(candidate, self.controller.snapshot.manifest)
                except ValueError as exc:
                    reason = str(exc)
                item = self.unit.model().item(i)
                item.setEnabled(not reason)
                item.setToolTip(reason or "명시된 단위로 cut 값을 입력")
            for prefix in ("prompt", "delayed"):
                for bound in ("low", "high"):
                    self.fields[f"{prefix}_{bound}"].setText(
                        str(getattr(getattr(config, prefix), bound))
                    )
            mult = config.multiplicity
            for bound in ("low", "high"):
                field = self.fields[f"mult_{bound}"]
                field.setEnabled(mult.main_like_window is not None)
                field.setText(
                    str(getattr(mult.main_like_window, bound)) if mult.main_like_window else ""
                )
            values = {
                "dt_min": config.dt_min_ns,
                "dt_max": config.dt_max_ns,
                "pre": config.veto.pre_ns,
                "post": config.veto.post_ns,
                "before": mult.before_prompt_ns,
                "after": mult.after_delayed_ns,
            }
            for key, value in values.items():
                self.fields[key].setText(microseconds(value))
            self.fields["ch2"].setText(str(config.veto.ch2_threshold_adc))
            self.fields["ch3"].setText(str(config.veto.ch3_threshold_adc))
            for ch in (0, 1):
                heights = config.quality.main_min_height_adc
                self.fields[f"main{ch}"].setText(str(heights[ch]) if heights else "")
            timing = config.quality.max_main_peak_difference_ns
            self.fields["timing"].setText(str(timing) if timing is not None else "")
            self.rail.setChecked(config.quality.reject_main_rail_proxy)
            references = "\n".join(
                f"{c.calibration_id}: {c.input_unit} → {c.output_unit} / {c.status}\n"
                f"{c.artifact_path} · SHA256 {c.artifact_sha256}\n{c.evidence}"
                for c in config.calibrations
            )
            self.basis.setText(
                config.veto.threshold_basis + "\n" + (references or "교정 참조 없음")
            )
            self.json_editor.setPlainText(config.model_dump_json(indent=2))
        finally:
            self._loading = False
        self._status()

    def _status(self):
        self.validation.setText(
            f"입력 오류 · {self.controller.draft_error}"
            if self.controller.draft_error
            else (
                "유효한 편집 설정 · 표시 결과와 다름 (재실행 전)"
                if self.controller.dirty
                else "유효한 설정 · 표시 결과의 설정과 일치"
            )
        )

    def _edited(self, *_):
        if self._loading:
            return
        try:
            data = self.controller.draft.model_dump(mode="json")
            data["profile_name"] = self.name.text()
            for prefix in ("prompt", "delayed"):
                data[prefix].update(
                    unit=self.unit.currentText(),
                    low=float(self.fields[f"{prefix}_low"].text()),
                    high=float(self.fields[f"{prefix}_high"].text()),
                )
            mult = data["multiplicity"]
            if mult["main_like_window"]:
                mult["main_like_window"].update(
                    unit=self.unit.currentText(),
                    low=float(self.fields["mult_low"].text()),
                    high=float(self.fields["mult_high"].text()),
                )
            data["dt_min_ns"] = nanoseconds(self.fields["dt_min"].text())
            data["dt_max_ns"] = nanoseconds(self.fields["dt_max"].text())
            for ch in (2, 3):
                data["veto"][f"ch{ch}_threshold_adc"] = float(self.fields[f"ch{ch}"].text())
            data["veto"]["pre_ns"] = nanoseconds(self.fields["pre"].text())
            data["veto"]["post_ns"] = nanoseconds(self.fields["post"].text())
            mult["before_prompt_ns"] = nanoseconds(self.fields["before"].text())
            mult["after_delayed_ns"] = nanoseconds(self.fields["after"].text())
            main_heights = [self.fields[f"main{ch}"].text().strip() for ch in (0, 1)]
            if any(main_heights) and not all(main_heights):
                raise ValueError("main height cut은 ch0/1 두 값을 함께 입력하세요.")
            data["quality"]["main_min_height_adc"] = (
                [float(v) for v in main_heights] if all(main_heights) else None
            )
            timing = self.fields["timing"].text().strip()
            data["quality"]["max_main_peak_difference_ns"] = float(timing) if timing else None
            data["quality"]["reject_main_rail_proxy"] = self.rail.isChecked()
            self.controller.set_draft(AnalysisConfig.model_validate(data))
            self._loading = True
            self.json_editor.setPlainText(self.controller.draft.model_dump_json(indent=2))
        except (ValueError, InvalidOperation) as exc:
            self.controller.invalidate_draft(str(exc))
        finally:
            self._loading = False

    def _json_edited(self):
        if not self._loading:
            self.controller.invalidate_draft("JSON 편집 내용은 ‘검증 후 적용’을 눌러야 반영됩니다.")

    def _apply_json(self):
        try:
            self.controller.set_draft(AnalysisConfig.from_json(self.json_editor.toPlainText()))
            self.populate()
        except ValueError as exc:
            self.controller.invalidate_draft(str(exc))
