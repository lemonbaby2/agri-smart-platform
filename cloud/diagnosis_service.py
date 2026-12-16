# encoding: utf-8
"""
作物生长状态诊断服务
====================

职责：一张作物照片进，结构化诊断出。

输出四层证据：
  1. 病害识别   —— YOLO 检测病斑位置 + 类别 + 置信度（4 作物 23 类）
  2. 生长状态   —— 叶色统计（黄化率 / 褐变率 / 绿度指数）+ 病斑面积占比 + 健康分
  3. 营养障碍   —— 基于叶色空间分布的缺素推断（缺氮/钾/镁/铁/钙/锌）
  4. 环境交叉验证 —— 结合温湿度传感器数据判定风险区间

再按知识库输出可执行防治措施（药剂 / 剂量 / 安全间隔期 / 农事操作）。

对外接口与 backend/CropAnalysisController 对齐：
  GET  /api/health
  GET  /api/models
  POST /api/detect/disease     file, crop_type, conf
  POST /api/detect/ripeness    file
  POST /api/detect/both        file, crop_type, conf
  POST /api/diagnose           file, crop_type(optional), conf, temp, humidity
"""
import io
import json
import os
import threading
import time
import traceback
from pathlib import Path

import cv2
import numpy as np
from flask import Flask, Response, jsonify, request
from PIL import Image

BASE = Path(__file__).resolve().parent
MODEL_DIR = BASE / "model"
KB_PATH = BASE.parent / "knowledge" / "disease_kb.json"

# 作物 -> 权重文件
CROP_MODELS = {
    "tomato": "tomato_best.pt",
    "corn": "corn_best.pt",
    "rice": "rice_best.pt",
    "strawberry": "strawberry_best.pt",
}
RIPENESS_MODEL = "ripeness_best.pt"

# 严重度阈值（病斑面积占叶片面积的比例）
SEVERITY_LEVELS = [(0.05, "mild", "轻度"), (0.20, "moderate", "中度")]
SEVERITY_HEAVY = ("severe", "重度")

DEFAULT_CONF = 0.5
IMGSZ = 640

# 推理后端：onnx（默认，安装包内置）| torch（开发调试用，需 ultralytics）
# 采用 ONNX Runtime 的原因：torch 目录 5.2GB（含 CUDA 库）无法随包分发，
# 而 onnxruntime CPU 版仅约 40MB，且已逐框比对与 .pt 输出完全一致（35/35）。
BACKEND = os.environ.get("VISION_BACKEND", "onnx").lower()
DEVICE = os.environ.get("VISION_DEVICE", "cpu")

app = Flask(__name__)
app.config["JSON_AS_ASCII"] = False

_model_lock = threading.Lock()
_models = {}
_kb_cache = {}


# ------------------------------------------------------------------ 基础
def ok(data, msg="ok"):
    return jsonify({"code": "200", "msg": msg, "data": data})


def err(msg, code="500"):
    return jsonify({"code": code, "msg": msg, "data": None}), 200


def load_kb():
    if not _kb_cache:
        with open(KB_PATH, encoding="utf-8") as f:
            _kb_cache.update(json.load(f))
    return _kb_cache


def get_model(name):
    """线程安全地懒加载模型（name 为 .pt 权重名，按 BACKEND 自动换后端）。"""
    if name in _models:
        return _models[name]
    with _model_lock:
        if name in _models:
            return _models[name]
        if BACKEND == "onnx":
            from onnx_engine import load_onnx
            _models[name] = load_onnx(Path(name).stem + ".onnx")
            return _models[name]

        from ultralytics import YOLO

        path = MODEL_DIR / name
        if not path.exists():
            raise FileNotFoundError(f"权重不存在：{path}")
        _models[name] = YOLO(str(path))
        return _models[name]


def read_image(storage):
    """读上传图片，兼容中文文件名与 EXIF 旋转。"""
    raw = storage.read()
    buf = np.frombuffer(raw, dtype=np.uint8)
    img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    if img is None:
        # 退化路径：PIL 兜底（部分 CMYK / 16bit 图 cv2 读不了）
        pil = Image.open(io.BytesIO(raw)).convert("RGB")
        img = cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)
    return img


