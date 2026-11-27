# -*- coding: utf-8 -*-
"""用 PlantDoc 真实标注图交叉验证病害识别准确率"""
import json, os, time, uuid, urllib.request, glob

API = "http://127.0.0.1:5000"
CROP_OF = {"tomato": "tomato", "corn": "corn", "strawberry": "strawberry"}
EXPECT = {
    "tomato_early_blight": ("tomato", "Early Blight"),
    "tomato_late_blight": ("tomato", "Late Blight"),
    "tomato_septoria": ("tomato", "Septoria"),
    "tomato_mosaic": ("tomato", "Mosaic Virus"),
    "tomato_leaf_mold": ("tomato", "Leaf Mold"),
    "corn_gray_spot": ("corn", "gray_spot"),
    "corn_rust": ("corn", "common_rust"),
    "corn_blight": ("corn", "blight"),
    "strawberry_leaf": ("strawberry", None),
}

def post(path, fields, filepath):
    bound = uuid.uuid4().hex
    body = b""
    for k, v in fields.items():
        body += (f"--{bound}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n").encode()
    name = os.path.basename(filepath)
    body += (f"--{bound}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
             f"Content-Type: image/jpeg\r\n\r\n").encode()
    body += open(filepath, "rb").read() + b"\r\n"
    body += f"--{bound}--\r\n".encode()
    req = urllib.request.Request(API + path, data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={bound}"})
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    return json.loads(op.open(req, timeout=180).read())

rows, hit, total = [], 0, 0
for f in sorted(glob.glob("data/test_samples/*.jpg")):
    tag = os.path.basename(f).rsplit("_", 1)[0]
    crop, expect_cls = EXPECT.get(tag, (None, None))
    if not crop:
        continue
    t = time.time()
    r = post("/api/detect/disease", {"crop_type": crop, "conf": "0.35"}, f)
    d = r.get("data") or {}
    dets = d.get("detections") or []
    top = dets[0]["class"] if dets else "（无检出）"
    name = dets[0]["name_cn"] if dets else "-"
    cf = dets[0]["confidence"] if dets else 0
    ok = bool(expect_cls) and expect_cls in str(top)
    if expect_cls:
        total += 1
        hit += 1 if ok else 0
    g = d.get("growth") or {}
    rows.append((os.path.basename(f), expect_cls or "(未指定)", top, name, cf, ok,
                 g.get("health_score"), g.get("yellow_ratio"), round(time.time()-t,1)))

print(f"{'样本':34s} {'期望':16s} {'识别':16s} {'中文':12s} {'conf':>5s} {'对':>2s} {'健康分':>6s} {'黄化':>5s} {'s':>4s}")
print("-"*118)
for r in rows:
    print(f"{r[0]:34s} {str(r[1])[:16]:16s} {str(r[2])[:16]:16s} {str(r[3])[:12]:12s} {r[4]:5.2f} {'OK' if r[5] else '--':>2s} {str(r[6]):>6s} {str(r[7]):>5s} {str(r[8]):>4s}")
print("-"*118)
print(f"有期望标签的样本：{total} 张，命中 {hit} 张，命中率 {hit/total*100 if total else 0:.1f}%")
