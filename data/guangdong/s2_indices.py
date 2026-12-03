# -*- coding: utf-8 -*-
"""Sentinel-2 L2A 波段级分析：NDVI / NDWI / NDBI 与地物分类。

与「只看真彩色」的区别：这里真的读了 AWS Element84 STAC 返回的 COG 波段，
用近红外/短波红外做指数，才能把水稻田、果园、河涌、裸地、建筑分开。
这是「各种作物/水体都能捕捉到」的算法基础，10 m 分辨率看长势，不冒充能看单株。

环境坑（Windows + GDAL 3.x）：
  直接 rasterio.open(https://...) 会报 `schannel: the revocation status is unknown`。
  必须在 import rasterio 前设置 GDAL_HTTP_UNSAFESSL / GDAL_HTTP_SSL_VERIFY。
"""
import json
import math
import os
import time
import urllib.request

# 必须在 import rasterio 之前设置；实测缺这两个变量 COG 一律打不开
os.environ.setdefault("GDAL_HTTP_UNSAFESSL", "YES")
os.environ.setdefault("GDAL_HTTP_SSL_VERIFY", "NO")
os.environ.setdefault("GDAL_HTTP_TIMEOUT", "60")

import numpy as np
import rasterio
from PIL import Image
from rasterio.windows import from_bounds
from pyproj import Transformer

STAC = "https://earth-search.aws.element84.com/v1/search"
UA = {"User-Agent": "agri-smart-platform/1.0", "Content-Type": "application/json"}

# 类别配色（分类图用）：水体蓝、植被绿、裸土黄褐、建成区灰
CLASS_COLORS = np.array([
    [30, 90, 180],    # 0 water
    [40, 160, 70],    # 1 vegetation / crop
    [190, 170, 110],  # 2 bare soil / stubble
    [130, 130, 136],  # 3 built-up
], dtype=np.uint8)
CLASS_NAMES = ["水体", "植被/作物", "裸土/稻茬", "建成区"]


def latest_scene(lat, lon, d=0.012, days=120, max_cloud=45):
    """查该点最近一景 Sentinel-2 L2A（优先低云，其次新）。"""
    end = time.strftime("%Y-%m-%dT23:59:59Z", time.gmtime())
    start = time.strftime("%Y-%m-%dT00:00:00Z", time.gmtime(time.time() - days * 86400))
    body = {
        "bbox": [lon - d, lat - d, lon + d, lat + d],
        "datetime": "%s/%s" % (start, end),
        "collections": ["sentinel-2-l2a"],
        "query": {"eo:cloud_cover": {"lt": max_cloud}},
        "limit": 20,
        "sortby": [{"field": "properties.datetime", "direction": "desc"}],
    }
    try:
        req = urllib.request.Request(STAC, data=json.dumps(body).encode(), headers=UA)
        feats = json.load(urllib.request.urlopen(req, timeout=60)).get("features", [])
    except Exception as e:
        return None, "STAC 查询失败: %s" % str(e)[:100]
    if not feats:
        return None, "近 %d 天无低云 S2 L2A 影像" % days
    return feats[0], None


def _read_band(href, west, south, east, north):
    with rasterio.open(href) as src:
        tr = Transformer.from_crs("EPSG:4326", src.crs, always_xy=True)
        x0, y0 = tr.transform(west, south)
        x1, y1 = tr.transform(east, north)
        win = from_bounds(x0, y0, x1, y1, src.transform)
        return src.read(1, window=win, boundless=True, fill_value=0)


