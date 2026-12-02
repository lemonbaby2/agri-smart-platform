# -*- coding: utf-8 -*-
"""
卫星影像深度视觉增强（CNN 超分辨率）

为什么需要：
    Esri World Imagery 在珠三角边缘最高只到 z18（0.55 m/px），z19 常返回
    「Map data not yet available」。要看清单条畦垄、单株果树行距，必须做超分重建，
    而不是插值放大 —— 插值只是把像素拉大，不产生任何新结构。

模型（NTIRE 超分竞赛系谱的深度网络，TensorFlow 冻结图，走 cv2.dnn_superres）：
    fsrcnn x4  41 KB   0.09 s / 256px   全图增强默认，性价比最高
    espcn  x4  100 KB  0.07 s / 256px   最快，纹理略软
    edsr   x4  38 MB   ~8 s / 256px     质量最好，只用于 ROI 精品区

工程约束：
    - OpenCV 的 dnn 读模型走 std::ifstream，Windows 下不认中文路径
      （项目根 E:\\现代信息），因此把 .pb 镜像到 %TEMP%/agri_sr_models 再加载
    - cv2.imread/imwrite 同样不认中文路径 → 统一 np.fromfile/imdecode
    - 分块推理（256×256，重叠 16 px）避免大图内存爆掉与接缝
    - 不要 setNumThreads(0)：那是「禁用并行」（getNumThreads 会变成 1），
      EDSR 会从 8 s/块 退化到 44 s/块
"""
import os
import sys

import cv2
import numpy as np

cv2.setNumThreads(max(4, min(16, (os.cpu_count() or 4))))

_HERE = os.path.dirname(os.path.abspath(__file__))
SR_HOME = os.path.abspath(os.path.join(_HERE, "..", "..", "_tools", "sr", "dl"))
MODELS = {
    "fsrcnn": (os.path.join(SR_HOME, "FSRCNN_Tensorflow-master", "models", "FSRCNN_x4.pb"), 4),
    "espcn": (os.path.join(SR_HOME, "TF-ESPCN-master", "export", "ESPCN_x4.pb"), 4),
    "edsr": (os.path.join(SR_HOME, "EDSR_Tensorflow-master", "models", "EDSR_x4.pb"), 4),
}
DEFAULT_MODEL = "fsrcnn"
TILE = 256
PAD = 16

_cache = {}


def imread_u(path):
    buf = np.fromfile(path, dtype=np.uint8)
    if buf.size == 0:
        raise IOError("读取失败或空文件: %s" % path)
    return cv2.imdecode(buf, cv2.IMREAD_COLOR)


def imwrite_u(path, img):
    ext = os.path.splitext(path)[1] or ".png"
    ok, buf = cv2.imencode(ext, img)
    if not ok:
        raise IOError("编码失败: %s" % path)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    buf.tofile(path)
    return os.path.getsize(path)


def _ascii_path(src):
    """把含中文路径的模型镜像到纯 ASCII 临时目录（OpenCV dnn 不认中文路径）。"""
    if all(ord(c) < 128 for c in src):
        return src
    import hashlib
    import shutil
    import tempfile
    tag = hashlib.md5(src.encode("utf-8")).hexdigest()[:8]
    dst = os.path.join(tempfile.gettempdir(), "agri_sr_models",
                       "%s_%s.pb" % (os.path.splitext(os.path.basename(src))[0], tag))
    if not os.path.exists(dst):
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
    return dst


def load(model=DEFAULT_MODEL):
    if model in _cache:
        return _cache[model]
    if not hasattr(cv2, "dnn_superres"):
        raise RuntimeError("当前 cv2 无 dnn_superres（需要 opencv-contrib-python）")
    path, _ = MODELS[model]
    if not os.path.exists(path):
        raise RuntimeError("缺少模型文件: %s" % path)
    sr = cv2.dnn_superres.DnnSuperResImpl_create()
    sr.readModel(_ascii_path(path))
    sr.setModel(model, 4)
    _cache[model] = sr
    return sr


def upsample(sr, bgr):
    """分块 3 通道推理（Saafke 的权重按 RGB 训练，喂单通道会报
    "Number of input channels should be multiple of 3"）。"""
    h, w = bgr.shape[:2]
    s = 4
    out = np.zeros((h * s, w * s, 3), dtype=np.uint8)
    for y0 in range(0, h, TILE):
        for x0 in range(0, w, TILE):
            y1, x1 = min(y0 + TILE, h), min(x0 + TILE, w)
            py0, px0 = max(0, y0 - PAD), max(0, x0 - PAD)
            py1, px1 = min(h, y1 + PAD), min(w, x1 + PAD)
            up = sr.upsample(bgr[py0:py1, px0:px1])
            ty0, tx0 = (y0 - py0) * s, (x0 - px0) * s
            out[y0 * s:y1 * s, x0 * s:x1 * s] = \
                up[ty0:ty0 + (y1 - y0) * s, tx0:tx0 + (x1 - x0) * s]
    return out


