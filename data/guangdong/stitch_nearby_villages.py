# -*- coding: utf-8 -*-
"""天河珠村周边「有农田/果园的村」实景拼接采集。

数据源：OSM Overpass 实时查询 landuse=farmland / orchard / natural=water，
按离校园距离排序，逐个抓 Esri z19 高清瓦片拼图（sat_tiles.fetch_grid），
生成按村分组的拼接图 + 可复核的 manifest。

只做只读采集：不改 OSM、不改任何现场设备。
"""
import json
import math
import os
import time
import urllib.request
from pathlib import Path

import sat_tiles as S

BASE = Path(__file__).resolve().parent
# 直接落到后端静态目录，前端按 /satellite/villages/<id>.jpg 取图，不需要二次拷贝
OUT = BASE.parent.parent / "backend" / "src" / "main" / "resources" / "static" / "satellite" / "villages"
OUT.mkdir(parents=True, exist_ok=True)
CAMPUS = (23.142046, 113.440032)
OVERPASS = "https://overpass-api.de/api/interpreter"


def haversine(a, b, c, d):
    r = 6371.0
    p1, p2 = math.radians(a), math.radians(c)
    dp, dl = p2 - p1, math.radians(d - b)
    v = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.asin(math.sqrt(v)), 2)


def osm_features(radius=12000):
    q = ("[out:json][timeout:120];("
         'nwr["landuse"="farmland"](around:%d,%s,%s);'
         'nwr["landuse"="orchard"](around:%d,%s,%s);'
         'nwr["natural"="water"](around:%d,%s,%s);'
         'nwr["waterway"~"river|stream|canal"](around:%d,%s,%s);'
         ');out center tags;' % (radius, CAMPUS[0], CAMPUS[1],
                                 radius, CAMPUS[0], CAMPUS[1],
                                 radius, CAMPUS[0], CAMPUS[1],
                                 radius, CAMPUS[0], CAMPUS[1]))
    req = urllib.request.Request(OVERPASS, data=q.encode("utf-8"),
                                 headers={"User-Agent": "agri-smart-platform/1.0"})
    els = json.load(urllib.request.urlopen(req, timeout=180)).get("elements", [])
    feats = []
    for e in els:
        c = e.get("center") or {"lat": e.get("lat"), "lon": e.get("lon")}
        if not c.get("lat") or not c.get("lon"):
            continue
        t = e.get("tags", {})
        kind = t.get("landuse") or t.get("natural")
        if not kind and t.get("waterway"):
            # 河道/涌单独归类：水体面（池塘）与线状河道在图上观感差别很大，
            # 用户要的是"农田果园内部的河流"，所以把 waterway 单独选点。
            kind = "river"
        feats.append({
            "osmId": "%s/%s" % (e["type"], e["id"]),
            "kind": kind,
            "name": t.get("name") or "",
            "lat": round(c["lat"], 6), "lon": round(c["lon"], 6),
            "distanceKm": haversine(*CAMPUS, c["lat"], c["lon"]),
        })
    feats.sort(key=lambda x: x["distanceKm"])
    return feats


def pick(feats, per_kind=4, max_km=12):
    """每种地物取最近的若干处，且互相间隔 >=0.5 km，避免重复拍同一块地。

    河道（river）优先于面状水体（water）：用户要能看见"田边那条涌"，
    面状池塘只补两处，避免整屏都是城中村的鱼塘。
    """
    picked = []
    for kind in ("farmland", "orchard", "river", "water"):
        n = 0
        limit = per_kind if kind != "water" else 2
        for f in feats:
            if f["kind"] != kind or f["distanceKm"] > max_km:
                continue
            if any(haversine(f["lat"], f["lon"], p["lat"], p["lon"]) < 0.5
                   for p in picked):
                continue
            picked.append(dict(f))
            n += 1
            if n >= limit:
                break
    return picked


def main():
    feats = osm_features()
    sites = pick(feats)
    print("OSM 地物 %d 个，选中 %d 个" % (len(feats), len(sites)))
    recs = []
    for i, f in enumerate(sites, 1):
        sid = "%02d_%s" % (i, f["kind"])
        stem = OUT / sid
        try:
            im, meta = S.fetch_grid(f["lat"], f["lon"], 19, nx=5, ny=5,
                                    out_png=str(stem) + ".jpg")
            f["mosaic"] = "/satellite/villages/%s.jpg" % sid
            f["z"] = meta["z"]
            f["mPerPx"] = meta["mPerPx"]
            f["groundWidthM"] = meta["groundWidthM"]
            f["tilesOk"] = meta["tilesOk"]
            f["tilesBlank"] = meta["tilesBlank"]
            f["bbox"] = meta["bbox"]
            f["capturedAt"] = time.strftime("%Y-%m-%d %H:%M:%S")
            f["source"] = "Esri World Imagery（OSM 地物定位 + 瓦片拼接）"
            recs.append(f)
            print("  [%d/%d] %s %.2f km z%d ok=%d" %
                  (i, len(sites), f["kind"], f["distanceKm"], meta["z"], meta["tilesOk"]))
        except Exception as e:
            print("  [%d/%d] 失败 %s" % (i, len(sites), str(e)[:80]))
    doc = {
        "generatedAt": time.strftime("%Y-%m-%d %H:%M:%S"),
        "center": {"lat": CAMPUS[0], "lon": CAMPUS[1], "name": "广州现代信息工程职业技术学院"},
        "criteria": "OSM landuse=farmland/orchard、natural=water、waterway=river/stream/canal；离校园 12 km 内；同类相距 >=0.5 km",
        "count": len(recs),
        "sites": recs,
        "note": "拼接图是卫星真彩色瓦片，不是地面全景相机；地面实景照片仍见 township-photo / panoramas。",
    }
    (OUT / "index.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print("完成", OUT / "index.json", "样点", len(recs))


if __name__ == "__main__":
    main()
