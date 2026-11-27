# encoding: utf-8
"""
把 5 个 .pt 权重导出为 ONNX，供打包后的轻量运行时使用。

为什么要走 ONNX：
  本机 torch 目录 5.2GB（含 CUDA 库），无法打进安装包。
  ONNX Runtime CPU 版解压后仅约 40MB，推理更快，且不依赖 torch。
  导出后模型 classes 名称会写入 ONNX metadata 的 names 字段，运行时直接读取。

用法：D:/Anaconda/envs/dl/python.exe export_onnx.py
"""
import json
import shutil
import sys
from pathlib import Path

from ultralytics import YOLO

BASE = Path(__file__).resolve().parent
MODEL_DIR = BASE / "model"
OUT_DIR = BASE / "model_onnx"
ONNX_DIR = BASE / "model_onnx_raw"

WEIGHTS = [
    "tomato_best.pt",
    "corn_best.pt",
    "rice_best.pt",
    "strawberry_best.pt",
    "ripeness_best.pt",
]

IMGSZ = 640
OPSET = 12
# 动态宽高：ultralytics 单图推理走 rect 最小矩形（如 960x540 的图会喂 384x640），
# 静态 640x640 的 ONNX 接不了，置信度也会漂移，故导出动态轴。
DYNAMIC = True


def main():
    OUT_DIR.mkdir(exist_ok=True)
    ONNX_DIR.mkdir(exist_ok=True)
    manifest = []

    for w in WEIGHTS:
        src = MODEL_DIR / w
        if not src.exists():
            print(f"[skip] {w} 不存在")
            continue
        print(f"\n=== 导出 {w} ===", flush=True)
        model = YOLO(str(src))
        names = model.names  # {0: 'cls', ...}
        path = model.export(
            format="onnx",
            imgsz=IMGSZ,
            opset=OPSET,
            simplify=True,
            dynamic=DYNAMIC,
        )
        produced = Path(path)
        dst = OUT_DIR / (src.stem + ".onnx")
        shutil.copyfile(produced, dst)
        size_mb = round(dst.stat().st_size / 1024 / 1024, 2)
        print(f"[ok] {dst.name}  {size_mb} MB  classes={len(names)}", flush=True)

        manifest.append({
            "weight": w,
            "onnx": dst.name,
            "imgsz": IMGSZ,
            "class_count": len(names),
            "names": {str(k): v for k, v in names.items()} if isinstance(names, dict)
                     else {str(i): n for i, n in enumerate(names)},
        })

    mf = OUT_DIR / "manifest.json"
    mf.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[ok] manifest -> {mf}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
