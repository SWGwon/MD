"""Spawned process ownership and nonblocking progress delivery; no Qt dependency."""

import multiprocessing as mp
import queue
import shutil
import time
import traceback
from pathlib import Path

from ibd_analysis.io.cache import atomic_json

from .pipeline import run_pipeline, work_path
from .spec import RunSpec


def _run(spec, output, resume, cancel, messages):
    try:
        result = run_pipeline(
            RunSpec.model_validate(spec),
            output,
            resume=resume,
            cancel=cancel,
            progress=lambda value: messages.put(value),
        )
        messages.put({"terminal": True, **result})
    except BaseException as exc:
        failure = {
            "terminal": True,
            "state": "failed",
            "stage": "failure",
            "message": str(exc),
            "traceback": traceback.format_exc(),
            "output_path": str(output),
            "checkpoint_path": str(work_path(output) / "checkpoint.json")
            if work_path(output).exists()
            else None,
            "config_hash": spec["config"] and RunSpec.model_validate(spec).config.fingerprint(),
        }
        if work_path(output).exists():
            atomic_json(work_path(output) / "error.json", failure)
        messages.put(failure)


def _task(function, args, kwargs, messages):
    try:
        messages.put({"terminal": True, "state": "complete", "value": function(*args, **kwargs)})
    except BaseException as exc:
        messages.put(
            {
                "terminal": True,
                "state": "failed",
                "message": str(exc),
                "traceback": traceback.format_exc(),
            }
        )


class ProcessTask:
    def __init__(self, function, *args, **kwargs):
        self.context = mp.get_context("spawn")
        self.messages = self.context.Queue()
        self.process = self.context.Process(
            target=_task, args=(function, args, kwargs, self.messages)
        )
        self.terminal = None
        self.closed = False
        self.process.start()

    def poll(self):
        if self.closed:
            return []
        out = []
        while True:
            try:
                message = self.messages.get_nowait()
                out.append(message)
                if message.get("terminal"):
                    self.terminal = message
            except queue.Empty:
                break
        if self.process.exitcode is not None and self.terminal is None:
            failure = {
                "terminal": True,
                "state": "failed",
                "stage": "worker_exit",
                "message": (
                    f"worker exited without completion (exit {self.process.exitcode}); "
                    "resume sealed checkpoint"
                ),
            }
            self.terminal = failure
            out.append(failure)
        return out

    def close(self, timeout=0.2):
        if self.closed:
            return
        self.process.join(timeout)
        if self.process.is_alive():
            self.process.terminate()
            self.process.join(1)
        if self.process.is_alive():
            self.process.kill()
            self.process.join(1)
        self.messages.close()
        self.messages.join_thread()
        self.process.close()
        self.closed = True


class JobHandle(ProcessTask):
    def __init__(self, spec, output, *, resume=False):
        self.spec, self.output = spec, str(Path(output).resolve())
        self.context = mp.get_context("spawn")
        self.messages = self.context.Queue()
        self.cancel_event = self.context.Event()
        self.process = self.context.Process(
            target=_run,
            args=(
                spec.model_dump(mode="json"),
                self.output,
                resume,
                self.cancel_event,
                self.messages,
            ),
        )
        self.terminal = None
        self.closed = False
        self.process.start()

    def cancel(self):
        self.cancel_event.set()

    def poll(self):
        values = super().poll()
        for value in values:
            if value.get("stage") == "worker_exit":
                from .storage import read_json

                path = work_path(self.output) / "state.json"
                if path.exists():
                    state = read_json(path)
                    state.update(state="failed", stage="worker_exit", message=value["message"])
                    atomic_json(path, state)
                    value.update(
                        {
                            k: state[k]
                            for k in (
                                "config_hash",
                                "checkpoint_path",
                                "output_path",
                                "completed",
                                "total",
                            )
                        }
                    )
        return values

    def close(self, timeout=2):
        if self.closed:
            return
        worker_pid = self.process.pid
        self.cancel()
        deadline = time.monotonic() + timeout
        while self.process.is_alive() and time.monotonic() < deadline:
            self.poll()
            self.process.join(0.02)
        if self.terminal is None:
            # A forced exit never publishes output. The next resume discards pending stages.
            work = work_path(self.output)
            if work.exists() and (work / "state.json").exists():
                from .storage import read_json

                state = read_json(work / "state.json")
                state.update(
                    state="cancelled", message="worker shutdown; only sealed stages can resume"
                )
                atomic_json(work / "state.json", state)
        super().close(timeout=0)
        for root in (Path(self.spec.cache_directory), work_path(self.output)):
            if root.exists():
                for pending in root.rglob(f".pending-{worker_pid}-*"):
                    if pending.is_dir():
                        shutil.rmtree(pending)