# ------------------------------------------------------------------ 生长状态
def analyze_growth(img_bgr, lesion_boxes=None):
    """
    叶色与长势的定量分析。

    思路：在 HSV 空间切出绿 / 黄 / 褐三类叶片像素，按空间分布判断
    是"整体缺素"还是"局部病斑"，而不是简单看平均颜色。
    """
    h, w = img_bgr.shape[:2]
    hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)
    H, S, V = hsv[:, :, 0].astype(np.int16), hsv[:, :, 1].astype(np.int16), hsv[:, :, 2].astype(np.int16)

    # OpenCV 的 H 取值 0~179
    green = (H >= 35) & (H <= 85) & (S >= 40) & (V >= 40)
    yellow = (H >= 20) & (H <= 34) & (S >= 40) & (V >= 60)
    brown = (H >= 5) & (H <= 19) & (S >= 40) & (V >= 25)

    leaf = green | yellow | brown
    leaf_px = int(leaf.sum())
    total_px = int(h * w)

    if leaf_px < total_px * 0.02:
        # 叶片占比过低：可能不是作物特写
        return {
            "status": "unknown",
            "status_cn": "画面中叶片占比过低",
            "note": "建议让叶片占画面 50% 以上，光照均匀、避免逆光与强反光",
            "green_ratio": 0.0,
            "yellow_ratio": 0.0,
            "brown_ratio": 0.0,
            "lesion_ratio": 0.0,
            "health_score": None,
            "leaf_cover": round(leaf_px / total_px, 4),
        }

    g = float(green.sum()) / leaf_px
    y = float(yellow.sum()) / leaf_px
    br = float(brown.sum()) / leaf_px

    # 上下半区黄化对比：下半（老叶）显著更黄 -> 缺氮特征
    half = h // 2
    y_top = float(yellow[:half].sum()) / max(1, int(leaf[:half].sum()))
    y_bottom = float(yellow[half:].sum()) / max(1, int(leaf[half:].sum()))

    # 边缘 vs 中心褐变：边缘显著更褐 -> 缺钾特征
    margin = max(2, int(min(h, w) * 0.12))
    edge_mask = np.zeros((h, w), bool)
    edge_mask[:margin, :] = edge_mask[-margin:, :] = True
    edge_mask[:, :margin] = edge_mask[:, -margin:] = True
    b_edge = float(brown[edge_mask].sum()) / max(1, int(leaf[edge_mask].sum()))
    b_center = float(brown[~edge_mask].sum()) / max(1, int(leaf[~edge_mask].sum()))

    # 病斑面积：框只负责定位，不能拿矩形面积当病斑面积（否则框内健康组织全被算进去）。
    # 正确做法：统计落在检测框内、且属于黄/褐变的像素，再除以叶片像素。
    lesion_ratio = 0.0
    if lesion_boxes:
        boxmask = np.zeros((h, w), np.uint8)
        for x1, y1, x2, y2 in lesion_boxes:
            cv2.rectangle(boxmask, (int(x1), int(y1)), (int(x2), int(y2)), 1, -1)
        boxmask = boxmask.astype(bool)
        lesion_px = int(((yellow | brown) & boxmask).sum())
        lesion_ratio = lesion_px / leaf_px

    # 健康分：黄化 / 褐变 / 病斑三者加权扣分
    score = 100.0 - y * 60.0 - br * 80.0 - lesion_ratio * 100.0
    score = max(0.0, min(100.0, score))

    if score >= 85:
        status, status_cn = "healthy", "长势良好"
    elif score >= 70:
        status, status_cn = "subhealthy", "轻度异常"
    elif score >= 50:
        status, status_cn = "stressed", "明显异常"
    else:
        status, status_cn = "poor", "严重受损"

    return {
        "status": status,
        "status_cn": status_cn,
        "green_ratio": round(g, 4),
        "yellow_ratio": round(y, 4),
        "brown_ratio": round(br, 4),
        "lesion_ratio": round(lesion_ratio, 4),
        "leaf_cover": round(leaf_px / total_px, 4),
        "health_score": round(score, 1),
        "yellow_top": round(y_top, 4),
        "yellow_bottom": round(y_bottom, 4),
        "brown_edge": round(b_edge, 4),
        "brown_center": round(b_center, 4),
        "exg_index": round(float((2 * img_bgr[:, :, 1].astype(np.float32)
                                  - img_bgr[:, :, 2].astype(np.float32)
                                  - img_bgr[:, :, 0].astype(np.float32)).mean()) / 255.0, 4),
    }


