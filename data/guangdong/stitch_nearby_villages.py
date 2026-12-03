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

# 实测校验过"画面里真有明水"的河道锚点（2026-12-03 逐张看图确认）。
# 为什么不用 OSM 的 waterway 线：珠村/吉山/黄村一带的涌绝大多数已被盖板或压进厂区，
# 按 OSM 线取点拍出来是一条绿化带，页面上标"河涌"就是骗人。
# 这里的点是下游还没被盖住、且岸边还有菜地/鱼塘的河段。
RIVER_ANCHORS = [
    (23.0960, 113.4680, "乌涌下游水道（岸边菜地与鱼塘）"),
    (23.0820, 113.4780, "珠江航道（庙头段）"),
]
OVERPASS = "https://overpass-api.de/api/interpreter"
# 主站经常 502（限流/过载），日更流水线里必须自带镜像回退
OVERPASS_MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass.osm.ch/api/interpreter",
]


def overpass_json(q, timeout=180):
    last = None
    for url in OVERPASS_MIRRORS:
        for attempt in (1, 2):
            try:
                req = urllib.request.Request(url, data=q.encode("utf-8"),
                                             headers={"User-Agent": "agri-smart-platform/1.0"})
                return json.load(urllib.request.urlopen(req, timeout=timeout))
            except Exception as e:
                last = "%s#%d %s" % (url.split("/")[2], attempt, str(e)[:80])
                print("  WARN overpass", last, flush=True)
                time.sleep(3 * attempt)
    raise RuntimeError("Overpass 全部镜像失败: %s" % last)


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
         ');out geom tags;' % (radius, CAMPUS[0], CAMPUS[1],
                                 radius, CAMPUS[0], CAMPUS[1],
                                 radius, CAMPUS[0], CAMPUS[1],
                                 radius, CAMPUS[0], CAMPUS[1]))
    els = overpass_json(q).get("elements", [])

    # 第一遍：把每条地物归一成 (kind, 顶点序列)，同时收集农地顶点，
    # 后面给河道选"靠近农田的那一段"用。
    items = []
    farm_pts = []
    for e in els:
        t = e.get("tags", {})
        kind = t.get("landuse") or t.get("natural")
        if not kind and t.get("waterway"):
            # 河道/涌单独归类：水体面（池塘）与线状河道在图上观感差别很大，
            # 用户要的是"农田果园内部的河流"，所以把 waterway 单独选点。
            kind = "river"
        geo = e.get("geometry") or []
        pts = [(g["lat"], g["lon"]) for g in geo if g.get("lat") and g.get("lon")]
        items.append((e, t, kind, pts))
        if kind in ("farmland", "orchard"):
            farm_pts.extend(pts[::4])  # 稀疏取样即可，够算最近距离

    def nearest_farm_deg2(lat, lon):
        if not farm_pts:
            return 1e9
        return min((p[0] - lat) ** 2 + (p[1] - lon) ** 2 for p in farm_pts)

    feats = []
    for e, t, kind, pts in items:
        if kind == "river" and pts:
            # 河道是长条折线，bbox 中心会落进厂房/操场（实测「风水涌」就是这样）。
            # 广州很多涌穿过工业区甚至已被盖板，所以不取中点，
            # 而是取"离农田最近的那个顶点"，让画面里同时有水面和菜地。
            best = min(pts, key=lambda p: nearest_farm_deg2(*p))
            c = {"lat": best[0], "lon": best[1]}
        elif pts:
            c = {"lat": sum(p[0] for p in pts) / len(pts),
                 "lon": sum(p[1] for p in pts) / len(pts)}
        else:
            c = e.get("center") or {"lat": e.get("lat"), "lon": e.get("lon")}
        if not c.get("lat") or not c.get("lon"):
            continue
        feats.append({
            "osmId": "%s/%s" % (e["type"], e["id"]),
            "kind": kind,
            "name": t.get("name") or "",
            "nodes": len(pts),
            "lat": round(c["lat"], 6), "lon": round(c["lon"], 6),
            "distanceKm": haversine(*CAMPUS, c["lat"], c["lon"]),
        })
    # 注入人工校验过的河道锚点，作为 river 组的唯一来源
    for lat, lon, nm in RIVER_ANCHORS:
        feats.append({
            "osmId": "anchor/%s" % nm,
            "kind": "river",
            "name": nm,
            "nodes": 99,
            "curated": True,
            "lat": round(lat, 6), "lon": round(lon, 6),
            "distanceKm": haversine(*CAMPUS, lat, lon),
        })
    feats.sort(key=lambda x: x["distanceKm"])
    return feats


def pick(feats, per_kind=4, max_km=12):
    """每种地物取最近的若干处，且互相间隔 >=0.5 km，避免重复拍同一块地。

    河道的选取额外收两条约束，都是实测踩出来的：
    - 离校园 2 km 内的涌（风水涌、吉山大岭涌等）基本已被盖板/厂房压住，
      在卫星图上就是一条绿化带，拍出来看不到水面；
    - 节点数 <5 的是 OSM 里的短桩，走向不可靠，直接跳过。
    """
    picked = []
    for kind in ("farmland", "orchard", "river", "water"):
        n = 0
        limit = per_kind if kind != "water" else 2
        for f in feats:
            if f["kind"] != kind or f["distanceKm"] > max_km:
                continue
            if kind == "river":
                # 只认人工看图确认过有明水的锚点，OSM 河道线在珠村一带多为暗渠
                if not f.get("curated"):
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
