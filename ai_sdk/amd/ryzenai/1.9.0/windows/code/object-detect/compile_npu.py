"""Compile the A8W8 (INT8) ONNX model for the NPU (Ryzen AI 1.9, VitisAI EP) into a cache folder.

The app runs this in its own process (`python -I`) when the cache is missing; it takes about a minute.
Usage: python -I compile_npu.py <model.onnx> <cache_dir> <cache_key>

The cache folder is made absolute: with a relative one, the NPU compiler can fail on the space in
`C:\\Program Files`.
"""
import json
import os
import shutil
import sys
import time
from pathlib import Path

import onnxruntime as ort

model, cache_dir = (Path(a).resolve() for a in sys.argv[1:3])
key = sys.argv[3]
target = cache_dir / key
shutil.rmtree(target, ignore_errors=True)  # never reuse a failed cache
cache_dir.mkdir(parents=True, exist_ok=True)
os.chdir(cache_dir)  # the EP writes original-*-signature.txt to the working folder
os.environ["XLNX_ONNX_EP_REPORT_FILE"] = "vitisai_ep_report.json"

print(f"Compiling {model.name} for the NPU (A8W8), about a minute ...", flush=True)
started = time.perf_counter()
options = ort.SessionOptions()
options.log_severity_level = 3
ort.InferenceSession(str(model), options, providers=["VitisAIExecutionProvider"],
                     provider_options=[{"cache_dir": str(cache_dir), "cache_key": key,
                                        "enable_cache_file_io_in_mem": "0"}])
minutes = (time.perf_counter() - started) / 60

report = target / "vitisai_ep_report.json"
stat = json.loads(report.read_text(encoding="utf-8"))["deviceStat"] if report.is_file() else []
nodes = sum(d.get("nodeNum") or 0 for d in stat if d.get("name") == "NPU")
if nodes == 0 or not any(target.glob("*.xmodel")):  # logs stay in the cache folder
    sys.exit(f"ERROR: NPU compile failed after {minutes:.1f} min")
print(f"NPU cache ready in {minutes:.1f} min ({nodes} nodes on the NPU)")