def infer_deficiency(growth):
    """按叶色空间分布推断疑似缺素。返回 (key, 置信度, 依据) 或 None。"""
    if not growth or growth.get("status") == "unknown":
        return None

    y = growth["yellow_ratio"]
    br = growth["brown_ratio"]
    y_top, y_bot = growth["yellow_top"], growth["yellow_bottom"]
    b_edge, b_ctr = growth["brown_edge"], growth["brown_center"]

    # 老叶（下半）显著更黄 -> 缺氮
    if y >= 0.18 and y_bot > y_top * 1.35:
        return ("nitrogen", min(0.90, 0.45 + y), f"下部老叶黄化率 {y_bot:.0%} 明显高于上部 {y_top:.0%}")

    # 叶缘褐化显著高于中心 -> 缺钾
    if br >= 0.10 and b_edge > max(0.02, b_ctr * 1.6):
        return ("potassium", min(0.85, 0.45 + br), f"叶缘褐变率 {b_edge:.0%} 高于叶心 {b_ctr:.0%}")

    # 整体黄化但叶脉保绿（黄色分散、绿色仍占主导）-> 缺镁
    if y >= 0.22 and growth["green_ratio"] >= 0.45:
        return ("magnesium", min(0.75, 0.40 + y), "脉间黄化但绿色叶脉保留，呈网状黄化")

    # 大面积浅黄、绿度极低 -> 缺氮（不分层时兜底）
    if y >= 0.30 and growth["green_ratio"] < 0.55:
        return ("nitrogen", min(0.70, 0.35 + y), "整体绿度偏低、黄化面积大")
    return None


# ------------------------------------------------------------------ 病害推理
def run_disease(img_bgr, crop, conf):
    """跑指定作物的病害检测，返回标准化结果。"""
    kb = load_kb()
    meta = kb["crops"].get(crop)
    if not meta:
        raise ValueError(f"不支持的作物：{crop}")

    model = get_model(CROP_MODELS[crop])
    t0 = time.time()
    res = model.predict(img_bgr, imgsz=IMGSZ, conf=conf, verbose=False, device=DEVICE)[0]
    elapsed = int((time.time() - t0) * 1000)

    names = res.names
    dets = []
    boxes = []
    for b in res.boxes:
        cls_id = int(b.cls.item())
        cls_name = names[cls_id] if isinstance(names, dict) else names[cls_id]
        x1, y1, x2, y2 = [float(v) for v in b.xyxy[0].tolist()]
        cf = float(b.conf.item())
        info = meta["diseases"].get(cls_name) or {}
        dets.append({
            "class": cls_name,
            "name_cn": info.get("name_cn") or cls_name,
            "type": info.get("type", "unknown"),
            "confidence": round(cf, 4),
            "box": [round(x1, 1), round(y1, 1), round(x2, 1), round(y2, 1)],
        })
        boxes.append((x1, y1, x2, y2))

    dets.sort(key=lambda d: -d["confidence"])
    return dets, boxes, elapsed


