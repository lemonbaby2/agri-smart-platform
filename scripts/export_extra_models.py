#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 GitHub 上下载的 .pt 农业模型导出成 ONNX。

用法：
  1) 从下列仓库下载 .pt 放到本脚本同级的 extra_models/ 目录：
     - Nith2005/Sugarcane-Disease-Detection  -> sugarcane_yolov8.pt
     - Clzncy/cxy-tomato-yolo                -> tomato10_best.pt
  2) 安装依赖：pip install ultralytics "onnx<1.18" onnxslim onnxruntime
  3) python scripts/export_extra_models.py

注意：numpy 必须与 opencv 兼容（建议 1.26.4）。
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
SRC = Path(__file__).resolve().parent / "extra_models"
DST = ROOT / "vision" / "model_onnx"
DST.mkdir(parents=True, exist_ok=True)

MODELS = ["sugarcane_yolov8.pt", "tomato10_best.pt"]

try:
    from ultralytics import YOLO
except ImportError:
    sys.exit("请先安装 ultralytics：pip install ultralytics")

for name in MODELS:
    src = SRC / name
    if not src.exists():
        print(f"[skip] {name} 未下载")
        continue
    print(f"[export] {name}")
    model = YOLO(str(src))
    out = model.export(format="onnx", imgsz=640, simplify=False, opset=12)
    target = DST / (src.stem + ".onnx")
    Path(out).replace(target)
    print(f"[ ok ] {target} ({target.stat().st_size} bytes)")
