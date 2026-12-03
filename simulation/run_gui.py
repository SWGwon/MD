#!/usr/bin/env python3
"""Tk desktop wrapper for the RAT macro runner and detector 3D viewer."""

from __future__ import annotations

import argparse
import json
import os
import queue
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping, Sequence

import tkinter as tk
from tkinter import filedialog, messagebox, ttk


SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
RUNNER = SCRIPT_DIR / "run.sh"
VIEWER_RUNNER = SCRIPT_DIR / "view_geometry.sh"
VIEW_MACRO = SCRIPT_DIR / "macros" / "view_geometry.mac"
VIEWER_IDLE_STATUS = "3D 뷰어 닫힘 · MD geometry: x=장축, z=상하"
DEFAULT_MACRO = SCRIPT_DIR / "macros" / "sources" / "cs137_top_surface.mac"
DEFAULT_INPUTS = (
    SCRIPT_DIR / "macros" / "md_detector.mac",
    SCRIPT_DIR / "ratdb" / "MD",
)
RESULTS_DIR = PROJECT_ROOT / "results" / "simulation"
CONFIG_HOME = Path(
    os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))
).expanduser()
CONFIG_PATH = CONFIG_HOME / "md-ratpac" / "simulation-gui.json"
CONFIG_SCHEMA_VERSION = 1
ACTIVE_BEAM_ON = re.compile(r"^/run/beamOn(?:\s|$)")


@dataclass(frozen=True)
class SimulationRequest:
    macro: Path
    events: int
    jobs: int
    seed: int
    validation: str
    workdir: Path
    output: Path | None
    inputs: tuple[Path, ...]
    force: bool
    keep_parts: bool
    auto_setup: bool


def default_settings() -> dict[str, Any]:
    cpu_count = os.cpu_count() or 1
    return {
        "macro": str(DEFAULT_MACRO),
        "events": "10000",
        "jobs": str(max(1, min(cpu_count, 8))),
        "seed": "12345",
        "validation": "outntuple",
        "workdir": str(PROJECT_ROOT),
        "output": "",
        "inputs": [str(path) for path in DEFAULT_INPUTS],
        "force": False,
        "keep_parts": False,
        "auto_setup": True,
    }


def load_settings(path: Path = CONFIG_PATH) -> tuple[dict[str, Any], str | None]:
    settings = default_settings()
    if not path.exists():
        return settings, None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return settings, f"설정 파일을 읽지 못해 기본값을 사용합니다: {exc}"
    if not isinstance(data, dict) or data.get("schema_version") != CONFIG_SCHEMA_VERSION:
        return settings, "지원하지 않는 GUI 설정 파일이라 기본값을 사용합니다."

    for key in ("macro", "events", "jobs", "seed", "validation", "workdir"):
        value = data.get(key)
        if isinstance(value, (str, int)):
            settings[key] = str(value)
    inputs = data.get("inputs")
    if isinstance(inputs, list) and all(isinstance(item, str) for item in inputs):
        settings["inputs"] = inputs
    for key in ("keep_parts", "auto_setup"):
        value = data.get(key)
        if isinstance(value, bool):
            settings[key] = value

    # Destructive or collision-prone fields are intentionally session-only.
    settings["output"] = ""
    settings["force"] = False
    return settings, None


