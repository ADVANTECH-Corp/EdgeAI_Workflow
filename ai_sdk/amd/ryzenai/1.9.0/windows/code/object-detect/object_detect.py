#!/usr/bin/env python3
"""YOLOX-s object detection on CPU (FP32), iGPU (DirectML, FP32) or NPU (VitisAI, A8W8).

CPU and iGPU run models/yolox-s_640x640_fp32.onnx (Megvii YOLOX, Apache-2.0). The NPU runs
models/yolox-s_640x640_a8w8.onnx, the same model quantized to INT8 (A8W8): the first NPU run compiles it
(about a minute), later runs load cache/npu.
"""
import argparse
import ast
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import onnxruntime as ort

os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")  # hide backend warnings while opening cameras
import cv2  # noqa: E402

ROOT = Path(__file__).resolve().parent
MODEL = ROOT / "models/yolox-s_640x640_fp32.onnx"  # CPU and iGPU
NPU_MODEL = ROOT / "models/yolox-s_640x640_a8w8.onnx"
NPU_CACHE = ROOT / "cache/npu"  # must be absolute, see compile_npu.py
NPU_KEY = "yolox_s_a8w8"
PROVIDERS = {"cpu": "CPUExecutionProvider", "igpu": "DmlExecutionProvider", "npu": "VitisAIExecutionProvider"}
WINDOW = "Object-Detect"
WINDOW_SIZE = (1280, 720)
FONT = cv2.FONT_HERSHEY_SIMPLEX
GREEN = (0, 255, 0)


def create_session(device: str) -> ort.InferenceSession:
    options = ort.SessionOptions()
    options.log_severity_level = 3
    provider_options = [{}]
    if device == "igpu":
        options.enable_mem_pattern = False  # required by DirectML
    elif device == "npu":
        if not any((NPU_CACHE / NPU_KEY).glob("*.xmodel")):
            subprocess.run([sys.executable, "-I", str(ROOT / "compile_npu.py"), str(NPU_MODEL),
                            str(NPU_CACHE), NPU_KEY], check=True)
        os.environ["XLNX_ONNX_EP_REPORT_FILE"] = "vitisai_ep_report.json"
        provider_options = [{"cache_dir": str(NPU_CACHE), "cache_key": NPU_KEY,
                             "enable_cache_file_io_in_mem": "0"}]

    provider = PROVIDERS[device]
    session = ort.InferenceSession(str(NPU_MODEL if device == "npu" else MODEL), options, providers=[provider],
                                   provider_options=provider_options)
    if session.get_providers()[0] != provider:
        raise RuntimeError(f"{provider} is unavailable")
    if device == "npu":
        report = json.loads((NPU_CACHE / NPU_KEY / "vitisai_ep_report.json").read_text(encoding="utf-8"))
        if not any(d.get("name") == "NPU" and d.get("nodeNum") for d in report["deviceStat"]):
            raise RuntimeError("No node is on the NPU; delete cache\\npu and run again")
    return session


def open_source(source: str) -> tuple[cv2.VideoCapture, bool]:
    if source.isdecimal():
        for backend in (cv2.CAP_DSHOW, cv2.CAP_MSMF):  # DirectShow first, Media Foundation as fallback
            capture = cv2.VideoCapture(int(source), backend)
            if capture.isOpened() and capture.read()[0]:
                return capture, True
            capture.release()
        raise RuntimeError(f"Cannot open camera {source}")
    capture = cv2.VideoCapture(source)
    if not capture.isOpened():
        raise RuntimeError(f"Cannot open video: {source}")
    return capture, False


def letterbox(image: np.ndarray, width: int, height: int, color: int = 114):
    """Resize with the aspect ratio kept and pad the rest; returns the image, scale and padding."""
    scale = min(width / image.shape[1], height / image.shape[0])
    w, h = round(image.shape[1] * scale), round(image.shape[0] * scale)
    left, top = (width - w) // 2, (height - h) // 2
    canvas = np.full((height, width, 3), color, np.uint8)
    canvas[top:top + h, left:left + w] = cv2.resize(image, (w, h))
    return canvas, scale, left, top


