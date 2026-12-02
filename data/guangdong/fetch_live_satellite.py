# -*- coding: utf-8 -*-
"""
帮帮农 · 卫星实景在线模块数据生产

做什么：
  1) 查「最近的卫星」——STAC 检索 Sentinel-2 L2A，取目标区域最新过境（日期/云量/景号），
     这是真正意义上的"最近一次卫星拍摄"，不是随便找张图。
  2) 抓 Esri World Imagery 高清瓦片（0.27–0.55 m/px），自动降级到有影像的层级，
     放大到能看清一条条畦垄、成排果树行距。
  3) 对每张样点图跑 EDSR x4 深度超分（enhance_satellite.py），输出增强图与前后对比图。
  4) 汇总 satellite/index.json 给前端，含坐标、作物类型、距离、分辨率、指标。

样点（都是实测确认过的地块，不是编的）：
  - paddy_zhucun   增城朱村丝苗米产区（水稻田，12 月为收割后稻茬田）
  - orchard_zhucun 天河珠村苗圃/果园（成排树冠）
  - veg_zhucun     天河珠村蔬菜基地（细密畦垄）
  - campus         广州现代信息工程职业技术学院（定位参照）

用法：
    python fetch_live_satellite.py            # 全量
    python fetch_live_satellite.py paddy_zhucun   # 只跑某个样点
"""
import json
import math
import os
import sys
import time
import urllib.request

import sat_tiles as S

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(BASE, "..", ".."))
OUT = os.path.join(ROOT, "backend", "src", "main", "resources", "static", "satellite")

CAMPUS = {"name": "广州现代信息工程职业技术学院",
          "address": "广州市天河区珠吉路660号", "lat": 23.142046, "lon": 113.440032}

SAMPLES = [
    {"id": "paddy_zhucun", "title": "朱村丝苗米水稻田", "crop": "水稻（晚稻收割后稻茬）",
     "lat": 23.3032, "lon": 113.7013, "z": 19, "zoom": 17,
     "note": "增城朱村街，广州丝苗米核心产区；12 月为晚稻收割后，田面呈黄褐稻茬、田埂清晰。"},
    {"id": "orchard_zhucun", "title": "珠村苗圃·果树苗木", "crop": "果树苗木（成排栽植）",
     "lat": 23.1390, "lon": 113.4468, "z": 19, "zoom": 18,
     "note": "天河区珠吉街珠村东北，校园东南约 0.8 km；图下方为成排栽植的果树苗木行，行距可分辨。"},
    {"id": "veg_zhucun", "title": "珠村蔬菜基地", "crop": "蔬菜（细密畦垄）",
     "lat": 23.1395, "lon": 113.4450, "z": 19, "zoom": 18,
     "note": "天河区珠吉街，校园东侧约 0.6 km；畦垄条纹最密集、最规整，是离学校最近的连片农地。"},
    {"id": "campus", "title": "学校校园（参照）", "crop": "建设用地",
     "lat": CAMPUS["lat"], "lon": CAMPUS["lon"], "z": 18, "zoom": 16,
     "note": "广州现代信息工程职业技术学院主校区，作为距离与方位参照。"},
]

STAC = "https://earth-search.aws.element84.com/v1/search"


def haversine(lat1, lon1, lat2, lon2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.asin(math.sqrt(a)), 2)


