# encoding: utf-8
"""
ONNX 引擎与原始 torch 权重的等价性验证。

对同一张图分别用 ultralytics(.pt) 和 onnxruntime(.onnx) 推理，
逐框比对 类别 / 置信度 / IoU，确认替换推理后端后业务结论不变。

用法：D:/Anaconda/envs/dl/python.exe verify_onnx.py
"""
import sys
from pathlib import Path

import cv2
import numpy as np

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))

from onnx_engine import load_onnx  # noqa: E402
from ultralytics import YOLO  # noqa: E402

SAMPLES = BASE.parent / "data" / "test_samples"
CROP_OF = {
    "tomato": "tomato",
    "corn": "corn",
    "strawberry": "strawberry",
    "rice": "rice",
}
CONF = 0.5
IMGSZ = 640


def iou(a, b):
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def main():
    files = sorted(SAMPLES.glob("*.jpg"))
    if not files:
        print("无测试样本")
        return 1

    pt_cache, onnx_cache = {}, {}
    total_pt = total_hit = 0
    worst = []

    for f in files:
        crop = f.name.split("_")[0]
        if crop not in CROP_OF:
            continue
        img = cv2.imdecode(np.fromfile(str(f), dtype=np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            continue

        if crop not in pt_cache:
            pt_cache[crop] = YOLO(str(BASE / "model" / f"{crop}_best.pt"))
            onnx_cache[crop] = load_onnx(f"{crop}_best.onnx")

        r_pt = pt_cache[crop].predict(img, imgsz=IMGSZ, conf=CONF, verbose=False, device="cpu")[0]
        pt_dets = []
        for b in r_pt.boxes:
            cid = int(b.cls.item())
            pt_dets.append((r_pt.names[cid], float(b.conf.item()),
                            [float(v) for v in b.xyxy[0].tolist()]))
        pt_dets.sort(key=lambda d: -d[1])

        r_on = onnx_cache[crop].predict(img, imgsz=IMGSZ, conf=CONF, verbose=False)[0]
        on_dets = []
        for b in r_on.boxes:
            cid = int(b.cls.item())
            on_dets.append((r_on.names[cid], float(b.conf.item()),
                            [float(v) for v in b.xyxy[0].tolist()]))
        on_dets.sort(key=lambda d: -d[1])

        # 逐框匹配：类别相同且 IoU>0.5
        matched = 0
        for pd in pt_dets:
            for od in on_dets:
                if pd[0] == od[0] and iou(pd[2], od[2]) > 0.5:
                    matched += 1
                    break
        total_pt += len(pt_dets)
        total_hit += matched

        dconf = ""
        if pt_dets and on_dets and pt_dets[0][0] == on_dets[0][0]:
            dconf = f" topΔconf={abs(pt_dets[0][1]-on_dets[0][1]):.4f}"
            worst.append(abs(pt_dets[0][1] - on_dets[0][1]))

        flag = "OK " if matched == len(pt_dets) == len(on_dets) and \
               (not pt_dets or pt_dets[0][0] == on_dets[0][0]) else "DIFF"
        print(f"[{flag}] {f.name:32s} torch={len(pt_dets)} onnx={len(on_dets)} "
              f"matched={matched}{dconf}"
              + (f" | top: {pt_dets[0][0]} vs {on_dets[0][0]}" if pt_dets and on_dets
                 and pt_dets[0][0] != on_dets[0][0] else ""))

    print(f"\n总框数 torch={total_pt}  一致匹配={total_hit}  "
          f"吻合率={total_hit/max(1,total_pt):.1%}")
    if worst:
        print(f"Top1 置信度最大偏差={max(worst):.4f}  平均偏差={sum(worst)/len(worst):.4f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