def collect_crops(img_bgr, conf):
    """未指定作物时，跑全部 4 个模型，按最高置信度判定作物。"""
    kb = load_kb()
    best = None
    for crop in CROP_MODELS:
        try:
            dets, boxes, ms = run_disease(img_bgr, crop, conf)
        except Exception:
            continue
        if not dets:
            continue
        top = dets[0]["confidence"]
        if best is None or top > best[1]:
            best = (crop, top, dets, boxes, ms)
    if not best:
        return None, [], [], 0
    crop, _, dets, boxes, ms = best
    return crop, dets, boxes, ms


def severity_of(growth, dets):
    """严重度：优先用病斑面积比，其次用最高置信度。"""
    if not dets:
        return {"level": "none", "level_cn": "未检出病害", "ratio": 0.0}
    ratio = growth.get("lesion_ratio") or 0.0
    if ratio < SEVERITY_LEVELS[0][0]:
        lv, cn = SEVERITY_LEVELS[0][1], SEVERITY_LEVELS[0][2]
    elif ratio < SEVERITY_LEVELS[1][0]:
        lv, cn = SEVERITY_LEVELS[1][1], SEVERITY_LEVELS[1][2]
    else:
        lv, cn = SEVERITY_HEAVY
    return {"level": lv, "level_cn": cn, "ratio": round(ratio, 4)}


def env_assessment(temp, humidity):
    """温湿度 -> 病害风险区间判定。"""
    if temp is None and humidity is None:
        return None
    kb = load_kb()
    hits = []
    for rule in kb.get("environment_rules", []):
        w = rule["when"]
        if "humidity_gt" in w and (humidity is None or humidity <= w["humidity_gt"]):
            continue
        if "humidity_lt" in w and (humidity is None or humidity >= w["humidity_lt"]):
            continue
        if "temp_gt" in w and (temp is None or temp <= w["temp_gt"]):
            continue
        if "temp_range" in w:
            lo, hi = w["temp_range"]
            if temp is None or not (lo <= temp <= hi):
                continue
        hits.append({"id": rule["id"], "implies": rule["implies"], "advice": rule["advice"]})
    return {"temp": temp, "humidity": humidity, "matched": hits} if hits else {
        "temp": temp, "humidity": humidity, "matched": [],
        "advice": "当前温湿度未落入高发病害区间。"
    }