def detect(session, frame, confidence: float, iou: float):
    """Returns [(class_id, (x, y, w, h))] in frame pixels, and the inference time in seconds."""
    image, scale, left, top = letterbox(frame, 640, 640)
    blob = cv2.dnn.blobFromImage(image)  # BGR HWC uint8 -> BGR NCHW float32, 0-255 (YOLOX input)
    started = time.perf_counter()
    output = session.run(None, {session.get_inputs()[0].name: blob})[0][0].T  # (8400, 4 box + 80 class scores)
    seconds = time.perf_counter() - started

    scores, classes = output[:, 4:].max(1), output[:, 4:].argmax(1)
    keep = scores >= confidence
    boxes = output[keep, :4]
    boxes[:, :2] -= boxes[:, 2:] / 2  # center x, y -> top-left x, y
    boxes = (boxes - [left, top, 0, 0]) / scale
    indices = cv2.dnn.NMSBoxes(boxes.tolist(), scores[keep].tolist(), confidence, iou)
    return [(classes[keep][i], boxes[i]) for i in np.ravel(indices)], seconds


def draw(frame, detections, names) -> None:
    for class_id, (x, y, w, h) in detections:
        x1, y1, x2, y2 = int(x), int(y), int(x + w), int(y + h)
        label = names[class_id]
        (text_w, text_h), _ = cv2.getTextSize(label, FONT, 0.8, 2)
        text_y = y1 - 7 if y1 >= text_h + 10 else y1 + text_h + 3  # above the box, or inside at the top
        cv2.rectangle(frame, (x1, y1), (x2, y2), GREEN, 3)
        cv2.rectangle(frame, (x1, text_y - text_h - 3), (x1 + text_w + 10, text_y + 7), GREEN, cv2.FILLED)
        cv2.putText(frame, label, (x1 + 5, text_y), FONT, 0.8, (0, 0, 0), 2)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--device", choices=PROVIDERS, required=True)
    parser.add_argument("source", nargs="?", default="0", help="camera index or video file")
    parser.add_argument("--confidence", type=float, default=0.4)
    parser.add_argument("--iou", type=float, default=0.45)
    parser.add_argument("--loop", action="store_true", help="restart the video at the end")
    parser.add_argument("--no-display", action="store_true")
    parser.add_argument("--max-frames", type=int, default=0, help="stop after N frames (0 = no limit)")
    args = parser.parse_args()

    session = create_session(args.device)
    names = ast.literal_eval(session.get_modelmeta().custom_metadata_map["names"])  # {0: 'person', ...}
    capture, camera = open_source(args.source)
    print(f"{args.device.upper()} ({session.get_providers()[0]}), source {args.source}")
    if not args.no_display:
        cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
        cv2.resizeWindow(WINDOW, *WINDOW_SIZE)

    frames, inference_seconds, started = 0, 0.0, time.perf_counter()
    try:
        while True:
            ok, frame = capture.read()
            if not ok:
                if args.loop and not camera:
                    capture.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    continue
                break
            detections, seconds = detect(session, frame, args.confidence, args.iou)
            frames += 1
            inference_seconds += seconds
            draw(frame, detections, names)
            cv2.putText(frame, f"FPS: {int(1 / seconds)}", (10, 35), FONT, 1, (0, 255, 255), 2)
            if not args.no_display:
                cv2.imshow(WINDOW, letterbox(frame, *WINDOW_SIZE, color=0)[0])  # keep the aspect ratio
                if (cv2.waitKey(1) & 0xFF) in (ord("q"), 27) or cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                    break
            if frames == args.max_frames:
                break
    finally:
        capture.release()
        cv2.destroyAllWindows()

    if frames:
        print(f"{frames} frames, model FPS {frames / inference_seconds:.1f}, "
              f"pipeline FPS {frames / (time.perf_counter() - started):.1f}")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)