def save_settings(values: Mapping[str, Any], path: Path = CONFIG_PATH) -> None:
    payload = {
        "schema_version": CONFIG_SCHEMA_VERSION,
        "macro": str(values.get("macro", "")),
        "events": str(values.get("events", "")),
        "jobs": str(values.get("jobs", "")),
        "seed": str(values.get("seed", "")),
        "validation": str(values.get("validation", "root")),
        "workdir": str(values.get("workdir", "")),
        "inputs": [str(item) for item in values.get("inputs", [])],
        "keep_parts": bool(values.get("keep_parts", False)),
        "auto_setup": bool(values.get("auto_setup", True)),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    try:
        temporary.write_text(
            json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        os.replace(temporary, path)
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass


def resolve_path(value: Any, *, base: Path = PROJECT_ROOT) -> Path:
    path = Path(str(value).strip()).expanduser()
    if not path.is_absolute():
        path = base / path
    return path.resolve(strict=False)


def positive_integer(value: Any, label: str) -> int:
    text = str(value).strip()
    if not re.fullmatch(r"[1-9][0-9]*", text):
        raise ValueError(f"{label}은(는) 양의 정수여야 합니다.")
    return int(text)


def contains_active_beam_on(path: Path) -> bool:
    try:
        for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw_line.lstrip()
            if line.startswith("#"):
                continue
            if ACTIVE_BEAM_ON.match(line):
                return True
    except OSError as exc:
        raise ValueError(f"macro를 읽을 수 없습니다: {path}\n{exc}") from exc
    return False


def validated_request(values: Mapping[str, Any]) -> SimulationRequest:
    if not RUNNER.is_file() or not os.access(RUNNER, os.X_OK):
        raise ValueError(f"실행기를 찾을 수 없습니다: {RUNNER}")

    macro = resolve_path(values.get("macro", ""))
    if not macro.is_file() or not os.access(macro, os.R_OK):
        raise ValueError("읽을 수 있는 RAT macro 파일을 선택하세요.")
    if contains_active_beam_on(macro):
        raise ValueError(
            "선택한 macro에 활성 /run/beamOn이 있습니다. "
            "이벤트 수는 병렬 실행기가 worker별로 추가합니다."
        )

    events = positive_integer(values.get("events", ""), "이벤트 수")
    jobs = positive_integer(values.get("jobs", ""), "Worker 수")
    seed = positive_integer(values.get("seed", ""), "기본 seed")
    used_jobs = min(events, jobs)
    if seed + used_jobs - 1 > 2_147_483_646:
        raise ValueError("Worker seed가 지원되는 32-bit 범위를 넘습니다.")

    validation = str(values.get("validation", "root")).strip()
    if validation not in {"root", "outntuple"}:
        raise ValueError("검증 모드는 root 또는 outntuple이어야 합니다.")

    workdir = resolve_path(values.get("workdir", ""))
    if not workdir.is_dir():
        raise ValueError("존재하는 작업 디렉터리를 선택하세요.")

    output_text = str(values.get("output", "")).strip()
    output = resolve_path(output_text) if output_text else None
    if output is not None and output.suffix != ".root":
        raise ValueError("출력 파일 이름은 .root로 끝나야 합니다.")

    inputs: list[Path] = []
    seen: set[Path] = set()
    raw_inputs = values.get("inputs", [])
    if not isinstance(raw_inputs, Sequence) or isinstance(raw_inputs, (str, bytes)):
        raise ValueError("추가 입력 목록 형식이 올바르지 않습니다.")
    for raw_input in raw_inputs:
        path = resolve_path(raw_input)
        if not path.exists() or not (path.is_file() or path.is_dir()):
            raise ValueError(f"추가 입력이 존재하지 않습니다: {path}")
        if path not in seen:
            seen.add(path)
            inputs.append(path)
        if path.is_file() and path.suffix == ".mac" and contains_active_beam_on(path):
            raise ValueError(f"포함 macro에 활성 /run/beamOn이 있습니다: {path}")

    return SimulationRequest(
        macro=macro,
        events=events,
        jobs=jobs,
        seed=seed,
        validation=validation,
        workdir=workdir,
        output=output,
        inputs=tuple(inputs),
        force=bool(values.get("force", False)),
        keep_parts=bool(values.get("keep_parts", False)),
        auto_setup=bool(values.get("auto_setup", True)),
    )


def build_command(request: SimulationRequest) -> list[str]:
    command = [
        str(RUNNER),
        "--macro",
        str(request.macro),
        "--events",
        str(request.events),
        "--jobs",
        str(request.jobs),
        "--seed",
        str(request.seed),
        "--workdir",
        str(request.workdir),
        "--validation",
        request.validation,
    ]
    if request.output is not None:
        command.extend(("--output", str(request.output)))
    for path in request.inputs:
        command.extend(("--input", str(path)))
    if request.force:
        command.append("--force")
    if request.keep_parts:
        command.append("--keep-parts")
    if not request.auto_setup:
        command.append("--no-auto-setup")
    return command


def build_viewer_command(auto_setup: bool) -> list[str]:
    command = [str(VIEWER_RUNNER)]
    if not auto_setup:
        command.append("--no-auto-setup")
    return command


class SimulationGui(tk.Tk):
    def __init__(self, settings: Mapping[str, Any] | None = None):
        super().__init__()
        config_warning: str | None = None
        if settings is None:
            loaded, config_warning = load_settings()
            settings = loaded

        self.title("MD RAT-PAC 병렬 시뮬레이션")
        self.geometry("1120x820")
        self.minsize(920, 700)
        self.process: subprocess.Popen[str] | None = None
        self.viewer_process: subprocess.Popen[str] | None = None
        self.user_stopped = False
        self.viewer_user_stopped = False
        self.closing = False
        self.close_after_stop = False
        self.close_cancel_pids: set[int] = set()
        self.simulation_cleanup_pid: int | None = None
        self.viewer_cleanup_pid: int | None = None
        self.cancel_requested_pids: set[int] = set()
        self.cancel_done_pids: set[int] = set()
        self.messages: queue.Queue[tuple[Any, ...]] = queue.Queue()

        self.macro_var = tk.StringVar(value=str(settings.get("macro", DEFAULT_MACRO)))
        self.events_var = tk.StringVar(value=str(settings.get("events", "10000")))
        self.jobs_var = tk.StringVar(value=str(settings.get("jobs", "1")))
        self.seed_var = tk.StringVar(value=str(settings.get("seed", "12345")))
        self.validation_var = tk.StringVar(
            value=str(settings.get("validation", "outntuple"))
        )
        self.workdir_var = tk.StringVar(
            value=str(settings.get("workdir", PROJECT_ROOT))
        )
        self.output_var = tk.StringVar(value=str(settings.get("output", "")))
        self.force_var = tk.BooleanVar(value=bool(settings.get("force", False)))
        self.keep_parts_var = tk.BooleanVar(
            value=bool(settings.get("keep_parts", False))
        )
        self.auto_setup_var = tk.BooleanVar(
            value=bool(settings.get("auto_setup", True))
        )
        self.viewer_status_var = tk.StringVar(value=VIEWER_IDLE_STATUS)

        self._build_widgets(settings.get("inputs", DEFAULT_INPUTS))
        for variable in (
            self.macro_var,
            self.events_var,
            self.jobs_var,
            self.seed_var,
            self.validation_var,
            self.workdir_var,
            self.output_var,
            self.force_var,
            self.keep_parts_var,
            self.auto_setup_var,
        ):
            variable.trace_add("write", self._preview_changed)

        self.protocol("WM_DELETE_WINDOW", self.close_window)
        self.after(50, self._drain_messages)
        self.refresh_command_preview()
        if config_warning:
            self.append_log(f"경고: {config_warning}\n")

    def _build_widgets(self, inputs: Any) -> None:
        outer = ttk.Frame(self, padding=12)
        outer.pack(fill=tk.BOTH, expand=True)
        outer.columnconfigure(1, weight=1)
        outer.rowconfigure(7, weight=1)

        self._path_row(outer, 0, "RAT macro", self.macro_var, self.pick_macro)
        self._path_row(outer, 1, "작업 디렉터리", self.workdir_var, self.pick_workdir)
        self._path_row(
            outer,
            2,
            "출력 ROOT (비우면 자동)",
            self.output_var,
            self.pick_output,
        )

        run_options = ttk.LabelFrame(outer, text="실행 설정", padding=8)
        run_options.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(8, 4))
        for column in (1, 3, 5, 7):
            run_options.columnconfigure(column, weight=1)
        self._option(run_options, 0, 0, "이벤트 수", self.events_var)
        self._option(run_options, 0, 2, "Workers", self.jobs_var)
        self._option(run_options, 0, 4, "기본 seed", self.seed_var)
        ttk.Label(run_options, text="검증").grid(
            row=0, column=6, sticky="w", padx=(0, 4), pady=4
        )
        ttk.Combobox(
            run_options,
            textvariable=self.validation_var,
            values=("outntuple", "root"),
            state="readonly",
            width=13,
        ).grid(row=0, column=7, sticky="ew", pady=4)

        input_frame = ttk.LabelFrame(
            outer,
            text="추가 입력 (--input, manifest 및 변경 감지용)",
            padding=8,
        )
        input_frame.grid(row=4, column=0, columnspan=3, sticky="nsew", pady=4)
        input_frame.columnconfigure(0, weight=1)
        input_frame.rowconfigure(0, weight=1)
        self.input_list = tk.Listbox(input_frame, height=5, selectmode=tk.EXTENDED)
        self.input_list.grid(row=0, column=0, sticky="nsew")
        input_scroll = ttk.Scrollbar(
            input_frame, orient=tk.VERTICAL, command=self.input_list.yview
        )
        input_scroll.grid(row=0, column=1, sticky="ns")
        self.input_list.configure(yscrollcommand=input_scroll.set)
        input_buttons = ttk.Frame(input_frame)
        input_buttons.grid(row=0, column=2, sticky="ns", padx=(8, 0))
        ttk.Button(input_buttons, text="파일 추가", command=self.add_input_files).pack(
            fill=tk.X, pady=(0, 4)
        )
        ttk.Button(input_buttons, text="폴더 추가", command=self.add_input_directory).pack(
            fill=tk.X, pady=4
        )
        ttk.Button(input_buttons, text="선택 삭제", command=self.remove_inputs).pack(
            fill=tk.X, pady=4
        )
        ttk.Button(input_buttons, text="MD 기본값", command=self.reset_inputs).pack(
            fill=tk.X, pady=(4, 0)
        )
        if isinstance(inputs, Sequence) and not isinstance(inputs, (str, bytes)):
            for path in inputs:
                self._append_input(str(path))

        flags = ttk.Frame(outer)
        flags.grid(row=5, column=0, columnspan=3, sticky="ew", pady=(6, 4))
        ttk.Checkbutton(
            flags,
            text="필요하면 의존성 자동 설치/확인",
            variable=self.auto_setup_var,
        ).pack(side=tk.LEFT, padx=(0, 16))
        ttk.Checkbutton(
            flags, text="Worker ROOT 보존", variable=self.keep_parts_var
        ).pack(side=tk.LEFT, padx=(0, 16))
        ttk.Checkbutton(
            flags,
            text="기존 출력 강제 교체 (--force)",
            variable=self.force_var,
        ).pack(side=tk.LEFT)

        preview_frame = ttk.LabelFrame(outer, text="실행 명령 미리보기", padding=6)
        preview_frame.grid(row=6, column=0, columnspan=3, sticky="ew", pady=4)
        preview_frame.columnconfigure(0, weight=1)
        self.command_preview = tk.Text(
            preview_frame, height=3, wrap="word", background="#f4f4f4"
        )
        self.command_preview.grid(row=0, column=0, sticky="ew")
        self.command_preview.configure(state=tk.DISABLED)

        log_frame = ttk.LabelFrame(outer, text="실행 로그", padding=6)
        log_frame.grid(row=7, column=0, columnspan=3, sticky="nsew", pady=(4, 8))
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)
        self.log = tk.Text(log_frame, wrap="word", height=16)
        self.log.grid(row=0, column=0, sticky="nsew")
        log_scroll = ttk.Scrollbar(log_frame, orient=tk.VERTICAL, command=self.log.yview)
        log_scroll.grid(row=0, column=1, sticky="ns")
        self.log.configure(yscrollcommand=log_scroll.set)

        actions = ttk.Frame(outer)
        actions.grid(row=8, column=0, columnspan=3, sticky="ew")
        self.run_button = ttk.Button(
            actions, text="시뮬레이션 실행", command=self.run_simulation
        )
        self.run_button.pack(side=tk.LEFT, padx=(0, 8))
        self.stop_button = ttk.Button(
            actions, text="중단", command=self.stop_simulation, state=tk.DISABLED
        )
        self.stop_button.pack(side=tk.LEFT, padx=(0, 8))
        self.viewer_button = ttk.Button(
            actions, text="검출기 3D 보기", command=self.run_visualization
        )
        self.viewer_button.pack(side=tk.LEFT, padx=(0, 8))
        self.viewer_stop_button = ttk.Button(
            actions,
            text="3D 창 종료",
            command=self.stop_visualization,
            state=tk.DISABLED,
        )
        self.viewer_stop_button.pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(actions, text="명령 복사", command=self.copy_command).pack(
            side=tk.LEFT, padx=(0, 8)
        )
        ttk.Button(actions, text="결과 폴더 열기", command=self.open_results).pack(
            side=tk.LEFT, padx=(0, 8)
        )
        ttk.Button(actions, text="로그 지우기", command=self.clear_log).pack(
            side=tk.RIGHT
        )

        status_frame = ttk.Frame(outer)
        status_frame.grid(row=9, column=0, columnspan=3, sticky="ew", pady=(8, 0))
        status_frame.columnconfigure(1, weight=1)
        self.status_var = tk.StringVar(value="준비됨")
        ttk.Label(status_frame, textvariable=self.status_var).grid(
            row=0, column=0, sticky="w", padx=(0, 12)
        )
        self.progress = ttk.Progressbar(status_frame, mode="indeterminate")
        self.progress.grid(row=0, column=1, sticky="ew")
        ttk.Label(status_frame, textvariable=self.viewer_status_var).grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(4, 0)
        )

    def _path_row(
        self,
        parent: ttk.Frame,
        row: int,
        label: str,
        variable: tk.StringVar,
        command: Any,
    ) -> None:
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=4)
        ttk.Entry(parent, textvariable=variable).grid(
            row=row, column=1, sticky="ew", padx=(8, 8), pady=4
        )
        ttk.Button(parent, text="찾기", command=command).grid(
            row=row, column=2, sticky="ew", pady=4
        )

    @staticmethod
    def _option(
        parent: ttk.LabelFrame,
        row: int,
        column: int,
        label: str,
        variable: tk.StringVar,
    ) -> None:
        ttk.Label(parent, text=label).grid(
            row=row, column=column, sticky="w", padx=(0, 4), pady=4
        )
        ttk.Entry(parent, textvariable=variable, width=14).grid(
            row=row, column=column + 1, sticky="ew", padx=(0, 12), pady=4
        )

    def pick_macro(self) -> None:
        current = resolve_path(self.macro_var.get())
        initial = current.parent if current.parent.is_dir() else SCRIPT_DIR / "macros"
        path = filedialog.askopenfilename(
            title="RAT macro 선택",
            initialdir=str(initial),
            filetypes=(("RAT macro", "*.mac"), ("모든 파일", "*")),
        )
        if path:
            self.macro_var.set(path)

    def pick_workdir(self) -> None:
        path = filedialog.askdirectory(
            title="RAT 작업 디렉터리 선택",
            initialdir=self.workdir_var.get() or str(PROJECT_ROOT),
        )
        if path:
            self.workdir_var.set(path)

    def pick_output(self) -> None:
        path = filedialog.asksaveasfilename(
            title="출력 ROOT 파일 선택",
            initialdir=str(RESULTS_DIR if RESULTS_DIR.is_dir() else PROJECT_ROOT),
            defaultextension=".root",
            filetypes=(("ROOT 파일", "*.root"), ("모든 파일", "*")),
        )
        if path:
            self.output_var.set(path)

    def input_paths(self) -> list[str]:
        return [str(self.input_list.get(i)) for i in range(self.input_list.size())]

    def _append_input(self, path: str) -> None:
        if path and path not in self.input_paths():
            self.input_list.insert(tk.END, path)

    def add_input_files(self) -> None:
        paths = filedialog.askopenfilenames(
            title="추가 입력 파일 선택", initialdir=str(PROJECT_ROOT)
        )
        for path in paths:
            self._append_input(path)
        self.refresh_command_preview()

    def add_input_directory(self) -> None:
        path = filedialog.askdirectory(
            title="추가 입력 폴더 선택", initialdir=str(PROJECT_ROOT)
        )
        if path:
            self._append_input(path)
            self.refresh_command_preview()

    def remove_inputs(self) -> None:
        for index in reversed(self.input_list.curselection()):
            self.input_list.delete(index)
        self.refresh_command_preview()

    def reset_inputs(self) -> None:
        self.input_list.delete(0, tk.END)
        for path in DEFAULT_INPUTS:
            self.input_list.insert(tk.END, str(path))
        self.refresh_command_preview()

    def current_values(self) -> dict[str, Any]:
        return {
            "macro": self.macro_var.get(),
            "events": self.events_var.get(),
            "jobs": self.jobs_var.get(),
            "seed": self.seed_var.get(),
            "validation": self.validation_var.get(),
            "workdir": self.workdir_var.get(),
            "output": self.output_var.get(),
            "inputs": self.input_paths(),
            "force": self.force_var.get(),
            "keep_parts": self.keep_parts_var.get(),
            "auto_setup": self.auto_setup_var.get(),
        }

    def _preview_changed(self, *_args: Any) -> None:
        self.refresh_command_preview()

    def refresh_command_preview(self) -> None:
        try:
            preview = shlex.join(build_command(validated_request(self.current_values())))
        except ValueError as exc:
            preview = f"입력 확인 필요: {exc}"
        self.command_preview.configure(state=tk.NORMAL)
        self.command_preview.delete("1.0", tk.END)
        self.command_preview.insert("1.0", preview)
        self.command_preview.configure(state=tk.DISABLED)

    def copy_command(self) -> None:
        try:
            command = shlex.join(build_command(validated_request(self.current_values())))
        except ValueError as exc:
            messagebox.showerror("입력 오류", str(exc), parent=self)
            return
        self.clipboard_clear()
        self.clipboard_append(command)
        self.status_var.set("실행 명령을 클립보드에 복사했습니다.")

    def run_visualization(self) -> None:
        if self.closing or self.close_after_stop:
            return
        if self.viewer_process is not None or self.viewer_cleanup_pid is not None:
            self.append_log("\n[3D] 검출기 뷰어가 이미 실행 중이거나 정리 중입니다.\n")
            return
        if not VIEWER_RUNNER.is_file() or not os.access(VIEWER_RUNNER, os.X_OK):
            messagebox.showerror(
                "시각화 오류",
                f"시각화 실행기를 찾을 수 없습니다: {VIEWER_RUNNER}",
                parent=self,
            )
            return
        if not VIEW_MACRO.is_file() or not os.access(VIEW_MACRO, os.R_OK):
            messagebox.showerror(
                "시각화 오류",
                f"시각화 macro를 읽을 수 없습니다: {VIEW_MACRO}",
                parent=self,
            )
            return

        command = build_viewer_command(self.auto_setup_var.get())
        try:
            save_settings(self.current_values())
        except OSError as exc:
            self.append_log(f"경고: GUI 설정을 저장하지 못했습니다: {exc}\n")

        self.append_log(
            f"\n[{datetime.now().isoformat(timespec='seconds')}] 검출기 3D 보기\n"
            f"$ {shlex.join(command)}\n\n"
        )
        self.viewer_status_var.set("3D 뷰어 시작 중...")
        self.viewer_user_stopped = False
        try:
            process = subprocess.Popen(
                command,
                cwd=str(PROJECT_ROOT),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                start_new_session=True,
            )
        except OSError as exc:
            self.append_log(f"[3D] 실행을 시작하지 못했습니다: {exc}\n")
            self.viewer_status_var.set("3D 뷰어 시작 실패")
            self._refresh_process_buttons()
            return
        self.viewer_process = process
        self.cancel_done_pids.discard(process.pid)
        self.viewer_status_var.set("3D 뷰어 실행 중 · x=장축, z=상하")
        self._refresh_process_buttons()
        threading.Thread(
            target=self._read_process_output,
            args=("viewer", process),
            daemon=True,
        ).start()

    def run_simulation(self) -> None:
        if self.closing or self.close_after_stop:
            return
        if self.process is not None or self.simulation_cleanup_pid is not None:
            self.append_log("\n시뮬레이션이 이미 실행 중이거나 worker를 정리 중입니다.\n")
            return
        try:
            request = validated_request(self.current_values())
        except ValueError as exc:
            messagebox.showerror("입력 오류", str(exc), parent=self)
            return
        if request.force and request.output is not None:
            confirmed = messagebox.askokcancel(
                "기존 산출물 교체",
                "--force가 활성화되어 선택한 ROOT와 validation, manifest, "
                "worker 디렉터리, merge log가 교체될 수 있습니다.\n\n계속할까요?",
                icon=messagebox.WARNING,
                parent=self,
            )
            if not confirmed:
                return

        command = build_command(request)
        try:
            save_settings(self.current_values())
        except OSError as exc:
            self.append_log(f"경고: GUI 설정을 저장하지 못했습니다: {exc}\n")

        self.append_log(
            f"\n[{datetime.now().isoformat(timespec='seconds')}] 실행\n"
            f"$ {shlex.join(command)}\n\n"
        )
        self.status_var.set("시뮬레이션 실행 중...")
        self.progress.start(12)
        self.user_stopped = False
        try:
            process = subprocess.Popen(
                command,
                cwd=str(PROJECT_ROOT),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                start_new_session=True,
            )
        except OSError as exc:
            self.append_log(f"실행을 시작하지 못했습니다: {exc}\n")
            self.status_var.set("실행 시작 실패")
            self.progress.stop()
            self._refresh_process_buttons()
            return
        self.process = process
        self.cancel_done_pids.discard(process.pid)
        self._refresh_process_buttons()
        threading.Thread(
            target=self._read_process_output,
            args=("simulation", process),
            daemon=True,
        ).start()

    def _read_process_output(
        self, kind: str, process: subprocess.Popen[str]
    ) -> None:
        error: str | None = None
        try:
            assert process.stdout is not None
            for line in process.stdout:
                self.messages.put(("process_log", kind, line))
            return_code = process.wait()
        except Exception as exc:  # pragma: no cover - defensive UI boundary
            error = str(exc)
            return_code = 1
        self.messages.put(("process_finish", kind, process, return_code, error))

    def _drain_messages(self) -> None:
        log_chunks: list[str] = []
        deadline = time.monotonic() + 0.01
        for _ in range(200):
            if time.monotonic() >= deadline:
                break
            try:
                message = self.messages.get_nowait()
            except queue.Empty:
                break
            if message[0] == "process_log":
                prefix = "[3D] " if message[1] == "viewer" else ""
                log_chunks.append(f"{prefix}{message[2]}")
                continue
            if message[0] == "system_log":
                log_chunks.append(str(message[1]))
                continue
            if log_chunks:
                self.append_log("".join(log_chunks))
                log_chunks.clear()
            if message[0] == "process_finish":
                if message[1] == "simulation":
                    self.finish_run(message[2], int(message[3]), message[4])
                elif message[1] == "viewer":
                    self.finish_visualization(
                        message[2], int(message[3]), message[4]
                    )
            elif message[0] == "cancel_done":
                process_pid = int(message[1])
                self.cancel_requested_pids.discard(process_pid)
                self.cancel_done_pids.add(process_pid)
                if self.simulation_cleanup_pid == process_pid:
                    self.simulation_cleanup_pid = None
                if self.viewer_cleanup_pid == process_pid:
                    self.viewer_cleanup_pid = None
                self._refresh_process_buttons()
                self._maybe_finalize_close()
            elif message[0] == "cancel_failed":
                process_pid = int(message[1])
                self.cancel_requested_pids.discard(process_pid)
                if self.simulation_cleanup_pid == process_pid:
                    self.simulation_cleanup_pid = None
                if self.viewer_cleanup_pid == process_pid:
                    self.viewer_cleanup_pid = None
                if self.close_after_stop:
                    self.close_after_stop = False
                    self.close_cancel_pids.clear()
                self.status_var.set("프로세스 종료 실패")
                self.viewer_status_var.set("프로세스 종료 실패")
                self._refresh_process_buttons()
                messagebox.showerror(
                    "프로세스 종료 실패",
                    f"프로세스 그룹 {process_pid}을 종료하지 못했습니다.\n{message[2]}",
                    parent=self,
                )
        if log_chunks:
            self.append_log("".join(log_chunks))
        if not self.closing:
            self.after(10 if not self.messages.empty() else 50, self._drain_messages)

    def _refresh_process_buttons(self) -> None:
        start_blocked = self.closing or self.close_after_stop
        simulation_busy = (
            self.process is not None or self.simulation_cleanup_pid is not None
        )
        simulation_stoppable = (
            self.process is not None
            and self.process.poll() is None
            and self.simulation_cleanup_pid is None
        )
        viewer_busy = (
            self.viewer_process is not None or self.viewer_cleanup_pid is not None
        )
        viewer_stoppable = (
            self.viewer_process is not None
            and self.viewer_process.poll() is None
            and self.viewer_cleanup_pid is None
        )
        self.run_button.configure(
            state=tk.DISABLED if start_blocked or simulation_busy else tk.NORMAL
        )
        self.stop_button.configure(
            state=tk.NORMAL if simulation_stoppable else tk.DISABLED
        )
        self.viewer_button.configure(
            state=tk.DISABLED if start_blocked or viewer_busy else tk.NORMAL
        )
        self.viewer_stop_button.configure(
            state=tk.NORMAL if viewer_stoppable else tk.DISABLED
        )

    @staticmethod
    def _process_group_exists(process_group: int) -> bool:
        try:
            os.killpg(process_group, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True

    @classmethod
    def _terminate_process_group(cls, process: subprocess.Popen[str]) -> None:
        process_group = process.pid
        try:
            os.killpg(process_group, signal.SIGTERM)
        except ProcessLookupError:
            return
        deadline = time.monotonic() + 5.0
        while cls._process_group_exists(process_group) and time.monotonic() < deadline:
            time.sleep(0.1)
        if cls._process_group_exists(process_group):
            try:
                os.killpg(process_group, signal.SIGKILL)
            except ProcessLookupError:
                return

    def _cancel_and_notify(self, process: subprocess.Popen[str]) -> None:
        try:
            self._terminate_process_group(process)
        except Exception as exc:  # pragma: no cover - defensive OS boundary
            self.messages.put(
                ("system_log", f"\nProcess group 종료 오류: {exc}\n")
            )
            self.messages.put(("cancel_failed", process.pid, str(exc)))
            return
        self.messages.put(("cancel_done", process.pid))

    def stop_simulation(self) -> None:
        process = self.process
        if process is None or process.poll() is not None:
            return
        self.user_stopped = True
        self.simulation_cleanup_pid = process.pid
        self.status_var.set("중단 중...")
        self._refresh_process_buttons()
        self.append_log("\n사용자가 중단을 요청했습니다. Worker도 함께 종료합니다.\n")
        if process.pid not in self.cancel_requested_pids:
            self.cancel_done_pids.discard(process.pid)
            self.cancel_requested_pids.add(process.pid)
            threading.Thread(
                target=self._cancel_and_notify, args=(process,), daemon=False
            ).start()

    def stop_visualization(self) -> None:
        process = self.viewer_process
        if process is None or process.poll() is not None:
            return
        self.viewer_user_stopped = True
        self.viewer_cleanup_pid = process.pid
        self.viewer_status_var.set("3D 뷰어 닫는 중...")
        self._refresh_process_buttons()
        self.append_log("\n[3D] 검출기 뷰어 종료를 요청했습니다.\n")
        if process.pid not in self.cancel_requested_pids:
            self.cancel_done_pids.discard(process.pid)
            self.cancel_requested_pids.add(process.pid)
            threading.Thread(
                target=self._cancel_and_notify, args=(process,), daemon=False
            ).start()

    def finish_run(
        self, process: subprocess.Popen[str], return_code: int, error: str | None
    ) -> None:
        if self.process is not process:
            return
        self.process = None
        self.progress.stop()
        if error:
            self.append_log(f"\nGUI process reader 오류: {error}\n")
        if self.user_stopped:
            self.status_var.set("사용자가 시뮬레이션을 중단했습니다.")
            self.append_log(f"\n중단 완료 (exit {return_code})\n")
        elif return_code == 0:
            self.status_var.set("시뮬레이션 완료")
            self.append_log("\n시뮬레이션이 정상 완료되었습니다.\n")
        else:
            self.status_var.set(f"실패 (exit {return_code})")
            self.append_log(f"\n시뮬레이션 실패 (exit {return_code})\n")
        self._refresh_process_buttons()
        self._maybe_finalize_close()

    def finish_visualization(
        self, process: subprocess.Popen[str], return_code: int, error: str | None
    ) -> None:
        if self.viewer_process is not process:
            return
        self.viewer_process = None
        if error:
            self.append_log(f"\n[3D] GUI process reader 오류: {error}\n")
        if self.viewer_user_stopped:
            self.viewer_status_var.set(VIEWER_IDLE_STATUS)
            self.append_log(f"\n[3D] 종료 완료 (exit {return_code})\n")
        elif return_code == 0:
            self.viewer_status_var.set(VIEWER_IDLE_STATUS)
            self.append_log("\n[3D] 검출기 뷰어가 닫혔습니다.\n")
        else:
            self.viewer_status_var.set(f"3D 뷰어 실패 (exit {return_code})")
            self.append_log(f"\n[3D] 검출기 뷰어 실패 (exit {return_code})\n")
        self._refresh_process_buttons()
        self._maybe_finalize_close()

    def append_log(self, text: str) -> None:
        self.log.insert(tk.END, text)
        self.log.see(tk.END)

    def clear_log(self) -> None:
        self.log.delete("1.0", tk.END)

    def open_results(self) -> None:
        output_text = self.output_var.get().strip()
        target = resolve_path(output_text).parent if output_text else RESULTS_DIR
        try:
            target.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            messagebox.showerror("폴더 오류", str(exc), parent=self)
            return
        opener: list[str] | None = None
        if shutil.which("xdg-open"):
            opener = ["xdg-open", str(target)]
        elif shutil.which("gio"):
            opener = ["gio", "open", str(target)]
        elif sys.platform == "darwin" and shutil.which("open"):
            opener = ["open", str(target)]
        if opener is None:
            messagebox.showinfo("결과 폴더", str(target), parent=self)
            return
        try:
            subprocess.Popen(
                opener, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
        except OSError as exc:
            messagebox.showerror("폴더 열기 실패", str(exc), parent=self)

    def close_window(self) -> None:
        if self.close_after_stop:
            return
        owned_processes = [
            process
            for process in (self.process, self.viewer_process)
            if process is not None
        ]
        running_processes = [
            process for process in owned_processes if process.poll() is None
        ]
        pending_cancels = self.cancel_requested_pids - self.cancel_done_pids
        if running_processes:
            running_labels: list[str] = []
            if self.process in running_processes:
                running_labels.append("시뮬레이션")
            if self.viewer_process in running_processes:
                running_labels.append("3D 뷰어")
            confirmed = messagebox.askyesno(
                "실행 중",
                f"{'과 '.join(running_labels)}를 중단하고 GUI를 닫을까요?",
                parent=self,
            )
            if not confirmed:
                return
            self.close_after_stop = True
            self._refresh_process_buttons()
            if self.process in running_processes:
                self.stop_simulation()
            if self.viewer_process in running_processes:
                self.stop_visualization()
            self.close_cancel_pids = (
                self.cancel_requested_pids - self.cancel_done_pids
            )
            self.status_var.set("프로세스 정리 후 GUI를 닫습니다...")
            self.viewer_status_var.set("프로세스 정리 후 GUI를 닫습니다...")
            self._maybe_finalize_close()
            return
        if owned_processes or pending_cancels:
            self.close_after_stop = True
            self._refresh_process_buttons()
            self.close_cancel_pids = set(pending_cancels)
            self.status_var.set("프로세스 정리 후 GUI를 닫습니다...")
            self.viewer_status_var.set("프로세스 정리 후 GUI를 닫습니다...")
            self._maybe_finalize_close()
            return
        self._finalize_close()

    def _maybe_finalize_close(self) -> None:
        if not self.close_after_stop:
            return
        if self.process is not None or self.viewer_process is not None:
            return
        if not self.close_cancel_pids.issubset(self.cancel_done_pids):
            return
        self._finalize_close()

    def _finalize_close(self) -> None:
        try:
            save_settings(self.current_values())
        except OSError:
            pass
        self.closing = True
        self.destroy()


def run_self_test() -> int:
    values = default_settings()
    request = validated_request(values)
    command = build_command(request)
    assert command[0] == str(RUNNER)
    assert command[command.index("--macro") + 1] == str(DEFAULT_MACRO.resolve())
    assert command.count("--input") == 2
    assert "--output" not in command
    assert "--force" not in command
    assert "--no-auto-setup" not in command

    assert build_viewer_command(True) == [str(VIEWER_RUNNER)]
    assert build_viewer_command(False) == [
        str(VIEWER_RUNNER),
        "--no-auto-setup",
    ]
    assert VIEWER_RUNNER.is_file()
    assert os.access(VIEWER_RUNNER, os.X_OK)
    assert VIEW_MACRO.is_file()

    duplicate_values = dict(values)
    duplicate_values["inputs"] = [
        str(DEFAULT_INPUTS[0]),
        str(DEFAULT_INPUTS[0]),
        str(DEFAULT_INPUTS[1]),
    ]
    assert len(validated_request(duplicate_values).inputs) == 2

    with tempfile.TemporaryDirectory(prefix="md gui $() ") as temporary:
        special_output = Path(temporary) / "result $(); 'quoted'.root"
        special_values = dict(values)
        special_values["events"] = "1"
        special_values["jobs"] = "8"
        special_values["output"] = str(special_output)
        special_values["force"] = True
        special_command = build_command(validated_request(special_values))
        assert special_command[special_command.index("--output") + 1] == str(
            special_output.resolve()
        )
        assert "--force" in special_command

        config_path = Path(temporary) / "settings.json"
        save_settings(special_values, config_path)
        restored, warning = load_settings(config_path)
        assert warning is None
        assert restored["output"] == ""
        assert restored["force"] is False
        assert restored["events"] == "1"

    invalid_values = dict(values)
    invalid_values["events"] = "0"
    try:
        validated_request(invalid_values)
    except ValueError:
        pass
    else:  # pragma: no cover - assertion path
        raise AssertionError("zero events were accepted")

    print("simulation GUI command/config self-test passed")
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--self-test", action="store_true", help="test command construction without Tk"
    )
    parser.add_argument(
        "--ui-smoke-test",
        action="store_true",
        help="construct and destroy the desktop UI",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.self_test:
        return run_self_test()
    try:
        app = SimulationGui(default_settings() if args.ui_smoke_test else None)
    except tk.TclError as exc:
        print(
            "GUI를 열 수 없습니다. graphical desktop/X11과 python3-tk가 필요합니다.\n"
            f"Tk 오류: {exc}\n"
            f"CLI 도움말: {RUNNER} --help",
            file=sys.stderr,
        )
        return 1
    if args.ui_smoke_test:
        app.update_idletasks()
        app.update()
        app.closing = True
        app.destroy()
        print("simulation GUI widget smoke test passed")
        return 0
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