def build_diagnosis(crop, dets, boxes, growth, deficiency, env):
    """组装最终诊断 + 可执行措施。"""
    kb = load_kb()
    meta = kb["crops"][crop]
    primary = None
    if dets:
        top = dets[0]
        info = meta["diseases"].get(top["class"]) or {}
        primary = dict(info, **{"class": top["class"], "confidence": top["confidence"]})

    sev = severity_of(growth, dets)
    actions = []      # 今天就要做的
    chemical = []     # 药剂方案
    cultural = []     # 农事管理
    prevention = []   # 预防

    # 模型是否包含"健康"类别
    has_healthy_cls = any(v.get("type") == "none" for v in (meta.get("diseases") or {}).values())

    if dets:
        if primary.get("type") == "none":
            actions.append("检出作物健康，无病害迹象；维持现有水肥与通风管理即可")
        else:
            m = primary.get("measures") or {}
            actions += m.get("immediate") or []
            chemical += [dict(c, for_class=primary["class"]) for c in (m.get("chemical") or [])]
            cultural += m.get("cultural") or []
            prevention += m.get("prevention") or []
            if sev["level"] == "severe":
                actions.insert(0, "病情已达重度（病斑占叶片 %d%%），建议立即全田施药并隔离病区；重病株可考虑拔除以保住群体" % round(sev["ratio"] * 100))
    else:
        # 无检出：分两种情况给结论，不含糊
        score = growth.get("health_score")
        if score is not None and score >= 80:
            if has_healthy_cls:
                actions.append("未检出已知病害，且叶色指标正常，判为健康。维持现有管理即可")
            else:
                actions.append("未检出已知病害，叶色指标正常。注意：%s模型未收录健康类别，此为基于叶色的推断，建议每周人工复核一次" % meta["name_cn"])
        else:
            actions.append("未检出已知病害，但叶色指标异常（健康指数 %s），存在漏检或营养障碍可能，建议人工复核叶片正反面并排查缺素" % score)
            prevention.append("拍摄时让病斑占画面更大部分、光线均匀，可显著提高检出率")

    deficiency_out = None
    if deficiency:
        dk, dconf, dbasis = deficiency
        d = (kb.get("deficiency") or {}).get("disorders", {}).get(dk)
        if d:
            dm = d.get("measures") or {}
            lesion = growth.get("lesion_ratio") or 0.0
            # 关键约束：病斑本身就是黄化/褐化，会与缺素特征混淆。
            # 检出病害且病斑面积大时，缺素结论只能作为次要参考，不能并列给农户。
            disturbed = bool(dets) and primary and primary.get("type") not in (None, "none") and lesion >= 0.10
            if disturbed:
                actions.append(
                    "叶面已检出%s、病斑占叶片 %d%%，其黄化会干扰缺素判定；"
                    "下面这条缺素结论仅供参考，请另取健康叶片复查后再定" % (primary.get("name_cn"), round(lesion * 100))
                )
                dconf = dconf * 0.5
            actions += [f"疑似{d['name_cn']}：{d['symptom']}"] + (dm.get("immediate") or [])
            cultural += dm.get("cultural") or []
            prevention += dm.get("prevention") or []
            deficiency_out = {
                "key": dk,
                "name_cn": d.get("name_cn"),
                "confidence": round(dconf, 3),
                "basis": dbasis,
                "disturbed_by_disease": bool(disturbed),
            }

    env_advice = []
    if env:
        for h in env.get("matched") or []:
            env_advice.append(h["advice"])

    # 去重但保留顺序
    def uniq(seq):
        seen, out = set(), []
        for s in seq:
            if s and s not in seen:
                seen.add(s)
                out.append(s)
        return out

    return {
        "primary": primary,
        "health_conclusion": (
            "diseased" if (primary and primary.get("type") not in (None, "none"))
            else ("healthy" if (dets and primary and primary.get("type") == "none")
                  else ("healthy" if (not dets and (growth.get("health_score") or 0) >= 80) else "uncertain"))
        ),
        "severity": sev,
        "plan": {
            "immediate": uniq(actions),
            "chemical": chemical,
            "cultural": uniq(cultural),
            "prevention": uniq(prevention),
        },
        "deficiency": deficiency_out,
        "environment": env,
        "environment_advice": uniq(env_advice),
        "model_note": None if has_healthy_cls else f"{meta['name_cn']}模型未收录健康类别，健康结论由叶色指标推断",
    }


# ------------------------------------------------------------------ 路由
@app.route("/api/health", methods=["GET"])
def health():
    return ok({
        "status": "up",
        "service": "crop-diagnosis",
        "crops": list(CROP_MODELS.keys()),
        "loaded_models": list(_models.keys()),
        "kb_version": load_kb().get("version"),
    })


@app.route("/api/kb", methods=["GET"])
def kb_dump():
    """完整知识库导出，供 Java 侧或前端直接展示防治措施。"""
    return ok(load_kb())


@app.route("/api/models", methods=["GET"])
def models():
    kb = load_kb()
    out = []
    for key, f in CROP_MODELS.items():
        meta = kb["crops"].get(key, {})
        out.append({
            "crop": key,
            "crop_cn": meta.get("name_cn"),
            "weight": f if BACKEND != "onnx" else Path(f).stem + ".onnx",
            "classes": [{"class": k, "name_cn": v.get("name_cn"), "type": v.get("type")}
                        for k, v in (meta.get("diseases") or {}).items()],
            "class_count": len(meta.get("diseases") or {}),
        })
    return ok({"models": out, "ripeness": RIPENESS_MODEL})


def _common_args():
    conf = float(request.form.get("conf") or DEFAULT_CONF)
    conf = max(0.05, min(0.95, conf))
    crop = (request.form.get("crop_type") or "").strip().lower() or None
    return conf, crop