def polish(bgr):
    """超分后轻度细节增强：LAB 亮度 CLAHE + 非锐化掩膜。不做重度锐化，避免振铃。"""
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    l = cv2.createCLAHE(clipLimit=1.2, tileGridSize=(8, 8)).apply(l)
    out = cv2.cvtColor(cv2.merge([l, a, b]), cv2.COLOR_LAB2BGR)
    blur = cv2.GaussianBlur(out, (0, 0), 1.2)
    return cv2.addWeighted(out, 1.18, blur, -0.18, 0)


def metrics(bgr):
    g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    lap = cv2.Laplacian(g, cv2.CV_64F).var()
    gx = cv2.Sobel(g, cv2.CV_64F, 1, 0, ksize=3)
    gy = cv2.Sobel(g, cv2.CV_64F, 0, 1, ksize=3)
    ten = float(np.mean(gx ** 2 + gy ** 2))
    f = np.fft.fftshift(np.abs(np.fft.fft2(g.astype(np.float32))))
    h, w = f.shape
    cy, cx = h // 2, w // 2
    r = max(1, min(h, w) // 8)
    high = f.sum() - f[cy - r:cy + r, cx - r:cx + r].sum()
    ratio = float(high / (f.sum() + 1e-9))
    return {"laplacianVar": round(lap, 2), "tenengrad": round(ten, 2),
            "highFreqRatio": round(ratio, 4), "size": [w, h]}


def _gain(a, b):
    return {
        "laplacianVsBicubic": round(float(a["laplacianVar"]) / max(float(b["laplacianVar"]), 1e-6), 2),
        "tenengradVsBicubic": round(float(a["tenengrad"]) / max(float(b["tenengrad"]), 1e-6), 2),
        "highFreqRatioVsBicubic": round(float(a["highFreqRatio"]) / max(float(b["highFreqRatio"]), 1e-6), 2),
    }


def enhance(path, outdir=None, model=DEFAULT_MODEL, max_input=768):
    """全图 4× 超分。max_input 控制推理边长：卫星原图 1536 px 全量跑虽然可行，
    但输出 6144 px 的 PNG 前端加载过重，默认先降到 768 再 4× → 3072。"""
    bgr = imread_u(path)
    outdir = outdir or os.path.join(os.path.dirname(path), "enhanced")
    os.makedirs(outdir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(path))[0]

    src = bgr
    if max_input and max(bgr.shape[:2]) > max_input:
        k = max_input / max(bgr.shape[:2])
        src = cv2.resize(bgr, (int(bgr.shape[1] * k), int(bgr.shape[0] * k)),
                         interpolation=cv2.INTER_AREA)

    baseline = cv2.resize(src, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)
    try:
        up = upsample(load(model), src)
        engine = "%s x4 (CNN super-resolution)" % model.upper()
    except Exception as e:
        up = baseline.copy()
        engine = "INTER_CUBIC x4 (fallback: %s)" % str(e)[:60]
    final = polish(up)

    p_final = os.path.join(outdir, "%s_sr4x.jpg" % stem)
    p_base = os.path.join(outdir, "%s_bicubic4x.jpg" % stem)
    imwrite_u(p_final, final)
    imwrite_u(p_base, baseline)

    m_src, m_base, m_sr = metrics(src), metrics(baseline), metrics(final)
    return {
        "source": path, "engine": engine, "model": model, "scale": 4,
        "inputSize": list(src.shape[1::-1]),
        "outputs": {"sr": p_final, "bicubic": p_base},
        "metrics": {"source": m_src, "bicubic": m_base, "cnn": m_sr},
        "gain": _gain(m_sr, m_base),
    }


def enhance_roi(path, outdir=None, roi=256, model="edsr"):
    """中心 ROI 精品超分：用 EDSR 把一小块地（roi×roi 像素，约 70–140 m 地面）
    重建到 4 倍，这是「能不能看清单株作物」的直接证据。"""
    bgr = imread_u(path)
    outdir = outdir or os.path.join(os.path.dirname(path), "enhanced")
    os.makedirs(outdir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(path))[0]
    h, w = bgr.shape[:2]
    cy, cx = h // 2, w // 2
    r = min(roi, h, w) // 2
    crop = bgr[cy - r:cy + r, cx - r:cx + r]

    baseline = cv2.resize(crop, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)
    try:
        up = upsample(load(model), crop)
        engine = "%s x4 (CNN, ROI %dpx)" % (model.upper(), roi)
    except Exception as e:
        up = baseline.copy()
        engine = "INTER_CUBIC x4 (fallback: %s)" % str(e)[:60]
    final = polish(up)

    p_final = os.path.join(outdir, "%s_roi4x.jpg" % stem)
    p_base = os.path.join(outdir, "%s_roi_bicubic4x.jpg" % stem)
    imwrite_u(p_final, final)
    imwrite_u(p_base, baseline)
    m_base, m_sr = metrics(baseline), metrics(final)
    return {"engine": engine, "model": model, "roi": roi, "scale": 4,
            "outputs": {"sr": p_final, "bicubic": p_base},
            "metrics": {"bicubic": m_base, "cnn": m_sr},
            "gain": _gain(m_sr, m_base)}


def make_compare(path, out_png, side=520, model=DEFAULT_MODEL):
    """对比图：原图 1× | 双三次 4× | CNN 4×，同一地面区域。"""
    res = enhance(path, model=model)
    bgr = imread_u(path)
    tw, th = res["inputSize"]
    if max(bgr.shape[:2]) > max(tw, th):
        bgr = cv2.resize(bgr, (tw, th), interpolation=cv2.INTER_AREA)
    base = imread_u(res["outputs"]["bicubic"])
    sr = imread_u(res["outputs"]["sr"])
    h, w = bgr.shape[:2]
    cw = max(4, min(w, 128) // 2)
    ch = max(4, min(h, 128) // 2)
    # 自动挑纹理最丰富的块做对比：整张图取中心往往是一团平滑的林地，
    # 展示不出差别，必须对准畦垄/树行这类高频结构。
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    bw, bh = cw * 2, ch * 2
    best, cy, cx = -1.0, h // 2, w // 2
    for yy in range(0, max(1, h - bh), max(1, bh // 2)):
        for xx in range(0, max(1, w - bw), max(1, bw // 2)):
            tile_g = gray[yy:yy + bh, xx:xx + bw]
            v = cv2.Laplacian(tile_g, cv2.CV_64F).var()
            # 只认农地：绿色像素占比 + 不是过曝白（厂房彩钢屋顶纹理最强，但没意义）
            hs = hsv[yy:yy + bh, xx:xx + bw]
            green = np.mean((hs[:, :, 0] > 25) & (hs[:, :, 0] < 100) & (hs[:, :, 1] > 40))
            bright = np.mean(tile_g > 220)
            score = v * (0.15 + green) * (1.0 - min(1.0, bright * 2))
            if score > best:
                best, cy, cx = score, yy + bh // 2, xx + bw // 2
    a = bgr[cy - ch:cy + ch, cx - cw:cx + cw]
    b = base[(cy - ch) * 4:(cy + ch) * 4, (cx - cw) * 4:(cx + cw) * 4]
    c = sr[(cy - ch) * 4:(cy + ch) * 4, (cx - cw) * 4:(cx + cw) * 4]

    hh = side
    aw = max(40, int(a.shape[1] * hh / a.shape[0]))
    p1 = cv2.resize(a, (aw, hh), interpolation=cv2.INTER_NEAREST)
    p2 = cv2.resize(b, (hh, hh), interpolation=cv2.INTER_AREA)
    p3 = cv2.resize(c, (hh, hh), interpolation=cv2.INTER_AREA)
    gap = 10
    canvas = np.full((hh + 46, aw + hh * 2 + gap * 2, 3), 14, np.uint8)
    canvas[46:46 + hh, 0:aw] = p1
    canvas[46:46 + hh, aw + gap:aw + gap + hh] = p2
    canvas[46:46 + hh, aw + gap * 2 + hh:aw + gap * 2 + hh * 2] = p3
    for i, t in enumerate(["ORIGINAL 1x", "BICUBIC 4x", "%s 4x (CNN)" % model.upper()]):
        x = [0, aw + gap, aw + gap * 2 + hh][i]
        cv2.putText(canvas, t, (x + 8, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                    (90, 220, 255) if i == 2 else (205, 205, 205), 2, cv2.LINE_AA)
    imwrite_u(out_png, canvas)
    res["compare"] = out_png
    return res


if __name__ == "__main__":
    import json
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    src = sys.argv[1]
    model = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_MODEL
    r = enhance(src, model=model)
    print(json.dumps({k: r[k] for k in ("engine", "outputs", "gain")},
                     ensure_ascii=False, indent=2))
