# -*- coding: utf-8 -*-
"""PlantVillage 38 类全作物病害分类器（MobileNetV2 ONNX，14 种作物）。
模型来源：github.com/Aqillz/agrivision-crop-demo (assets/model/disease_mobilenetv2_fp32.onnx)
上游权重：huggingface.co/m3r1al/verdant-plant-model（card 报告 val acc 95.41%）
"""
import json
import threading
import time
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

BASE = Path("/home/nvidia/agri-models/plantvillage")
MODEL_PATH = BASE / "disease_mobilenetv2_fp32.onnx"
CONFIG_PATH = BASE / "config.json"

CN = {
    "Apple Scab": "苹果黑星病",
    "Apple with Black Rot": "苹果黑腐病",
    "Cedar Apple Rust": "苹果锈病（雪松-苹果锈病）",
    "Healthy Apple": "苹果健康",
    "Healthy Blueberry Plant": "蓝莓健康",
    "Cherry with Powdery Mildew": "樱桃白粉病",
    "Healthy Cherry Plant": "樱桃健康",
    "Corn (Maize) with Cercospora and Gray Leaf Spot": "玉米灰斑病",
    "Corn (Maize) with Common Rust": "玉米普通锈病",
    "Corn (Maize) with Northern Leaf Blight": "玉米大斑病",
    "Healthy Corn (Maize) Plant": "玉米健康",
    "Grape with Black Rot": "葡萄黑腐病",
    "Grape with Esca (Black Measles)": "葡萄黑麻疹病（Esca）",
    "Grape with Isariopsis Leaf Spot": "葡萄叶斑病",
    "Healthy Grape Plant": "葡萄健康",
    "Orange with Citrus Greening": "柑橘黄龙病",
    "Peach with Bacterial Spot": "桃细菌性穿孔病",
    "Healthy Peach Plant": "桃健康",
    "Bell Pepper with Bacterial Spot": "甜椒细菌性斑点病",
    "Healthy Bell Pepper Plant": "甜椒健康",
    "Potato with Early Blight": "马铃薯早疫病",
    "Potato with Late Blight": "马铃薯晚疫病",
    "Healthy Potato Plant": "马铃薯健康",
    "Healthy Raspberry Plant": "树莓健康",
    "Healthy Soybean Plant": "大豆健康",
    "Squash with Powdery Mildew": "南瓜白粉病",
    "Strawberry with Leaf Scorch": "草莓叶焦病",
    "Healthy Strawberry Plant": "草莓健康",
    "Tomato with Bacterial Spot": "番茄细菌性斑点病",
    "Tomato with Early Blight": "番茄早疫病",
    "Tomato with Late Blight": "番茄晚疫病",
    "Tomato with Leaf Mold": "番茄叶霉病",
    "Tomato with Septoria Leaf Spot": "番茄斑枯病",
    "Tomato with Spider Mites or Two-spotted Spider Mite": "番茄红蜘蛛虫害",
    "Tomato with Target Spot": "番茄靶斑病",
    "Tomato Yellow Leaf Curl Virus": "番茄黄化曲叶病毒病",
    "Tomato Mosaic Virus": "番茄花叶病毒病",
    "Healthy Tomato Plant": "番茄健康",
}
CROPS = {
    "Apple": "苹果", "Blueberry": "蓝莓", "Cherry": "樱桃", "Corn": "玉米",
    "Grape": "葡萄", "Orange": "柑橘", "Peach": "桃", "Bell Pepper": "甜椒",
    "Potato": "马铃薯", "Raspberry": "树莓", "Soybean": "大豆", "Squash": "南瓜",
    "Strawberry": "草莓", "Tomato": "番茄",
}

_lock = threading.Lock()
_sess = None
_cfg = None


def _load():
    global _sess, _cfg
    if _sess is not None:
        return _sess, _cfg
    with _lock:
        if _sess is None:
            if not MODEL_PATH.exists():
                raise FileNotFoundError(f"PlantVillage 权重未部署：{MODEL_PATH}")
            _cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            so = ort.SessionOptions()
            so.intra_op_num_threads = 2
            so.inter_op_num_threads = 1
            _sess = ort.InferenceSession(str(MODEL_PATH), sess_options=so,
                                         providers=["CPUExecutionProvider"])
    return _sess, _cfg


def _crop_of(label):
    s = label[len("Healthy "):] if label.startswith("Healthy ") else label
    for k, v in CROPS.items():
        if k in s:
            return v
    if "Apple" in s:
        return "苹果"
    return "其他"


def info():
    sess, cfg = _load()
    labels = cfg["labels"]
    return {
        "model": "disease_mobilenetv2_fp32.onnx",
        "arch": cfg.get("arch", "MobileNetV2"),
        "num_classes": len(labels),
        "crops": sorted(set(_crop_of(x) for x in labels)),
        "crop_count": len(set(_crop_of(x) for x in labels)),
        "input_size": cfg.get("input_size", 224),
        "reported_val_accuracy": 0.9541,
        "source": "github.com/Aqillz/agrivision-crop-demo / huggingface m3r1al/verdant-plant-model",
        "labels": [{"index": i, "label": x, "name_cn": CN.get(x, x), "crop_cn": _crop_of(x)}
                   for i, x in enumerate(labels)],
    }


def _preprocess(img_bgr, cfg):
    size = int(cfg.get("input_size", 224))
    short = int(cfg.get("resize_shortest_edge", 256))
    rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
    h, w = rgb.shape[:2]
    scale = short / float(min(h, w))
    nh, nw = max(short, int(round(h * scale))), max(short, int(round(w * scale)))
    resized = cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_LINEAR)
    y0 = (nh - size) // 2
    x0 = (nw - size) // 2
    crop = resized[y0:y0 + size, x0:x0 + size].astype(np.float32) / 255.0
    mean = np.array(cfg.get("mean", [0.5, 0.5, 0.5]), dtype=np.float32)
    std = np.array(cfg.get("std", [0.5, 0.5, 0.5]), dtype=np.float32)
    crop = (crop - mean) / std
    return np.ascontiguousarray(np.transpose(crop, (2, 0, 1))[None, ...].astype(np.float32))


def predict(img_bgr, topk=5):
    t0 = time.time()
    sess, cfg = _load()
    x = _preprocess(img_bgr, cfg)
    inp = sess.get_inputs()[0].name
    logits = sess.run(None, {inp: x})[0][0]
    e = np.exp(logits - np.max(logits))
    probs = e / e.sum()
    idx = np.argsort(-probs)[:max(1, min(10, int(topk)))]
    labels = cfg["labels"]
    out = []
    for i in idx:
        label = labels[int(i)]
        healthy = label.startswith("Healthy") or "Healthy" in label
        out.append({
            "index": int(i),
            "label": label,
            "name_cn": CN.get(label, label),
            "crop_cn": _crop_of(label),
            "confidence": round(float(probs[int(i)]), 4),
            "type": "healthy" if healthy else "disease",
        })
    elapsed = int((time.time() - t0) * 1000)
    return {
        "top": out,
        "primary": out[0] if out else None,
        "model": "plantvillage_mobilenetv2_38",
        "elapsed_ms": elapsed,
    }
