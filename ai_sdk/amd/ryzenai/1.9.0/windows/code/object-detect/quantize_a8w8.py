"""Quantize yolox-s_640x640_fp32.onnx to yolox-s_640x640_a8w8.onnx for the Ryzen AI NPU with AMD Quark.

A8W8: INT8 weights per output channel, UINT8 activations with a zero point (asymmetric).
The YOLOX decoding after the last convolutions (sigmoid, grids, strides, exp) stays FP32.
Calibration uses the first 200 .jpg images of a folder, letterboxed like object_detect.py.

Usage: python quantize_a8w8.py <fp32.onnx> <image folder> <a8w8.onnx>
"""
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np
import onnx
import onnxruntime as ort
from onnxruntime.quantization.calibrate import CalibrationDataReader
from onnxruntime.quantization.quant_utils import QuantType
from quark.onnx import ModelQuantizer
from quark.onnx.quantization.config.config import Config
from quark.onnx.quantization.config.custom_config import get_default_config

CALIBRATION_IMAGES = 200


def preprocess(bgr):
    """Letterbox to 640x640 with gray 114; BGR NCHW float32, 0-255 (same as object_detect.py)."""
    scale = min(640 / bgr.shape[1], 640 / bgr.shape[0])
    w, h = round(bgr.shape[1] * scale), round(bgr.shape[0] * scale)
    left, top = (640 - w) // 2, (640 - h) // 2
    canvas = np.full((640, 640, 3), 114, np.uint8)
    canvas[top:top + h, left:left + w] = cv2.resize(bgr, (w, h))
    return cv2.dnn.blobFromImage(canvas)


class Reader(CalibrationDataReader):
    def __init__(self, files, input_name):
        self.files, self.input_name = iter(files), input_name

    def get_next(self):
        file = next(self.files, None)
        return None if file is None else {self.input_name: preprocess(cv2.imread(str(file)))}


def decode_nodes(model):
    """Names of the nodes after the last convolutions: a Conv runs before them, none after them."""
    consumers = {}
    for node in model.graph.node:
        for name in node.input:
            consumers.setdefault(name, []).append(node)
    conv_after = {}
    for node in reversed(model.graph.node):  # the graph is in topological order
        conv_after[node.name] = any(c.op_type == "Conv" or conv_after.get(c.name)
                                    for out in node.output for c in consumers.get(out, []))
    conv_before, nodes = set(), []
    for node in model.graph.node:
        if node.op_type == "Conv" or any(i in conv_before for i in node.input):
            conv_before.update(node.output)
            if node.op_type != "Conv" and not conv_after[node.name]:
                nodes.append(node.name)
    return nodes


def unquantize(model, tensors):
    """Remove the QuantizeLinear -> DequantizeLinear pairs that Quark still put on these tensors."""
    graph = model.graph
    for q in [n for n in graph.node if n.op_type == "QuantizeLinear" and n.input[0] in tensors]:
        for dq in [n for n in graph.node if n.op_type == "DequantizeLinear" and n.input[0] == q.output[0]]:
            for node in graph.node:
                node.input[:] = [q.input[0] if name == dq.output[0] else name for name in node.input]
            graph.node.remove(dq)
        graph.node.remove(q)


def main():
    src, images, dst = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    files = sorted(images.glob("*.jpg"))[:CALIBRATION_IMAGES]
    if len(files) < CALIBRATION_IMAGES:
        sys.exit(f"Only {len(files)} .jpg images in {images}, {CALIBRATION_IMAGES} needed")

    # Optimize the graph as Quark does, and name every node, so the decoding nodes can be excluded by name.
    temp = tempfile.TemporaryDirectory()
    optimized = Path(temp.name) / "optimized.onnx"
    options = ort.SessionOptions()
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_BASIC
    options.optimized_model_filepath = str(optimized)
    ort.InferenceSession(str(src), options, providers=["CPUExecutionProvider"])
    model = onnx.load(str(optimized))
    for i, node in enumerate(model.graph.node):
        node.name = node.name or f"{node.op_type}_{i}"
    onnx.save(model, str(optimized))
    excluded = decode_nodes(model)

    config = get_default_config("A8W8")
    config.per_channel = True
    config.activation_type = QuantType.QUInt8
    config.extra_options["ActivationSymmetric"] = False
    config.nodes_to_exclude = excluded
    print(f"Quantizing with {len(files)} calibration images ...", flush=True)
    ModelQuantizer(Config(global_quant_config=config)).quantize_model(
        str(optimized), str(dst), Reader(files, model.graph.input[0].name))
    temp.cleanup()

    quantized = onnx.load(str(dst))
    unquantize(quantized, {o for n in model.graph.node if n.name in excluded for o in n.output})
    keys = {p.key for p in quantized.metadata_props}
    for prop in onnx.load(str(src)).metadata_props:  # class names used by object_detect.py
        if prop.key not in keys:
            quantized.metadata_props.add(key=prop.key, value=prop.value)
    onnx.save(quantized, str(dst))

    # Quick check on the CPU: the A8W8 output should follow the FP32 output (correlation close to 1).
    feed = preprocess(cv2.imread(str(files[0])))
    fp32, a8w8 = (ort.InferenceSession(str(p), providers=["CPUExecutionProvider"]) for p in (src, dst))
    x = fp32.run(None, {fp32.get_inputs()[0].name: feed})[0]
    y = a8w8.run(None, {a8w8.get_inputs()[0].name: feed})[0]
    print(f"Saved: {dst}\nCorrelation with FP32: {np.corrcoef(x.ravel(), y.ravel())[0, 1]:.4f}")


if __name__ == "__main__":
    main()