@app.route("/api/detect/disease", methods=["POST"])
def detect_disease():
    try:
        if "file" not in request.files:
            return err("缺少 file 参数", "400")
        conf, crop = _common_args()
        img = read_image(request.files["file"])

        if crop and crop in CROP_MODELS:
            dets, boxes, ms = run_disease(img, crop, conf)
        else:
            crop, dets, boxes, ms = collect_crops(img, conf)
            if crop is None:
                return err("未能识别作物类型，请在请求中指定 crop_type（tomato/corn/rice/strawberry）", "400")

        growth = analyze_growth(img, boxes)
        return ok({
            "crop": crop,
            "crop_cn": load_kb()["crops"][crop]["name_cn"],
            "detections": dets,
            "count": len(dets),
            "growth": growth,
            "severity": severity_of(growth, dets),
            "elapsed_ms": ms,
        })
    except Exception as e:
        traceback.print_exc()
        return err(f"检测失败：{type(e).__name__}: {e}")


@app.route("/api/detect/ripeness", methods=["POST"])
def detect_ripeness():
    try:
        if "file" not in request.files:
            return err("缺少 file 参数", "400")
        conf, _ = _common_args()
        img = read_image(request.files["file"])
        model = get_model(RIPENESS_MODEL)
        t0 = time.time()
        res = model.predict(img, imgsz=IMGSZ, conf=conf, verbose=False, device=DEVICE)[0]
        names = res.names
        dets = []
        for b in res.boxes:
            cid = int(b.cls.item())
            x1, y1, x2, y2 = [round(float(v), 1) for v in b.xyxy[0].tolist()]
            cn = names[cid] if isinstance(names, dict) else names[cid]
            dets.append({
                "class": cn,
                "name_cn": "成熟" if str(cn).lower().startswith("rip") and "un" not in str(cn).lower() else "未成熟",
                "confidence": round(float(b.conf.item()), 4),
                "box": [x1, y1, x2, y2],
            })
        ripe = sum(1 for d in dets if d["name_cn"] == "成熟")
        return ok({
            "detections": dets,
            "total": len(dets),
            "ripe": ripe,
            "unripe": len(dets) - ripe,
            "ripe_ratio": round(ripe / len(dets), 3) if dets else 0.0,
            "elapsed_ms": int((time.time() - t0) * 1000),
        })
    except Exception as e:
        traceback.print_exc()
        return err(f"成熟度检测失败：{type(e).__name__}: {e}")


@app.route("/api/detect/both", methods=["POST"])
def detect_both():
    try:
        if "file" not in request.files:
            return err("缺少 file 参数", "400")
        conf, crop = _common_args()
        img = read_image(request.files["file"])
        out = {}
        # 病害
        try:
            if crop and crop in CROP_MODELS:
                dets, boxes, ms = run_disease(img, crop, conf)
                used = crop
            else:
                used, dets, boxes, ms = collect_crops(img, conf)
            if used:
                growth = analyze_growth(img, boxes)
                out["disease"] = {
                    "crop": used, "crop_cn": load_kb()["crops"][used]["name_cn"],
                    "detections": dets, "count": len(dets),
                    "growth": growth, "severity": severity_of(growth, dets),
                    "elapsed_ms": ms,
                }
            else:
                out["disease"] = {"error": "未识别到作物类型"}
        except Exception as e:
            out["disease"] = {"error": str(e)}
        # 成熟度
        try:
            model = get_model(RIPENESS_MODEL)
            res = model.predict(img, imgsz=IMGSZ, conf=conf, verbose=False, device=DEVICE)[0]
            nm = res.names
            ds = []
            for b in res.boxes:
                cid = int(b.cls.item())
                cn = nm[cid] if isinstance(nm, dict) else nm[cid]
                ds.append({
                    "class": cn,
                    "name_cn": "成熟" if str(cn).lower().startswith("rip") and "un" not in str(cn).lower() else "未成熟",
                    "confidence": round(float(b.conf.item()), 4),
                    "box": [round(float(v), 1) for v in b.xyxy[0].tolist()],
                })
            ripe = sum(1 for d in ds if d["name_cn"] == "成熟")
            out["ripeness"] = {"detections": ds, "total": len(ds), "ripe": ripe,
                               "unripe": len(ds) - ripe,
                               "ripe_ratio": round(ripe / len(ds), 3) if ds else 0.0}
        except Exception as e:
            out["ripeness"] = {"error": str(e)}
        return ok(out)
    except Exception as e:
        traceback.print_exc()
        return err(f"双检失败：{type(e).__name__}: {e}")


