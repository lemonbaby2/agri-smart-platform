#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""扩展农业检测模型注册表。

不改动原 4 作物模型的 manifest，避免回归；新增模型用独立注册表，
统一走 onnx_engine.OnnxModel（与 ultralytics.predict 同接口）。
"""
import os
from pathlib import Path

from onnx_engine import OnnxModel

BASE = Path(__file__).resolve().parent
ONNX_DIR = BASE / "model_onnx"

# 模型 -> 类别中文名与类型（type 用于前端着色/处置建议分组）
EXTRA_MODELS = {
    "StrawDet-YOLO.onnx": {
        "label": "草莓12类（病害/虫害/缺素）",
        "names": {
            0: "ripe", 1: "unripe", 2: "flower", 3: "snake_eye",
            4: "powdery_mildew", 5: "gray_mold", 6: "anthracnose",
            7: "blight", 8: "pest", 9: "Ca", 10: "Fe", 11: "K_P",
        },
        "cn": {
            "ripe": ("成熟果实", "growth"), "unripe": ("未熟果实", "growth"),
            "flower": ("花朵", "growth"), "snake_eye": ("蛇眼病", "fungal"),
            "powdery_mildew": ("白粉病", "fungal"), "gray_mold": ("灰霉病", "fungal"),
            "anthracnose": ("炭疽病", "fungal"), "blight": ("疫病", "fungal"),
            "pest": ("虫害", "pest"), "Ca": ("缺钙", "deficiency"),
            "Fe": ("缺铁", "deficiency"), "K_P": ("缺钾/磷", "deficiency"),
        },
        "source": "github.com/Ethan-ai637/Strawberry_12-dataset (AGPL-3.0)",
    },
    "sugarcane_yolov8.onnx": {
        "label": "甘蔗虫害检测",
        "names": {0: "insect"},
        "cn": {"insect": ("虫害", "pest")},
        "source": "github.com/Nith2005/Sugarcane-Disease-Detection",
    },
    "tomato10_best.onnx": {
        "label": "番茄10类病害/虫害",
        "names": {
            0: "healthy", 1: "early_blight", 2: "late_blight", 3: "leaf_mold",
            4: "bacterial_spot", 5: "septoria_leaf_spot", 6: "target_spot",
            7: "tomato_mosaic_virus", 8: "yellow_leaf_curl_virus", 9: "spider_mites",
        },
        "cn": {
            "healthy": ("健康", "healthy"), "early_blight": ("早疫病", "fungal"),
            "late_blight": ("晚疫病", "fungal"), "leaf_mold": ("叶霉病", "fungal"),
            "bacterial_spot": ("细菌性斑点病", "bacterial"),
            "septoria_leaf_spot": ("叶斑病", "fungal"), "target_spot": ("靶斑病", "fungal"),
            "tomato_mosaic_virus": ("花叶病毒病", "viral"),
            "yellow_leaf_curl_virus": ("黄化曲叶病毒病", "viral"),
            "spider_mites": ("红蜘蛛（虫害）", "pest"),
        },
        "source": "github.com/Clzncy/cxy-tomato-yolo",
    },
}

_cache = {}


def available():
    """云端沙盒不含 ONNX 权重（体积限制），检测走 /api/extra/* 代理到 Jetson。"""
    cloud_proxy = os.environ.get("AGRI_CLOUD_PROXY", "").lower() in ("1", "true", "yes")
    out = []
    for fn, cfg in EXTRA_MODELS.items():
        p = ONNX_DIR / fn
        local = p.exists()
        out.append({"file": fn, "label": cfg["label"], "classes": len(cfg["names"]),
                    "deployed": local or cloud_proxy,
                    "via_proxy": bool(cloud_proxy and not local),
                    "size": p.stat().st_size if local else 0,
                    "source": cfg["source"]})
    return out


def get_extra(filename):
    if filename not in EXTRA_MODELS:
        raise ValueError(f"未知扩展模型：{filename}")
    if filename in _cache:
        return _cache[filename]
    p = ONNX_DIR / filename
    if not p.exists():
        raise FileNotFoundError(f"权重未部署：{p}")
    cfg = EXTRA_MODELS[filename]
    _cache[filename] = OnnxModel(p, cfg["names"], 640, square=True)
    return _cache[filename]


def describe(filename, cls_name):
    cfg = EXTRA_MODELS.get(filename, {})
    cn, typ = cfg.get("cn", {}).get(cls_name, (cls_name, "unknown"))
    return cn, typ


def detect(filename, img_bgr, conf=0.35):
    """返回标准化检测项列表。"""
    model = get_extra(filename)
    res = model.predict(img_bgr, imgsz=640, conf=conf, verbose=False, device="cpu")[0]
    dets, boxes = [], []
    for b in res.boxes:
        cid = int(b.cls.item())
        raw = res.names.get(cid, str(cid))
        cn, typ = describe(filename, raw)
        cf = float(b.conf.item())
        x1, y1, x2, y2 = [float(v) for v in b.xyxy[0].tolist()]
        dets.append({"class": raw, "name_cn": cn, "type": typ,
                     "confidence": round(cf, 4),
                     "box": [round(x1, 1), round(y1, 1), round(x2, 1), round(y2, 1)],
                     "model": filename})
        boxes.append((x1, y1, x2, y2))
    dets.sort(key=lambda d: -d["confidence"])
    return dets, boxes
