#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
ANALYSIS_DIR=$(cd -- "$SCRIPT_DIR/.." && pwd)
WORK_DIR=$(mktemp -d "${TMPDIR:-/tmp}/md-systematics-test.XXXXXX")
trap 'rm -rf "$WORK_DIR"' EXIT

g++ -std=c++17 -O2 $(root-config --cflags) \
  "$SCRIPT_DIR/make_synthetic_inputs.cpp" $(root-config --libs) \
  -o "$WORK_DIR/make_synthetic_inputs"
"$WORK_DIR/make_synthetic_inputs" "$WORK_DIR/inputs"

python3 - "$WORK_DIR" <<'PY'
import json
from pathlib import Path
import sys

work = Path(sys.argv[1])
manifest = {
    "variants": [
        {
            "id": "synthetic_truth",
            "parameters": {"truth_response": 0.42, "truth_spe_resolution": 0.30},
            "outputs": {
                "cs_root": str(work / "inputs/cs.root"),
                "co_root": str(work / "inputs/co.root"),
            },
        },
        {
            "id": "synthetic_underbright",
            "parameters": {"mc_retained_fraction": 0.30},
            "outputs": {
                "cs_root": str(work / "inputs/cs_dim.root"),
                "co_root": str(work / "inputs/co_dim.root"),
            },
        },
    ]
}
(work / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
PY

"$ANALYSIS_DIR/run_systematics.py" \
  --grid-manifest "$WORK_DIR/manifest.json" \
  --cs-data "$WORK_DIR/inputs/cs_data.root" \
  --co-data "$WORK_DIR/inputs/co_data.root" \
  --background "$WORK_DIR/inputs/background.root" \
  --output-dir "$WORK_DIR/results" \
  --cs-xmax 180 --co-xmax 400

python3 - "$WORK_DIR/results/metrics.json" <<'PY'
import json
from pathlib import Path
import sys

metrics = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
models = {model["model_id"]: model for model in metrics["models"]}
model = models["synthetic_truth"]
p = model["cs_calibration"]["effective_pe_response_factor"]
residual = model["co_frozen_validation"][
    "p90_fractional_residual_prediction_minus_data_over_data"
]
assert abs(p - 0.42) < 0.05, (p, "survival fit did not recover truth")
assert abs(residual) < 0.06, (residual, "frozen Co prediction failed")
assert model["co_frozen_validation"]["shape"]["jensen_shannon_divergence_nats"] < 0.01
underbright = models["synthetic_underbright"]
upscale = underbright["cs_calibration"]["effective_pe_response_factor"]
upscale_residual = underbright["co_frozen_validation"][
    "p90_fractional_residual_prediction_minus_data_over_data"
]
assert upscale > 1.05, (upscale, "s>1 response branch was not exercised")
assert abs(upscale_residual) < 0.10, (upscale_residual, "under-bright Co transfer failed")
print(
    f"PASS: recovered s={p:.3f}; frozen-Co P90 residual={residual:+.2%}; "
    f"under-bright branch s={upscale:.3f}"
)
PY