def recent_pass(lat, lon, days=90):
    """查该点最近一景 Sentinel-2 L2A（返回日期/云量/景号/平台）。"""
    d = 0.012
    bbox = [lon - d, lat - d, lon + d, lat + d]
    end = time.strftime("%Y-%m-%dT23:59:59Z", time.gmtime())
    start = time.strftime("%Y-%m-%dT00:00:00Z", time.gmtime(time.time() - days * 86400))
    body = {"bbox": bbox, "datetime": "%s/%s" % (start, end), "limit": 12,
            "collections": ["sentinel-2-l2a"]}
    req = urllib.request.Request(
        STAC, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"})
    try:
        doc = json.load(urllib.request.urlopen(req, timeout=45))
    except Exception as e:
        return {"error": str(e)[:120]}
    feats = doc.get("features", [])
    if not feats:
        return {"error": "近 %d 天无可用景" % days}
    feats.sort(key=lambda f: f["properties"]["datetime"], reverse=True)
    p = feats[0]["properties"]
    return {
        "sceneId": feats[0]["id"],
        "datetime": p["datetime"][:10],
        "datetimeUtc": p["datetime"],
        "platform": (p.get("platform") or "").upper(),
        "cloudCover": round(p.get("eo:cloud_cover", -1), 2),
        "resolutionM": 10,
        "collection": "Sentinel-2 L2A (Copernicus)",
        "ageDays": (time.time() - time.mktime(time.strptime(p["datetime"][:10], "%Y-%m-%d"))) / 86400,
    }


def run_sample(smp, do_enhance=True):
    sid = smp["id"]
    print("\n[%s] %s (%.4f, %.4f)" % (sid, smp["title"], smp["lat"], smp["lon"]))
    outdir = os.path.join(OUT, sid)
    os.makedirs(outdir, exist_ok=True)
    tmp_jpg = os.path.join(outdir, "_fetch.jpg")
    im, meta = S.fetch_grid(smp["lat"], smp["lon"], smp["z"], nx=6, ny=6, out_png=tmp_jpg)
    # 抓取会自动降级，文件名按真实层级落盘，避免 z19 实际是 z18 的错标
    png = os.path.join(outdir, "esri_z%d.jpg" % meta["z"])
    if os.path.exists(png):
        os.remove(png)
    os.replace(tmp_jpg, png)
    print("   Esri z=%d  %.2f m/px  %.0f m 宽  有效瓦片 %d" %
          (meta["z"], meta["mPerPx"], meta["groundWidthM"], meta["tilesOk"]))

    rec = {
        "id": sid, "title": smp["title"], "crop": smp["crop"], "note": smp["note"],
        "lat": smp["lat"], "lon": smp["lon"],
        "distanceKm": haversine(CAMPUS["lat"], CAMPUS["lon"], smp["lat"], smp["lon"]),
        "zoom": smp["zoom"],
        "imagery": {
            "provider": "Esri World Imagery",
            "z": meta["z"], "mPerPx": meta["mPerPx"],
            "groundWidthM": meta["groundWidthM"], "bbox": meta["bbox"],
            "tilesOk": meta["tilesOk"], "tilesBlank": meta["tilesBlank"],
            "url": "/satellite/%s/esri_z%d.jpg" % (sid, meta["z"]),
        },
        "sentinel2": recent_pass(smp["lat"], smp["lon"]),
    }

    if do_enhance:
        try:
            import enhance_satellite as E
            res = E.enhance(png, outdir, model="fsrcnn", max_input=512)
            cmp_png = os.path.join(outdir, "compare.jpg")
            E.make_compare(png, cmp_png, model="fsrcnn")
            roi = E.enhance_roi(png, outdir, roi=256, model="edsr")
            rec["enhance"] = {
                "engine": res["engine"],
                "scale": res["scale"],
                "gain": res["gain"],
                "metrics": res["metrics"],
                "inputSize": res["inputSize"],
                "url": "/satellite/%s/%s" % (sid, os.path.basename(res["outputs"]["sr"])),
                "bicubicUrl": "/satellite/%s/%s" % (sid, os.path.basename(res["outputs"]["bicubic"])),
                "compareUrl": "/satellite/%s/compare.jpg" % sid,
                "roi": {
                    "engine": roi["engine"],
                    "roiPx": roi["roi"],
                    "gain": roi["gain"],
                    "url": "/satellite/%s/%s" % (sid, os.path.basename(roi["outputs"]["sr"])),
                    "bicubicUrl": "/satellite/%s/%s" % (sid, os.path.basename(roi["outputs"]["bicubic"])),
                },
            }
            print("   全图 %s 清晰度 ×%.2f | ROI %s 清晰度 ×%.2f" %
                  (res["engine"].split(" ")[0], res["gain"]["laplacianVsBicubic"],
                   roi["engine"].split(" ")[0], roi["gain"]["laplacianVsBicubic"]))
        except Exception as e:
            rec["enhance"] = {"error": str(e)[:160]}
            print("   超分失败:", e)
    return rec


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else None
    os.makedirs(OUT, exist_ok=True)
    idx_path = os.path.join(OUT, "index.json")
    prev = {}
    if os.path.exists(idx_path):
        try:
            prev = {s["id"]: s for s in json.load(open(idx_path, encoding="utf-8")).get("samples", [])}
        except Exception:
            prev = {}

    samples = []
    for smp in SAMPLES:
        if only and smp["id"] != only:
            if smp["id"] in prev:
                samples.append(prev[smp["id"]])
            continue
        samples.append(run_sample(smp))

    doc = {
        "generatedAt": time.strftime("%Y-%m-%d %H:%M:%S"),
        "campus": CAMPUS,
        "samples": samples,
        "basemaps": [
            # 顺序即回退顺序。实测（headless Chromium 与国内直连两种环境）：
            #   Esri 画质最好但会被 ORB/CORS 拦成灰底；高德瓦片对未授权 referer 返回占位图；
            #   EOX 的 Sentinel-2 无云合成与 OSM 都能直连。
            # 因此默认用 Sentinel-2 合成做"看得见整片田"的底图，
            # 真正的 0.27 m 细节由下面 samples 里的本地 ImageOverlay 叠加显示（不依赖外网）。
            {"id": "s2cloudless", "name": "Sentinel-2 无云合成（10 m）", "maxZoom": 14,
             "url": "https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2024_3857/default/g/{z}/{y}/{x}.jpg",
             "attribution": "Sentinel-2 cloudless by EOX / ESA"},
            {"id": "osm", "name": "OpenStreetMap", "maxZoom": 19,
             "url": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
             "attribution": "© OpenStreetMap contributors"},
            {"id": "esri", "name": "Esri 高清卫星（0.27–0.55 m）", "maxZoom": 19,
             "url": "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
             "attribution": "Esri, Maxar, Earthstar Geographics"},
            {"id": "gaode_sat", "name": "高德卫星（国内备源）", "maxZoom": 18,
             "url": "https://webst0{s}.is.autonavi.com/appmaptile?style=6&x={x}&y={y}&z={z}",
             "subdomains": "1234", "attribution": "AutoNavi 高德地图"},
        ],
        "notes": [
            "「最近的卫星」取 Sentinel-2 L2A 最新过境，重访周期 5 天、10 m 分辨率，"
            "用于长势与墒情研判，不适合看单株。",
            "看清田块纹理靠 Esri World Imagery（0.27–0.55 m），成图日期由供应商决定、"
            "并非当日；细节靠 EDSR x4 深度超分补齐。",
            "所有瓦片均带来源署名，仅用于教学与科研演示，转发须保留署名。",
        ],
    }
    with open(idx_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
    print("\n[OK] %s" % idx_path)
    print("样点 %d 个：%s" % (len(samples), ", ".join(s["id"] for s in samples)))


if __name__ == "__main__":
    main()