@app.route("/api/diagnose", methods=["POST"])
def diagnose():
    """
    一站式诊断：病害 + 生长状态 + 缺素 + 环境交叉 + 可执行措施。
    temp / humidity 为可选的传感器读数（℃ / %）。
    """
    try:
        if "file" not in request.files:
            return err("缺少 file 参数", "400")
        conf, crop = _common_args()
        temp = request.form.get("temp")
        humidity = request.form.get("humidity")
        temp = float(temp) if temp not in (None, "") else None
        humidity = float(humidity) if humidity not in (None, "") else None

        img = read_image(request.files["file"])
        t_all = time.time()

        if crop and crop in CROP_MODELS:
            dets, boxes, ms = run_disease(img, crop, conf)
            used = crop
        else:
            used, dets, boxes, ms = collect_crops(img, conf)
            if used is None:
                return err("未能识别作物类型，请指定 crop_type（tomato/corn/rice/strawberry）", "400")

        growth = analyze_growth(img, boxes)
        deficiency = infer_deficiency(growth)
        env = env_assessment(temp, humidity)
        result = build_diagnosis(used, dets, boxes, growth, deficiency, env)

        return ok({
            "crop": used,
            "crop_cn": load_kb()["crops"][used]["name_cn"],
            "detections": dets,
            "growth": growth,
            "diagnosis": result,
            "elapsed_ms": int((time.time() - t_all) * 1000),
        })
    except Exception as e:
        traceback.print_exc()
        return err(f"诊断失败：{type(e).__name__}: {e}")


@app.after_request
def add_cors(resp):
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type,Authorization"
    resp.headers["Access-Control-Allow-Methods"] = "GET,POST,OPTIONS"
    return resp


def warmup(verbose=True):
    """
    预热：提前加载全部权重并跑一次空推理。
    安装包首次启动时若等到第一个真实请求才加载模型，用户会看到十几秒无响应，
    容易被误判为"服务坏了"，所以启动即预热。
    """
    dummy = np.full((IMGSZ, IMGSZ, 3), 128, np.uint8)
    for name in list(CROP_MODELS.values()) + [RIPENESS_MODEL]:
        try:
            t0 = time.time()
            m = get_model(name)
            m.predict(dummy, imgsz=IMGSZ, conf=0.5, verbose=False, device=DEVICE)
            if verbose:
                print(f"[crop-diagnosis] 预热 {name} OK {int((time.time()-t0)*1000)}ms", flush=True)
        except Exception as e:
            print(f"[crop-diagnosis] 预热 {name} 失败: {type(e).__name__}: {e}", flush=True)


# ------------------------------------------------------------------ 扩展模型（虫害/缺素/更多作物）
# 云端部署时由 app.py 注入：现场 Jetson 视觉服务的可达基址。
# 仅在「云端代理」模式生效；现场独立运行(5000)时为 None，避免自己代理自己。
PROXY_VISION_BASE = None