def analyze(lat, lon, bbox=None, out_dir=None, stem="s2", half_km=1.2):
    """对中心点附近做波段级分类。

    返回 stats dict 与两张图：false_color.jpg（真彩色对照）、classes.jpg（分类图）。
    bbox 为 satellite/index.json 里 Esri 拼图的地理范围；优先用它做同址对照。
    """
    if bbox:
        west, east = float(bbox["west"]), float(bbox["east"])
        south, north = float(bbox["south"]), float(bbox["north"])
        # Esri 拼图约 400–800 m，S2 只有 10 m，取同址窗口即可
    else:
        dlat = half_km / 111.0
        dlon = half_km / (111.0 * math.cos(math.radians(lat)))
        west, east, south, north = lon - dlon, lon + dlon, lat - dlat, lat + dlat

    scene, err = latest_scene(lat, lon)
    if err:
        return {"error": err}
    assets = scene["assets"]
    need = ("red", "green", "nir", "swir16")
    missing = [k for k in need if k not in assets]
    if missing:
        return {"error": "缺波段: %s" % ",".join(missing)}

    bands = {}
    for k in need:
        bands[k] = _read_band(assets[k]["href"], west, south, east, north).astype(np.float32) / 10000.0

    # S2 的 red/green/nir 是 10 m，swir16 是 20 m：窗口尺寸差一倍。
    # 必须重采样到同一网格才能算指数，否则 shapes (122,118) vs (244,237) 直接炸。
    target = bands["nir"].shape
    for k in need:
        if bands[k].shape != target:
            import cv2
            bands[k] = cv2.resize(bands[k], (target[1], target[0]), interpolation=cv2.INTER_LINEAR)

    red, green, nir, swir = (bands[k] for k in need)
    eps = 1e-6
    ndvi = (nir - red) / (nir + red + eps)
    ndwi = (green - nir) / (green + nir + eps)
    ndbi = (swir - nir) / (swir + nir + eps)

    cls = np.full(ndvi.shape, 2, dtype=np.uint8)
    cls[ndvi > 0.32] = 1
    cls[(ndwi > 0.18) & (ndvi < 0.45)] = 0
    cls[(ndbi > 0.12) & (ndvi < 0.30) & (ndwi < 0.10)] = 3

    total = cls.size
    counts = {CLASS_NAMES[i]: int((cls == i).sum()) for i in range(4)}
    stats = {
        "sceneId": scene["id"],
        "datetime": scene["properties"]["datetime"][:10],
        "cloudCover": round(scene["properties"].get("eo:cloud_cover", -1), 2),
        "platform": (scene["properties"].get("platform") or "").upper(),
        "resolutionM": 10,
        "bbox": {"west": west, "south": south, "east": east, "north": north},
        "pixels": total,
        "classPixels": counts,
        "classPercent": {k: round(v / total * 100, 1) for k, v in counts.items()},
        "meanNDVI": round(float(np.nanmean(ndvi)), 3),
        "meanNDWI": round(float(np.nanmean(ndwi)), 3),
        "meanNDBI": round(float(np.nanmean(ndbi)), 3),
        "indices": ["NDVI=(NIR-Red)/(NIR+Red)", "NDWI=(Green-NIR)/(Green+NIR)",
                    "NDBI=(SWIR-NIR)/(SWIR+NIR)"],
        "note": "10 m 级指数用于判别田块长势/水体/裸地与建成区，不能分辨单株作物。",
    }

    outputs = {}
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

        def _stretch(a):
            lo, hi = np.nanpercentile(a, (3, 97))
            if hi - lo < 1e-6:
                return np.zeros_like(a, dtype=np.uint8)
            return np.clip((a - lo) / (hi - lo) * 255, 0, 255).astype(np.uint8)

        false = np.stack([_stretch(nir), _stretch(red), _stretch(green)], axis=-1)
        image = Image.fromarray(false, "RGB")
        p = os.path.join(out_dir, "%s_s2_falsecolor.jpg" % stem)
        image.save(p, quality=90)
        outputs["falseColor"] = p

        cimg = Image.fromarray(CLASS_COLORS[cls], "RGB")
        p = os.path.join(out_dir, "%s_s2_classes.jpg" % stem)
        cimg.save(p, quality=90)
        outputs["classes"] = p

        stats["outputs"] = {k: os.path.basename(v) for k, v in outputs.items()}
    return stats


if __name__ == "__main__":
    import sys
    la = float(sys.argv[1]) if len(sys.argv) > 1 else 23.1395
    lo = float(sys.argv[2]) if len(sys.argv) > 2 else 113.4450
    r = analyze(la, lo, out_dir=os.path.join(os.path.dirname(__file__), "_explore"),
                stem="s2test")
    print(json.dumps(r, ensure_ascii=False, indent=2)[:1400])
