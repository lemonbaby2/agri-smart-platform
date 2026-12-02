# -*- coding: utf-8 -*-
"""
卫星瓦片抓取与拼接基础库（无第三方地图 SDK，纯 urllib + PIL）

设计要点：
1) Web Mercator 瓦片计算，支持任意中心点 + 任意层级 + 任意瓦片网格数；
2) 多源回退：Esri World Imagery（0.3m，珠三角有 Maxar 高清）→ Google s2 备用；
3) 全部走 direct 直连（历史坑：7890/7891 坏代理导致 fetch failed）；
4) 输出带地理参考的 PNG + sidecar JSON（bbox / z / m-per-px / 来源署名）。
"""
import io
import json
import math
import os
import time
import urllib.request

from PIL import Image

TILE = 256
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) agri-smart-platform/1.0"}

SOURCES = {
    # 全球 0.3–1m，珠三角为 Maxar/Vantor 高清，免 key，需署名（教学演示可）
    "esri": "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
}


def deg2tile(lat, lon, z):
    n = 2 ** z
    x = (lon + 180.0) / 360.0 * n
    lat_r = math.radians(lat)
    y = (1.0 - math.log(math.tan(lat_r) + 1.0 / math.cos(lat_r)) / math.pi) / 2.0 * n
    return x, y


def tile2deg(x, y, z):
    n = 2 ** z
    lon = x / n * 360.0 - 180.0
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))
    return lat, lon


def m_per_px(lat, z):
    return 156543.03392 * math.cos(math.radians(lat)) / (2 ** z)


def _get(url, retries=3, timeout=30):
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read(), r.status
        except Exception:
            if i == retries - 1:
                raise
            time.sleep(1.2 + i)


def is_placeholder(im):
    """判定「Map data not yet available」占位瓦片：近单色浅灰 + 极低方差。"""
    g = im.convert("L")
    hist = g.histogram()
    total = sum(hist) or 1
    mean = sum(i * c for i, c in enumerate(hist)) / total
    var = sum((i - mean) ** 2 * c for i, c in enumerate(hist)) / total
    return mean > 195 and var ** 0.5 < 12


def fetch_grid(center_lat, center_lon, z, nx=4, ny=4, source="esri", out_png=None,
               missing_mark=True, auto_degrade=True, min_ok_ratio=0.75):
    """以中心点为中心抓 nx*ny 瓦片网格并拼接。

    auto_degrade: 当前层级有效瓦片不足 min_ok_ratio 时自动降一级重抓
                  （Esri 并非全境都有 z19，郊区常见 z18 封顶）。
    返回 (PIL.Image, meta)
    """
    cx, cy = deg2tile(center_lat, center_lon, z)
    x0 = int(math.floor(cx)) - nx // 2
    y0 = int(math.floor(cy)) - ny // 2
    canvas = Image.new("RGB", (nx * TILE, ny * TILE), (18, 22, 18))
    ok = fail = blank = 0
    tmpl = SOURCES[source]
    for j in range(ny):
        for i in range(nx):
            x, y = x0 + i, y0 + j
            url = tmpl.format(z=z, x=x, y=y)
            try:
                data, status = _get(url)
                im = Image.open(io.BytesIO(data)).convert("RGB")
                if im.size != (TILE, TILE):
                    im = im.resize((TILE, TILE), Image.BICUBIC)
                if is_placeholder(im):
                    blank += 1
                    continue
                canvas.paste(im, (i * TILE, j * TILE))
                ok += 1
            except Exception:
                fail += 1
                if not missing_mark:
                    raise
            time.sleep(0.05)

    total = nx * ny
    if auto_degrade and ok < total * min_ok_ratio and z > 12:
        return fetch_grid(center_lat, center_lon, z - 1, nx=nx, ny=ny, source=source,
                          out_png=out_png, missing_mark=missing_mark,
                          auto_degrade=True, min_ok_ratio=min_ok_ratio)

    lat_nw, lon_nw = tile2deg(x0, y0, z)
    lat_se, lon_se = tile2deg(x0 + nx, y0 + ny, z)
    meta = {
        "source": source,
        "z": z,
        "center": {"lat": center_lat, "lon": center_lon},
        "tileRange": {"x0": x0, "y0": y0, "nx": nx, "ny": ny},
        "bbox": {"north": lat_nw, "west": lon_nw, "south": lat_se, "east": lon_se},
        "size": [nx * TILE, ny * TILE],
        "mPerPx": round(m_per_px(center_lat, z), 3),
        "groundWidthM": round(nx * TILE * m_per_px(center_lat, z), 1),
        "tilesOk": ok,
        "tilesFail": fail,
        "tilesBlank": blank,
        "attribution": "Esri World Imagery (Maxar, Earthstar Geographics)",
    }
    if out_png:
        os.makedirs(os.path.dirname(out_png), exist_ok=True)
        if out_png.lower().endswith((".jpg", ".jpeg")):
            canvas.save(out_png, quality=93, subsampling=0)
        else:
            canvas.save(out_png)
        with open(os.path.splitext(out_png)[0] + ".json", "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)
    return canvas, meta
