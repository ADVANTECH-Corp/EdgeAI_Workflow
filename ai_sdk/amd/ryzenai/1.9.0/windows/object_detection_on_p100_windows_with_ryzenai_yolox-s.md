Developing an Object Detection Application on AMD Ryzen AI Embedded P100 (Windows) Using Ryzen AI Software
===

This example demonstrates how to develop and deploy a Vision AI application on the AMD Ryzen AI Embedded P100 platform using Ryzen AI Software and AMD Quark.
This guide walks developers through the complete workflow, from exporting the YOLOX-s model to ONNX and quantizing it to A8W8, to running it on the CPU, iGPU and NPU of an P100 device.

* Application: Object Detection
* Model: YOLOX-s FP32 / YOLOX-s A8W8 (Quantized)
* Input: Video / USB Camera

## Table of Contents

- [Environment](#environment)
  - [Target](#target)
  - [AI Inference Framework](#ai-inference-framework)
  - [Development Environment Setup](#development-environment-setup)
- [Development Flow](#development-flow)
  - [Generate the FP32 ONNX Model for CPU / iGPU](#generate-the-fp32-onnx-model-for-cpu--igpu)
  - [Generate the A8W8 ONNX Model for NPU Using AMD Quark](#generate-the-a8w8-onnx-model-for-npu-using-amd-quark)
- [Deploy](#deploy)
  - [Run on CPU](#run-on-cpu)
  - [Run on iGPU](#run-on-igpu)
  - [Run on NPU](#run-on-npu)

# Environment

## Target

| Item | Content | Note |
| -------- | -------- | -------- |
| SoC | AMD Ryzen AI Embedded P100 Series |  |
| Accelerator | NPU | |
| OS/Build | Windows 11 IoT Enterprise LTSC (x64) | |
| SDK | Ryzen AI Software 1.9.0 ||

## AI Inference Framework

| AI Frameworks | Version | Description |
| -------- | -------- | -------- |
| Ryzen AI Software | 1.9.0 | AMD Ryzen AI Software includes the tools and runtime libraries for optimizing and deploying AI inference on AMD Ryzen AI processors. With Ryzen AI Software: <br> * Run ONNX models on the CPU, the Radeon iGPU (DirectML) or the XDNA NPU through ONNX Runtime (onnxruntime-vitisai 1.30.0) <br> * Compile and run quantized models on the NPU with the Vitis AI Execution Provider <br> * Quantize FP32 models to INT8 (A8W8) or BF16 with AMD Quark (0.11.2) <br> * Cache compiled NPU models so later runs load in seconds <br> * Run large language models (LLMs) on the NPU and iGPU |

---

## Development Environment Setup

> Note: Please execute the following commands in a `PowerShell` terminal.

#### Step 1. Install Git

* Install Git: [Git for Windows/x64 Setup](https://git-scm.com/install/windows)

#### Step 2. Clone the repository and create the workspace

```
cd $HOME
git clone https://github.com/ADVANTECH-Corp/EdgeAI_Workflow.git
cd "$HOME\EdgeAI_Workflow\ai_sdk\amd\ryzenai\1.9.0\windows"
mkdir workspace
```

#### Step 3. Create the virtual environments

```
# Python 3.12 of the AMD P100 SDK
$sdkPython = "C:\Program Files\Advantech\EdgeAI\System\AMD_P100\SDK\miniconda3\envs\ryzen-ai-1.9.0\python.exe"

# Export (PyTorch) and quantization (AMD Quark) need different package versions
& $sdkPython -m venv C:\venv\export
C:\venv\export\Scripts\python.exe -m pip install -r code\object-detect\requirements-export.txt

& $sdkPython -m venv C:\venv\quark
C:\venv\quark\Scripts\python.exe -m pip install -r code\object-detect\requirements-quark.txt
```

---

# Development Flow

The workflow consists of two steps:

1. Export the YOLOX-s PyTorch model (`yolox_s.pth`) to an FP32 ONNX model for the CPU and iGPU.
2. Quantize the FP32 ONNX model to an A8W8 ONNX model for the NPU with AMD Quark.

## Generate the FP32 ONNX Model for CPU / iGPU

#### Step 1. Download yolox_s.pth and the YOLOX source

```
cd "$HOME\EdgeAI_Workflow\ai_sdk\amd\ryzenai\1.9.0\windows\workspace"
curl.exe -L -o yolox_s.pth https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_s.pth
git clone --depth 1 https://github.com/Megvii-BaseDetection/YOLOX.git YOLOX-main
```

#### Step 2. Export yolox_s.pth to yolox-s_640x640_fp32.onnx
```
C:\venv\export\Scripts\python.exe ..\code\object-detect\export_yolox_s.py
```

#### Step 3. Confirm the generated model

The exported model **yolox-s_640x640_fp32.onnx** will be generated at:

`$HOME\EdgeAI_Workflow\ai_sdk\amd\ryzenai\1.9.0\windows\workspace\yolox-s_640x640_fp32.onnx`

---

## Generate the A8W8 ONNX Model for NPU Using AMD Quark

#### Step 1. Prepare calibration images

Download COCO val2017 (about 780 MB). The quantization uses the first 200 images.

```
cd "$HOME\EdgeAI_Workflow\ai_sdk\amd\ryzenai\1.9.0\windows\workspace"
curl.exe -L -o val2017.zip http://images.cocodataset.org/zips/val2017.zip
tar -xf val2017.zip
```

#### Step 2. Quantize to yolox-s_640x640_a8w8.onnx
```
$env:Path = "C:\venv\quark\Scripts;$env:Path"
C:\venv\quark\Scripts\python.exe ..\code\object-detect\quantize_a8w8.py yolox-s_640x640_fp32.onnx val2017 yolox-s_640x640_a8w8.onnx
```

#### Step 3. Confirm the generated model

The quantized model **yolox-s_640x640_a8w8.onnx** will be generated at:

`$HOME\EdgeAI_Workflow\ai_sdk\amd\ryzenai\1.9.0\windows\workspace\yolox-s_640x640_a8w8.onnx`

---

# Deploy

> Note: Please execute the following commands in a `PowerShell` terminal.

## Step 1. Prepare required files

* Create a new folder
  ```
  mkdir C:\temp\yolox-object\models
  ```

* Copy the application, the models (refer to [Development Flow](#development-flow))  to `C:\temp\yolox-object`
  ```
  cd "$HOME\EdgeAI_Workflow\ai_sdk\amd\ryzenai\1.9.0\windows"
  Copy-Item code\object-detect\object_detect.py, code\object-detect\compile_npu.py -Destination C:\temp\yolox-object
  Copy-Item workspace\yolox-s_640x640_fp32.onnx, workspace\yolox-s_640x640_a8w8.onnx -Destination C:\temp\yolox-object\models
  Copy-Item "C:\Program Files\Advantech\EdgeAI\System\AMD_P100\VisionAI\app\runtime\object-detect\ObjectDetection.mp4" -Destination C:\temp\yolox-object
  ```

## Step 2. Run

* Set the Python of the AMD P100 SDK
  ```
  cd C:\temp\yolox-object
  $sdkPython = "C:\Program Files\Advantech\EdgeAI\System\AMD_P100\SDK\miniconda3\envs\ryzen-ai-1.9.0\python.exe"
  ```

#### Run on CPU

- Run with USB Camera:
  ```
  & $sdkPython object_detect.py --device cpu 0
  ```

- Run with Video File:
  ```
  & $sdkPython object_detect.py --device cpu ObjectDetection.mp4
  ```
- Result
  ![CPU Demo](../../../assets/p100-yolox-s-cpu.png)

#### Run on iGPU

- Run with USB Camera:
  ```
  & $sdkPython object_detect.py --device igpu 0
  ```

- Run with Video File:
  ```
  & $sdkPython object_detect.py --device igpu ObjectDetection.mp4
  ```
- Result
  ![iGPU Demo](../../../assets/p100-yolox-s-igpu.png)

#### Run on NPU

> The first run compiles the model into `cache\npu` (about a minute); later runs reuse it.

- Run with USB Camera:
  ```
  & $sdkPython object_detect.py --device npu 0
  ```

- Run with Video File:
  ```
  & $sdkPython object_detect.py --device npu ObjectDetection.mp4
  ```
- Result
  ![NPU Demo](../../../assets/p100-yolox-s-npu.png)
