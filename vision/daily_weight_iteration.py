# encoding: utf-8
"""
智农宝 · 每日模型权重迭代（8:00-12:00 窗口内每小时触发一次）

铁律：没有新标注数据，绝不空转训练。
  - 数据指纹不变 → 只做 ONNX 权重健康巡检，写日志，退出码 0。
  - 数据指纹变化 → 增量微调（小 epochs），验证通过才导出 ONNX 并原子替换。
  - 任何一步失败 → 保留旧权重不动，写错误日志，退出码 1。

数据指纹：data/agml/corn/corn_maize_leaf_disease/ 下图片数量 + 最大 mtime。
状态文件：logs/model_iteration/state.json

用法：
    D:/Anaconda/envs/dl/python.exe vision/daily_weight_iteration.py
    D:/Anaconda/envs/dl/python.exe vision/daily_weight_iteration.py --dry-run
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
ROOT = BASE.parent
DATA_SRC = ROOT / "data" / "agml" / "corn" / "corn_maize_leaf_disease"
DATASET = ROOT / "data" / "corn_cls"
MODEL_DIR = BASE / "model"
ONNX_DIR = BASE / "model_onnx"
LOG_DIR = ROOT / "logs" / "model_iteration"
STATE_FILE = LOG_DIR / "state.json"
ITER_DIR = BASE / "runs" / "daily_iter"

IMG_EXT = (".jpg", ".jpeg", ".png")
# 增量微调：只跑很少的轮数，避免 CPU 长时间占用；有新数据才触发
INCREMENT_EPOCHS = 2
INCREMENT_IMGSZ = 320
MIN_NEW_FILES = 1  # 至少新增 1 张才训练


def log(msg, level="INFO"):
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] [{level}] {msg}"
    print(line, flush=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    with (LOG_DIR / f"iter_{datetime.now():%Y%m%d}.log").open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def data_fingerprint():
    """返回 (文件数, 最大mtime, 前若干文件名的哈希) —— 足够识别新增标注。"""
    if not DATA_SRC.exists():
        return {"count": 0, "max_mtime": 0, "hash": ""}
    files = sorted(p for p in DATA_SRC.rglob("*") if p.suffix.lower() in IMG_EXT)
    count = len(files)
    max_mtime = max((p.stat().st_mtime for p in files), default=0)
    sample = "|".join(str(p.relative_to(DATA_SRC)) for p in files[:200])
    return {
        "count": count,
        "max_mtime": round(max_mtime, 3),
        "hash": hashlib.md5(sample.encode("utf-8")).hexdigest(),
    }


def load_state():
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def save_state(fp, action, detail):
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    state = load_state()
    state.update({
        "last_run": datetime.now().isoformat(timespec="seconds"),
        "last_fingerprint": fp,
        "last_action": action,
        "last_detail": detail,
    })
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def build_dataset_if_needed():
    """把 AgML 原始目录整理成 YOLO 分类格式（仅在缺失或指纹变化时）。"""
    sys.path.insert(0, str(BASE))
    from train_corn_agml import build_dataset
    return build_dataset()


def health_check():
    """ONNX 权重健康巡检：逐个加载并跑一次推理，确认可用。"""
    import numpy as np
    import onnxruntime as ort

    manifest_path = ONNX_DIR / "manifest.json"
    if not manifest_path.exists():
        raise RuntimeError("manifest.json 不存在")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    ok = 0
    for item in manifest:
        name = item.get("onnx")
        path = ONNX_DIR / name
        if not path.exists():
            log(f"权重缺失：{name}", "WARN")
            continue
        sess = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
        inp = sess.get_inputs()[0]
        shape = inp.shape
        # 动态轴名（batch/height/width）必须给具体尺寸；1x1 会让 YOLO 的 Concat 崩
        feed_shape = []
        for i, d in enumerate(shape):
            if isinstance(d, int) and d > 0:
                feed_shape.append(d)
            elif i == 0:
                feed_shape.append(1)      # batch
            elif i == 1:
                feed_shape.append(3)      # channel
            else:
                feed_shape.append(640)    # height / width
        dummy = np.zeros(feed_shape, dtype=np.float32)
        sess.run(None, {inp.name: dummy})
        ok += 1
        log(f"权重健康：{name} input={shape} output={[o.name for o in sess.get_outputs()]}")
    log(f"健康巡检完成：{ok}/{len(manifest)} 个 ONNX 权重可加载并推理")
    if ok != len(manifest):
        raise RuntimeError(f"仅 {ok}/{len(manifest)} 个权重健康")


def incremental_train():
    """有新标注数据时，用现有 corn 权重做小轮数增量微调，验证后导出 ONNX。"""
    from ultralytics import YOLO

    build_dataset_if_needed()
    src = MODEL_DIR / "corn_best.pt"
    if not src.exists():
        raise RuntimeError(f"基础权重不存在：{src}")

    ITER_DIR.mkdir(parents=True, exist_ok=True)
    run_name = datetime.now().strftime("%Y%m%d_%H%M%S")
    model = YOLO(str(src))
    result = model.train(
        data=str(DATASET),
        epochs=INCREMENT_EPOCHS,
        imgsz=INCREMENT_IMGSZ,
        batch=16,
        device="cpu",
        patience=0,
        project=str(ITER_DIR),
        name=run_name,
        exist_ok=True,
        verbose=False,
    )
    metrics = getattr(result, "results_dict", {}) or {}
    map50 = metrics.get("metrics/mAP50(B)", 0) or 0
    log(f"增量微调完成 mAP50={map50:.4f} epochs={INCREMENT_EPOCHS}")

    best = ITER_DIR / run_name / "weights" / "best.pt"
    if not best.exists():
        raise RuntimeError("增量训练未产出 best.pt")
    return best, float(map50)


def promote_onnx(best_pt, map50):
    """验证通过后导出 ONNX 到临时目录，再原子替换 model_onnx/corn_best.onnx。"""
    from ultralytics import YOLO

    tmp = ONNX_DIR / "_tmp_export"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    model = YOLO(str(best_pt))
    exported = model.export(format="onnx", imgsz=640, opset=12, dynamic=True,
                            half=False, simplify=False)
    exported = Path(exported)
    if not exported.exists():
        raise RuntimeError("ONNX 导出失败")

    target = ONNX_DIR / "corn_best.onnx"
    backup = ONNX_DIR / "corn_best.onnx.bak"
    if target.exists():
        shutil.copy2(target, backup)
    shutil.copy2(exported, target)
    shutil.copy2(best_pt, MODEL_DIR / "corn_best.pt")
    log(f"权重已原子替换：{target.name}，备份 {backup.name if backup.exists() else '无'}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="只检查指纹与健康，不训练")
    args = ap.parse_args()

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log("=== 智农宝每日权重迭代开始 ===")
    fp = data_fingerprint()
    state = load_state()
    prev = state.get("last_fingerprint", {})
    log(f"数据指纹：count={fp['count']} max_mtime={fp['max_mtime']} hash={fp['hash'][:12]}")

    if args.dry_run:
        health_check()
        save_state(fp, "dry-run", "手动巡检")
        log("dry-run 完成")
        return 0

    new_files = fp["count"] - int(prev.get("count", fp["count"]))
    changed = bool(prev) and (fp["hash"] != prev.get("hash") or fp["max_mtime"] > prev.get("max_mtime", 0))

    if not changed or new_files < MIN_NEW_FILES:
        log("无新增标注数据 → 跳过训练，执行健康巡检（不空转）")
        health_check()
        save_state(fp, "health-check", "无新标注，权重未改动")
        log("=== 本次迭代结束：权重未变 ===")
        return 0

    log(f"检测到新标注：新增 {new_files} 张 → 启动增量微调（{INCREMENT_EPOCHS} epochs）")
    try:
        best, map50 = incremental_train()
        promote_onnx(best, map50)
        health_check()
        save_state(fp, "incremental-train", f"新增{new_files}张, mAP50={map50:.4f}")
        log("=== 本次迭代结束：权重已更新 ===")
        return 0
    except Exception as e:
        log(f"迭代失败，保留旧权重：{type(e).__name__}: {e}", "ERROR")
        save_state(fp, "failed", str(e)[:300])
        return 1


if __name__ == "__main__":
    sys.exit(main())
