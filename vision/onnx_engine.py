# encoding: utf-8
"""
ONNX Runtime 推理引擎
=====================

为什么需要这一层：
  原始实现依赖 ultralytics + torch，本机 torch 目录 5.2GB（含 CUDA 运行库），
  无法打进安装包。这里用 onnxruntime CPU 版（约 40MB）复刻 ultralytics
  的 detect 前处理 / 后处理，对外暴露与 `model.predict()` 完全一致的返回形状，
  使 diagnosis_service.py 的业务代码一行都不用改。

等价性保证（与 ultralytics YOLO.predict 对齐）：
  · letterbox: 等比缩放 + 114 灰边填充，scaleup=True
  · 通道: BGR -> RGB, /255, HWC -> CHW, float32
  · 输出: (1, 4+nc, 8400) -> 转置后前 4 为 cx/cy/w/h（输入尺度像素），其余为各类分数
  · NMS: IoU 0.7, class-aware（与 ultralytics 默认一致）
  · 坐标: 去 pad、除 scale，还原到原图并裁剪到图内
"""
import json
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

BASE = Path(__file__).resolve().parent
ONNX_DIR = BASE / "model_onnx"

# 线程数：留 2 核给 Java / 数据库，避免抢 CPU
_NUM_THREADS = 4


# ------------------------------------------------------------------ 返回结构
class _Tensor:
    """模拟 torch.Tensor 的最小接口，让业务代码里的 .item()/.tolist() 继续可用。"""

    __slots__ = ("_v",)

    def __init__(self, v):
        self._v = np.asarray(v)

    def item(self):
        return self._v.item()

    def tolist(self):
        return self._v.tolist()

    def __len__(self):
        return len(self._v)

    def __getitem__(self, i):
        return _Tensor(self._v[i])

    def __iter__(self):
        for x in self._v:
            yield _Tensor(x)


class _Box:
    """模拟 ultralytics 的 Boxes 单个元素。"""

    __slots__ = ("cls", "conf", "xyxy")

    def __init__(self, cls_id, conf, xyxy):
        self.cls = _Tensor([cls_id])
        self.conf = _Tensor([conf])
        self.xyxy = _Tensor([xyxy])


class _Result:
    __slots__ = ("names", "boxes")

    def __init__(self, names, boxes):
        self.names = names
        self.boxes = boxes


# ------------------------------------------------------------------ 前处理
def letterbox(img, new_size=640, color=(114, 114, 114), stride=32):
    """
    等比缩放 + 灰边填充，返回 (图, 缩放比, 左填充, 上填充)。

    auto/rect 行为：ultralytics 在单图推理时走 rect=True，只把宽高补到 stride(32)
    的整数倍（最小矩形），而不是强行补成 640x640 正方形。必须复刻这一点，
    否则非正方形图片的缩放尺度会与原始 .pt 推理不一致，导致置信度漂移。
    """
    h, w = img.shape[:2]
    r = min(new_size / h, new_size / w)          # scaleup=True：小图也会放大
    nw, nh = int(round(w * r)), int(round(h * r))
    if (nw, nh) != (w, h):
        img = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_LINEAR)

    dw, dh = new_size - nw, new_size - nh
    dw, dh = dw % stride, dh % stride            # minimum rectangle
    dw, dh = dw / 2, dh / 2

    top, bottom = int(round(dh - 0.1)), int(round(dh + 0.1))
    left, right = int(round(dw - 0.1)), int(round(dw + 0.1))
    out = cv2.copyMakeBorder(img, top, bottom, left, right, cv2.BORDER_CONSTANT, value=color)
    return out, r, left, top


def preprocess(img, size=640):
    lb, r, pad_x, pad_y = letterbox(img, size)
    rgb = cv2.cvtColor(lb, cv2.COLOR_BGR2RGB)
    x = rgb.astype(np.float32) / 255.0
    x = np.ascontiguousarray(x.transpose(2, 0, 1)[None])
    return x, r, pad_x, pad_y


# ------------------------------------------------------------------ 后处理
def _nms(boxes_xywh, scores, iou_thres=0.7):
    """class-aware NMS，返回保留索引。boxes 为 xywh（像素）。"""
    if len(boxes_xywh) == 0:
        return []
    x1 = boxes_xywh[:, 0] - boxes_xywh[:, 2] / 2
    y1 = boxes_xywh[:, 1] - boxes_xywh[:, 3] / 2
    x2 = boxes_xywh[:, 0] + boxes_xywh[:, 2] / 2
    y2 = boxes_xywh[:, 1] + boxes_xywh[:, 3] / 2
    areas = np.maximum(0, x2 - x1) * np.maximum(0, y2 - y1)
    order = scores.argsort()[::-1]
    keep = []
    while order.size > 0:
        i = order[0]
        keep.append(int(i))
        if order.size == 1:
            break
        rest = order[1:]
        xx1 = np.maximum(x1[i], x1[rest])
        yy1 = np.maximum(y1[i], y1[rest])
        xx2 = np.minimum(x2[i], x2[rest])
        yy2 = np.minimum(y2[i], y2[rest])
        inter = np.maximum(0.0, xx2 - xx1) * np.maximum(0.0, yy2 - yy1)
        iou = inter / np.maximum(1e-9, areas[i] + areas[rest] - inter)
        order = rest[iou <= iou_thres]
    return keep


