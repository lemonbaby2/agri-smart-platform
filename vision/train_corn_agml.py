# encoding: utf-8
"""
用 AgML 下载的玉米病害数据微调/训练分类器
==========================================

背景
----
现有 corn_best.pt 在 PlantDoc 真实样本上，把「灰斑病 Gray_Leaf_Spot」误判为
「大斑病 Blight」2/2 全错。原因不是代码 bug，而是模型能力边界：
两者都是顺叶脉的长条斑，区别在灰斑严格受叶脉限制、边缘整齐呈矩形，
大斑呈梭形、边缘不规则。检测模型在少量训练数据下难以区分。

本脚本用 AgML 拉下来的 4,187 张标注图（Blight / Common_Rust /
Gray_Leaf_Spot / Healthy）训练一个 YOLOv8 分类器，作为**二次校验器**：
当检测模型给出 blight 且分类器高置信度判为 Gray_Leaf_Spot 时，纠正结论。

数据来源
--------
agml.data.download_public_dataset('corn_maize_leaf_disease')
落盘位置：<repo>/data/agml/corn/corn_maize_leaf_disease/{类别}/

用法
----
    /d/Anaconda/envs/dl/python.exe train_corn_agml.py            # 训练
    /d/Anaconda/envs/dl/python.exe train_corn_agml.py --eval-only # 仅评估当前模型
"""
import argparse
import shutil
from pathlib import Path

BASE = Path(__file__).resolve().parent
DATA_SRC = BASE.parent / "data" / "agml" / "corn" / "corn_maize_leaf_disease"
DATASET = BASE.parent / "data" / "corn_cls"
OUT = BASE / "runs" / "corn_cls"

# AgML 目录名 -> 我们的类别名（与 disease_kb.json 对齐）
CLASS_MAP = {
    "Blight": "blight",
    "Common_Rust": "common_rust",
    "Gray_Leaf_Spot": "gray_spot",
    "Healthy": "health",
}
SPLIT = (0.8, 0.1, 0.1)


def build_dataset(force=False):
    """把 AgML 的按类目录整理成 YOLO 分类格式：train/val/test/<class>/*.jpg"""
    if not DATA_SRC.exists():
        raise SystemExit(f"数据不存在：{DATA_SRC}\n请先运行：\n"
                         f"  from agml.data import download_public_dataset\n"
                         f"  download_public_dataset('corn_maize_leaf_disease', location='{DATA_SRC.parent}')")
    if DATASET.exists() and not force:
        n = sum(1 for _ in DATASET.rglob("*.*"))
        print(f"数据集已存在（{n} 个文件），跳过整理。加 --force 可重建。")
        return DATASET

    if DATASET.exists():
        shutil.rmtree(DATASET)
    stats = {}
    for src_dir, cls in CLASS_MAP.items():
        d = DATA_SRC / src_dir
        if not d.exists():
            print(f"  跳过 {src_dir}（目录不存在）")
            continue
        files = sorted([p for p in d.iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png")])
        n = len(files)
        n_tr = int(n * SPLIT[0])
        n_va = int(n * SPLIT[1])
        for i, p in enumerate(files):
            split = "train" if i < n_tr else ("val" if i < n_tr + n_va else "test")
            dst = DATASET / split / cls
            dst.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dst / p.name)
        stats[cls] = n
        print(f"  {src_dir:16s} -> {cls:12s} {n:5d} 张")
    print(f"总计 {sum(stats.values())} 张 -> {DATASET}")
    return DATASET


def train():
    from ultralytics import YOLO
    build_dataset()
    model = YOLO("yolov8s-cls.pt")
    r = model.train(
        data=str(DATASET),
        epochs=40,
        imgsz=320,          # 分类任务 320 足够，CPU 也能跑
        batch=32,
        device="cpu",       # 本机 GPU 为 sm_120，当前 PyTorch 不支持
        patience=10,
        project=str(OUT),
        name="v1",
        exist_ok=True,
    )
    print("训练完成，最佳权重：")
    best = OUT / "v1" / "weights" / "best.pt"
    print(" ", best)
    metrics = r.results_dict if hasattr(r, "results_dict") else {}
    for k, v in metrics.items():
        print(f"  {k}: {v}")
    return best


def evaluate(weights=None):
    """在 test 集上评估，输出每类准确率与灰斑/大斑的混淆情况。"""
    from ultralytics import YOLO
    w = weights or (OUT / "v1" / "weights" / "best.pt")
    if not Path(w).exists():
        raise SystemExit(f"权重不存在：{w}，请先训练")
    model = YOLO(str(w))
    r = model.val(data=str(DATASET), split="test", imgsz=320, device="cpu")
    print("=== 分类器 test 集结果 ===")
    print(f"  top1: {r.top1:.4f}  top5: {r.top5:.4f}")
    names = model.names
    cm = getattr(r, "confusion_matrix", None)
    if cm is not None and hasattr(cm, "matrix"):
        m = cm.matrix
        print("\n=== 混淆矩阵（行=真实，列=预测）===")
        print("        " + "".join(f"{names[j][:10]:>12s}" for j in range(len(names))))
        for i in range(len(names)):
            row = "".join(f"{int(m[i][j]):12d}" for j in range(len(names)))
            print(f"{names[i][:8]:8s}{row}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--eval-only", action="store_true")
    ap.add_argument("--rebuild", action="store_true")
    ap.add_argument("--weights", default=None)
    a = ap.parse_args()
    if a.rebuild:
        build_dataset(force=True)
    if a.eval_only:
        evaluate(a.weights)
    else:
        train()