@app.route("/api/extra/models", methods=["GET"])
def extra_models():
    # 云端代理模式：优先返回现场 Jetson 的真实部署状态（deployed/size），
    # 否则前端会一直显示「未部署 0.0 MB」。失败时走本地占位，不伪装。
    if PROXY_VISION_BASE:
        try:
            import urllib.request
            url = PROXY_VISION_BASE.rstrip("/") + "/api/extra/models"
            with urllib.request.urlopen(url, timeout=20) as r:
                return Response(r.read(), mimetype="application/json")
        except Exception as e:
            print(f"[crop-diagnosis] 代理 /api/extra/models 失败，降级本地: {type(e).__name__}: {e}", flush=True)
    try:
        from extra_models import available
        models = available()
        return ok({
            "models": models,
            "mode": ("local" if any(m["deployed"] for m in models) else "proxy-required"),
            "note": ("云端未内置扩展模型权重（发布包体积限制）；"
                     "模型已部署在现场 Jetson 视觉服务，需公网可达的 AGRI_VISION_BASE 才能调用。"),
        })
    except Exception as e:
        return err(f"读取扩展模型失败：{type(e).__name__}: {e}")


@app.route("/api/extra/detect", methods=["POST"])
def extra_detect():
    """扩展检测：可指定单个 model，或留空跑全部已部署模型。"""
    if PROXY_VISION_BASE:
        try:
            import urllib.request
            body = request.get_data()
            req = urllib.request.Request(
                PROXY_VISION_BASE.rstrip("/") + "/api/extra/detect",
                data=body,
                headers={"Content-Type": request.headers.get(
                    "Content-Type", "multipart/form-data")},
                method="POST")
            with urllib.request.urlopen(req, timeout=120) as r:
                return Response(r.read(), mimetype=r.headers.get(
                    "Content-Type", "application/json"))
        except Exception as e:
            print(f"[crop-diagnosis] 代理 /api/extra/detect 失败，降级本地: {type(e).__name__}: {e}", flush=True)
    try:
        from extra_models import available, detect
        if "file" not in request.files:
            return err("缺少 file 参数", "400")
        conf = float(request.form.get("conf") or 0.35)
        conf = max(0.05, min(0.95, conf))
        model_name = (request.form.get("model") or "").strip()
        img = read_image(request.files["file"])
        deployed = [m["file"] for m in available() if m["deployed"]]
        if not deployed:
            # 云端沙盒受上传体积限制，未打包扩展模型权重（本地安装版与 Jetson 均已部署）。
            # 这里必须返回明确的 503 和可用地址，不能伪装成"模型不存在"。
            return jsonify({
                "code": "503",
                "msg": ("云端托管版受发布包体积限制，未内置扩展模型权重。"
                        "三个模型已部署在现场 Jetson 视觉服务 192.168.1.123:5000，"
                        "请在现场网络或配置 AGRI_VISION_BASE 指向公网可达地址后使用。"),
                "data": None,
            }), 503
        targets = [model_name] if model_name else deployed
        if model_name and model_name not in deployed:
            return err(f"模型未部署：{model_name}", "400")
        all_dets, boxes = [], []
        t0 = time.time()
        for name in targets:
            try:
                dets, bs = detect(name, img, conf)
                all_dets.extend(dets)
                boxes.extend(bs)
            except Exception as e:
                print(f"[extra] {name} failed: {type(e).__name__}: {e}", flush=True)
        all_dets.sort(key=lambda d: -d["confidence"])
        growth = analyze_growth(img, boxes)
        kinds = sorted({d["type"] for d in all_dets})
        return ok({
            "models_run": targets,
            "detections": all_dets,
            "count": len(all_dets),
            "kinds": kinds,
            "growth": growth,
            "severity": severity_of(growth, all_dets),
            "elapsed_ms": int((time.time() - t0) * 1000),
        })
    except Exception as e:
        traceback.print_exc()
        return err(f"扩展检测失败：{type(e).__name__}: {e}")


if __name__ == "__main__":
    port = int(os.environ.get("VISION_PORT", "5000"))
    print(f"[crop-diagnosis] 知识库 {KB_PATH}")
    print(f"[crop-diagnosis] 权重目录 {MODEL_DIR if BACKEND != 'onnx' else BASE / 'model_onnx'}")
    print(f"[crop-diagnosis] 推理后端 {BACKEND} / {DEVICE}")
    load_kb()

    if os.environ.get("VISION_WARMUP", "1") == "1":
        warmup()

    app.run(host="0.0.0.0", port=port, debug=False, threaded=True)