def postprocess(out, names, conf, r, pad_x, pad_y, img_shape, iou_thres=0.7, max_det=300):
    """把 (1, 4+nc, N) 原始输出解成 _Box 列表。"""
    pred = np.asarray(out)
    if pred.ndim == 3:
        pred = pred[0]
    if pred.shape[0] < pred.shape[1]:      # (4+nc, N) -> (N, 4+nc)
        pred = pred.T

    nc = len(names)
    boxes = pred[:, :4]
    cls_scores = pred[:, 4:4 + nc]
    if cls_scores.size == 0:
        return []

    cls_ids = cls_scores.argmax(axis=1)
    confs = cls_scores[np.arange(len(cls_ids)), cls_ids]

    m = confs >= conf
    if not m.any():
        return []
    boxes, confs, cls_ids = boxes[m], confs[m], cls_ids[m]

    # 输入尺度 -> 原图尺度
    h, w = img_shape[:2]
    xyxy = np.empty_like(boxes)
    xyxy[:, 0] = (boxes[:, 0] - boxes[:, 2] / 2 - pad_x) / r
    xyxy[:, 1] = (boxes[:, 1] - boxes[:, 3] / 2 - pad_y) / r
    xyxy[:, 2] = (boxes[:, 0] + boxes[:, 2] / 2 - pad_x) / r
    xyxy[:, 3] = (boxes[:, 1] + boxes[:, 3] / 2 - pad_y) / r
    xyxy[:, [0, 2]] = xyxy[:, [0, 2]].clip(0, w)
    xyxy[:, [1, 3]] = xyxy[:, [1, 3]].clip(0, h)

    keep = []
    for c in np.unique(cls_ids):
        idx = np.where(cls_ids == c)[0]
        sub = np.column_stack([
            (xyxy[idx, 0] + xyxy[idx, 2]) / 2,
            (xyxy[idx, 1] + xyxy[idx, 3]) / 2,
            xyxy[idx, 2] - xyxy[idx, 0],
            xyxy[idx, 3] - xyxy[idx, 1],
        ])
        for k in _nms(sub, confs[idx], iou_thres):
            keep.append(int(idx[k]))

    keep = keep[:max_det]
    return [_Box(int(cls_ids[i]), float(confs[i]), xyxy[i].tolist()) for i in keep]


# ------------------------------------------------------------------ 模型
class OnnxModel:
    """单个 ONNX 权重，接口对齐 ultralytics.YOLO。"""

    def __init__(self, onnx_path: Path, names: dict, size: int = 640, square: bool = False):
        self.square = square
        so = ort.SessionOptions()
        so.intra_op_num_threads = _NUM_THREADS
        so.inter_op_num_threads = 1
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        so.log_severity_level = 3
        self.session = ort.InferenceSession(str(onnx_path), sess_options=so,
                                            providers=["CPUExecutionProvider"])
        self.input_name = self.session.get_inputs()[0].name
        self.names = names
        self.size = size

    def predict(self, img, imgsz=None, conf=0.5, verbose=False, device="cpu"):
        size = int(imgsz or self.size)
        if self.square:
            # 导出时固定 640x640 的模型：等比缩放后居中补成正方形，pad 两侧相等
            h, w = img.shape[:2]
            r = min(size / h, size / w)
            nw, nh = max(1, int(round(w * r))), max(1, int(round(h * r)))
            resized = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_LINEAR)
            px = (size - nw) // 2
            py = (size - nh) // 2
            canvas = np.full((size, size, 3), 114, np.uint8)
            canvas[py:py + nh, px:px + nw] = resized
            rgb = cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB)
            x = np.ascontiguousarray((rgb.astype(np.float32) / 255.0).transpose(2, 0, 1)[None])
        else:
            x, r, px, py = preprocess(img, size)
        out = self.session.run(None, {self.input_name: x})[0]
        boxes = postprocess(out, self.names, float(conf), r, px, py, img.shape)
        return [_Result(self.names, boxes)]


_MANIFEST = None


def _load_manifest():
    global _MANIFEST
    if _MANIFEST is None:
        p = ONNX_DIR / "manifest.json"
        with open(p, encoding="utf-8") as f:
            _MANIFEST = {item["onnx"]: item for item in json.load(f)}
    return _MANIFEST


def load_onnx(filename: str) -> OnnxModel:
    """filename 形如 tomato_best.onnx"""
    mf = _load_manifest()
    meta = mf.get(filename)
    if not meta:
        raise FileNotFoundError(f"ONNX 清单中缺少 {filename}")
    path = ONNX_DIR / filename
    if not path.exists():
        raise FileNotFoundError(f"ONNX 权重不存在：{path}")
    names = {int(k): v for k, v in meta["names"].items()}
    return OnnxModel(path, names, meta.get("imgsz", 640))
