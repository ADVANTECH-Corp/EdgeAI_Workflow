"""Export YOLOX-s (yolox_s.pth) to yolox-s_640x640_fp32.onnx.

The YOLOX decoding (grids, strides) stays in the model, and the score is objectness x class probability:
    input : images  float32 [1, 3, 640, 640]   BGR, 0-255
    output: output0 float32 [1, 84, 8400]      cx, cy, w, h + 80 class scores
The class names are stored in the model metadata for object_detect.py.

Run in the workspace folder that holds yolox_s.pth and YOLOX-main: python export_yolox_s.py
"""
import sys

sys.path.insert(0, "YOLOX-main")

import onnx  # noqa: E402
import torch  # noqa: E402
from yolox.data.datasets import COCO_CLASSES  # noqa: E402
from yolox.exp import get_exp  # noqa: E402

OUTPUT = "yolox-s_640x640_fp32.onnx"


class Wrapper(torch.nn.Module):
    def __init__(self, model):
        super().__init__()
        self.model = model

    def forward(self, images):
        out = self.model(images)                # [1, 8400, 85]: cx, cy, w, h, objectness, 80 classes
        scores = out[..., 4:5] * out[..., 5:]   # score = objectness x class probability
        return torch.cat([out[..., :4], scores], -1).permute(0, 2, 1)  # [1, 84, 8400]


model = get_exp("YOLOX-main/exps/default/yolox_s.py").get_model()
model.load_state_dict(torch.load("yolox_s.pth", map_location="cpu", weights_only=False)["model"])
model.eval()

torch.onnx.export(Wrapper(model), torch.zeros(1, 3, 640, 640), OUTPUT,
                  opset_version=17, input_names=["images"], output_names=["output0"], dynamo=False)

m = onnx.load(OUTPUT)
m.metadata_props.add(key="names", value=str(dict(enumerate(COCO_CLASSES))))
onnx.save(m, OUTPUT)
print(f"Saved: {OUTPUT}")
