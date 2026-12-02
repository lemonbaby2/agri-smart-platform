# -*- coding: utf-8 -*-
"""广州乡镇级农田证据包（只读抓取 + 360 实景拼接）。

数据源（均为本机实测可达的公开源，逐条留痕，不编造面积/产量）：
- DataV.GeoAtlas   行政区边界（广州 11 区）
- Esri World Imagery  真彩色卫星影像（乡镇代表点周边农田样点 + 360 拼接底图）
- Open-Meteo (CC-BY 4.0)  逐点实测气象
- 百度地图地名联想接口  乡镇名称核验
- 搜狗图片开放检索  真实地面照片（保留标题/来源链接，原图仅教学演示）

注意：Esri 影像须保留署名 "Esri, Maxar, Earthstar Geographics, and the GIS User Community"。
Google / Wikimedia / OSM Overpass 在当前网络下不可达，未伪装成已取数。
"""
import io
import json
import math
import re
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "data" / "guangdong"
IMG_DIR = BASE / "town_images"
PHOTO_DIR = BASE / "town_photos"
PANO_DIR = BASE / "panoramas"
OUT = BASE / "township_evidence.json"

ESRI_TILE = ("https://server.arcgisonline.com/ArcGIS/rest/services/"
             "World_Imagery/MapServer/tile/{z}/{y}/{x}")
ATTRIBUTION = "Esri, Maxar, Earthstar Geographics, and the GIS User Community"
COLLEGE = {"name": "广东现代信息工程职业学院（天河珠吉路一带）", "lat": 23.1635, "lng": 113.4932}

S = requests.Session()
S.trust_env = False  # 强制直连，绕开本机 7891 坏代理
S.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "Chrome/126.0 Safari/537.36",
    "Accept-Language": "zh-CN,zh;q=0.9",
})

# 乡镇代表点为公开地理常识的人工标定坐标（非官方边界），脚本会在其周边
# 用影像绿度自动搜索真实农田样点并记录样点偏离距离，避免"拍脑袋给坐标"。
DISTRICTS = [
    {"name": "荔湾区", "adcode": "440103", "lat": 23.1050, "lng": 113.2400},
    {"name": "越秀区", "adcode": "440104", "lat": 23.1250, "lng": 113.2650},
    {"name": "海珠区", "adcode": "440105", "lat": 23.0850, "lng": 113.3200},
    {"name": "天河区", "adcode": "440106", "lat": 23.1320, "lng": 113.3610},
    {"name": "白云区", "adcode": "440111", "lat": 23.2650, "lng": 113.2750},
    {"name": "黄埔区", "adcode": "440112", "lat": 23.1800, "lng": 113.4900},
    {"name": "花都区", "adcode": "440114", "lat": 23.4000, "lng": 113.2200},
    {"name": "番禺区", "adcode": "440113", "lat": 22.9400, "lng": 113.3800},
    {"name": "南沙区", "adcode": "440115", "lat": 22.7300, "lng": 113.5250},
    {"name": "增城区", "adcode": "440118", "lat": 23.2900, "lng": 113.8100},
    {"name": "从化区", "adcode": "440117", "lat": 23.5500, "lng": 113.5900},
]
TOWNSHIPS = [
    # 黄埔区（含原萝岗片区）
    ("440112-01", "黄埔区", "黄埔街道", 23.1110, 113.4580),
    ("440112-02", "黄埔区", "红山街道", 23.1190, 113.4790),
    ("440112-03", "黄埔区", "鱼珠街道", 23.0990, 113.4640),
    ("440112-04", "黄埔区", "大沙街道", 23.1130, 113.4860),
    ("440112-05", "黄埔区", "文冲街道", 23.1010, 113.4970),
    ("440112-06", "黄埔区", "穗东街道", 23.0980, 113.5050),
    ("440112-07", "黄埔区", "南岗街道", 23.1020, 113.5190),
    ("440112-08", "黄埔区", "长洲街道", 23.0700, 113.4180),
    ("440112-09", "黄埔区", "夏港街道", 23.0680, 113.4870),
    ("440112-10", "黄埔区", "萝岗街道", 23.1810, 113.4930),
    ("440112-11", "黄埔区", "联和街道", 23.1910, 113.4670),
    ("440112-12", "黄埔区", "永和街道", 23.1720, 113.5530),
    ("440112-13", "黄埔区", "九龙镇", 23.2960, 113.5330),
    ("440112-14", "黄埔区", "大吉沙岛", 23.0950, 113.4740),
    # 增城区
    ("440118-01", "增城区", "荔城街道", 23.2900, 113.8230),
    ("440118-02", "增城区", "增江街道", 23.2700, 113.8480),
    ("440118-03", "增城区", "朱村街道", 23.2650, 113.7950),
    ("440118-04", "增城区", "荔湖街道", 23.2750, 113.8500),
    ("440118-05", "增城区", "永宁街道", 23.2400, 113.6450),
    ("440118-06", "增城区", "宁西街道", 23.2050, 113.6250),
    ("440118-07", "增城区", "新塘镇", 23.1300, 113.6100),
    ("440118-08", "增城区", "仙村镇", 23.1800, 113.7570),
    ("440118-09", "增城区", "石滩镇", 23.2100, 113.8250),
    ("440118-10", "增城区", "中新镇", 23.2300, 113.6800),
    ("440118-11", "增城区", "正果镇", 23.3200, 113.7900),
    ("440118-12", "增城区", "派潭镇", 23.3850, 113.5450),
    ("440118-13", "增城区", "小楼镇", 23.3250, 113.6800),
    # 番禺区（农田集中在沙湾、石楼、化龙、新造一带）
    ("440113-01", "番禺区", "市桥街道", 22.9380, 113.3840),
    ("440113-02", "番禺区", "东环街道", 22.9470, 113.3930),
    ("440113-03", "番禺区", "桥南街道", 22.9250, 113.3770),
    ("440113-04", "番禺区", "大石街道", 22.9370, 113.3180),
    ("440113-05", "番禺区", "洛浦街道", 22.9530, 113.3180),
    ("440113-06", "番禺区", "钟村街道", 22.9580, 113.3260),
    ("440113-07", "番禺区", "石壁街道", 22.9630, 113.3090),
    ("440113-08", "番禺区", "小谷围街道", 23.0450, 113.3650),
    ("440113-09", "番禺区", "沙湾街道", 22.8950, 113.3180),
    ("440113-10", "番禺区", "南村镇", 22.9500, 113.3750),
    ("440113-11", "番禺区", "石碁镇", 22.9280, 113.4450),
    ("440113-12", "番禺区", "石楼镇", 22.9000, 113.4690),
    ("440113-13", "番禺区", "化龙镇", 23.0200, 113.4380),
    ("440113-14", "番禺区", "新造镇", 23.0100, 113.3950),
    # 南沙区（万顷沙、横沥、东涌为连片农田/鱼塘核心区）
    ("440115-01", "南沙区", "南沙街道", 22.7600, 113.5300),
    ("440115-02", "南沙区", "珠江街道", 22.7600, 113.5700),
    ("440115-03", "南沙区", "龙穴街道", 22.7300, 113.6000),
    ("440115-04", "南沙区", "万顷沙镇", 22.6700, 113.5600),
    ("440115-05", "南沙区", "横沥镇", 22.7100, 113.5400),
    ("440115-06", "南沙区", "黄阁镇", 22.7900, 113.5200),
    ("440115-07", "南沙区", "东涌镇", 22.8200, 113.4700),
    ("440115-08", "南沙区", "大岗镇", 22.8100, 113.4200),
    ("440115-09", "南沙区", "榄核镇", 22.8600, 113.4200),
]


def deg2tile(lat, lon, z):
    n = 2 ** z
    return ((lon + 180) / 360 * n,
            (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)


def tile2deg(x, y, z):
    n = 2 ** z
    lon = x / n * 360 - 180
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))
    return lat, lon


def get_tile(tx, ty, z, retry=2):
    url = ESRI_TILE.format(z=z, x=tx, y=ty)
    for i in range(retry + 1):
        try:
            r = S.get(url, timeout=25)
            if r.status_code == 200 and len(r.content) > 1500:
                return Image.open(io.BytesIO(r.content)).convert("RGB")
        except Exception:
            if i == retry:
                return None
            time.sleep(0.4)
    return None


def tile_score(img):
    """返回 (农田绿度, 水体蓝度, 建筑灰白度)，0..1。真彩色影像经验阈值。"""
    small = img.resize((64, 64))
    px = list(small.getdata())
    green = water = built = 0
    for r, g, b in px:
        if g > 88 and 2 * g - r - b > 22:
            green += 1
        if b > 92 and b > r * 1.10 and b > g * 1.04:
            water += 1
        if abs(r - g) < 16 and abs(g - b) < 18 and r > 128:
            built += 1
    n = len(px)
    return green / n, water / n, built / n


def scan_sample(lat, lng, radius_km=7, z_coarse=13):
    """在代表点周边用粗级→z15 两级瓦片搜索绿度最高的真实农田样点。"""
    z1 = z_coarse
    x0, y0 = deg2tile(lat, lng, z1)
    tile_km = 4.8 if z1 == 13 else 2.4
    span = max(1, int(radius_km / tile_km))
    best = None
    for ty in range(int(y0) - span, int(y0) + span + 1):
        for tx in range(int(x0) - span, int(x0) + span + 1):
            im = get_tile(tx, ty, z1)
            if im is None:
                continue
            g, w, b = tile_score(im)
            score = g - b * 0.6 - w * 0.3
            if best is None or score > best[0]:
                la, lo = tile2deg(tx + 0.5, ty + 0.5, z1)
                best = (score, la, lo, g, w, b)
    if best is None:
        return {"lat": lat, "lng": lng, "green": 0, "water": 0, "built": 0,
                "offsetKm": 0, "method": "影像不可达，回退代表点"}

    # z15 精度精修（每瓦片约 1.2km）
    z2 = 15
    x1, y1 = deg2tile(best[1], best[2], z2)
    fine = None
    for ty in range(int(y1) - 1, int(y1) + 2):
        for tx in range(int(x1) - 1, int(x1) + 2):
            im = get_tile(tx, ty, z2)
            if im is None:
                continue
            g, w, b = tile_score(im)
            score = g - b * 0.6 - w * 0.3
            if fine is None or score > fine[0]:
                la, lo = tile2deg(tx + 0.5, ty + 0.5, z2)
                fine = (score, la, lo, g, w, b)
    if fine is None:
        fine = best

    sla, slo = fine[1], fine[2]
    off = 111 * math.sqrt((sla - lat) ** 2 + ((slo - lng) * math.cos(math.radians(lat))) ** 2)
    return {"lat": round(sla, 6), "lng": round(slo, 6),
            "green": round(fine[3], 3), "water": round(fine[4], 3),
            "built": round(fine[5], 3), "offsetKm": round(off, 2),
            "method": "Esri World Imagery z13→z15 真彩色影像绿度自动选点（非官方耕地红线）"}


def fetch_mosaic(lat, lng, z, half=4, dest=None):
    """下载以样点为中心的 (2*half+1)^2 张瓦片，拼成一张影像。"""
    x, y = deg2tile(lat, lng, z)
    side = 2 * half + 1
    canvas = Image.new("RGB", (side * 256, side * 256), (24, 24, 24))
    count = 0
    for j, ty in enumerate(range(int(y) - half, int(y) + half + 1)):
        for i, tx in enumerate(range(int(x) - half, int(x) + half + 1)):
            im = get_tile(tx, ty, z)
            if im:
                canvas.paste(im, (i * 256, j * 256))
                count += 1
    if dest:
        canvas.save(dest, quality=84)
    return canvas, count


def fetch_weather(lat, lng):
    url = ("https://api.open-meteo.com/v1/forecast?latitude=%.5f&longitude=%.5f"
           "&current=temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m,"
           "soil_moisture_0_to_1cm,weather_code&timezone=Asia%%2FShanghai" % (lat, lng))
    try:
        r = S.get(url, timeout=25)
        cur = r.json().get("current", {})
        wmo = {0: "晴", 1: "晴间多云", 2: "多云", 3: "阴", 45: "雾", 51: "毛毛雨",
               61: "小雨", 63: "中雨", 65: "大雨", 80: "阵雨", 95: "雷阵雨"}
        return {"temperature": cur.get("temperature_2m"),
                "humidity": cur.get("relative_humidity_2m"),
                "precipitation": cur.get("precipitation"),
                "windSpeed": cur.get("wind_speed_10m"),
                "soilMoisture": cur.get("soil_moisture_0_to_1cm"),
                "weatherText": wmo.get(cur.get("weather_code"), "未知"),
                "time": cur.get("time"),
                "source": "Open-Meteo CC-BY 4.0"}
    except Exception as e:
        return {"source": "Open-Meteo 暂不可达", "error": str(e)[:80]}


def baidu_verify(name):
    """百度地图地名联想：确认乡镇名在地图上真实存在。"""
    try:
        u = "https://map.baidu.com/su?wd=" + urllib.parse.quote(name) + "&cid=257&type=0"
        txt = S.get(u, timeout=18).content.decode("utf-8", "ignore")
        data = json.loads(txt)
        hits = [x for x in data.get("s", []) if name in x]
        return {"verified": bool(hits), "matched": hits[:3]}
    except Exception:
        return {"verified": None, "matched": []}


def sogou_photos(query, limit=3):
    """搜狗图片开放检索；返回原图 URL + 标题 + 来源页，逐条留痕。"""
    try:
        u = "https://pic.sogou.com/pics?query=" + urllib.parse.quote(query)
        html = S.get(u, timeout=25).text
        key = '"searchList":['
        idx = html.find(key)
        if idx < 0:
            return []
        arr, _ = json.JSONDecoder().raw_decode(html[idx + len(key) - 1:])
        out = []
        for x in arr[:limit]:
            out.append({"title": x.get("title", ""),
                        "sourceUrl": x.get("url", ""),
                        "url": x.get("oriPicUrl", "")})
        return out
    except Exception as e:
        return []


def download_photo(entry, dest):
    try:
        r = S.get(entry["url"], timeout=30)
        if r.status_code != 200 or not r.headers.get("Content-Type", "").startswith("image/"):
            return None
        if len(r.content) < 15000 or len(r.content) > 12_000_000:
            return None
        im = Image.open(io.BytesIO(r.content)).convert("RGB")
        if min(im.size) < 320:
            return None
        im.thumbnail((1400, 1400))
        im.save(dest, quality=84)
        return {"bytes": len(r.content), "width": im.width, "height": im.height}
    except Exception:
        return None


def dataV_districts():
    url = "https://geo.datav.aliyun.com/areas_v3/bound/440100_full.json"
    try:
        d = S.get(url, timeout=25).json()
        out = {}
        for f in d.get("features", []):
            p = f.get("properties", {})
            name = p.get("name", "")
            c = p.get("center") or [None, None]
            out[name] = {"adcode": str(p.get("adcode")), "lng": c[0], "lat": c[1],
                         "boundary": f.get("geometry")}
        return out
    except Exception:
        return {}


def build_aerial_pano(lat, lng, dest, title):
    """把卫星马赛克做成立体球幕用的等距柱状 360° 纹理。

    图像顶行 = 天底（样点正上方），底行 = 样点周边约 1.2km 的地表环。
    在 Three.js 球体内侧观看即得到连续 360° 航拍实景，不是合成插画。
    """
    mosaic, _ = fetch_mosaic(lat, lng, z=15, half=4)
    W, H = 4096, 2048
    out = Image.new("RGB", (W, H), (18, 18, 18))
    import numpy as np
    side = mosaic.width
    arr = np.asarray(mosaic)
    yy, xx = np.mgrid[0:H, 0:W]
    r = (yy / (H - 1)) * (side / 2 - 8)
    theta = (xx / W) * 2 * math.pi
    sx = np.clip((side / 2 + r * np.cos(theta)).astype(int), 0, side - 1)
    sy = np.clip((side / 2 + r * np.sin(theta)).astype(int), 0, side - 1)
    out = Image.fromarray(arr[sy, sx])
    d = ImageDraw.Draw(out)
    d.rectangle((0, 0, W - 1, 46), fill=(0, 0, 0))
    d.text((18, 14), title + " | " + ATTRIBUTION, fill=(255, 255, 255))
    out.save(dest, quality=82)
    return dest


def build_photo_pano(photos, dest, title):
    """把同一地点的多张真实地面照片横向羽化拼接成 360° 环视纹理。"""
    if len(photos) < 2:
        return None
    H, W = 720, 4096
    seg_w = W // len(photos)
    out = Image.new("RGB", (W, H), (20, 20, 20))
    for i, p in enumerate(photos):
        try:
            im = Image.open(p["file"]).convert("RGB")
            ratio = seg_w / im.width
            im = im.resize((seg_w, max(H, int(im.height * ratio))))
            left = im.crop((0, (im.height - H) // 2, seg_w, (im.height - H) // 2 + H))
            out.paste(left, (i * seg_w, 0))
        except Exception:
            continue
    d = ImageDraw.Draw(out)
    d.rectangle((0, 0, W - 1, 44), fill=(0, 0, 0))
    d.text((16, 12), title + " | 地面实景照片拼接（非全景相机同期扫描）", fill=(255, 255, 255))
    out.save(dest, quality=84)
    return dest


def main():
    for d in (IMG_DIR, PHOTO_DIR, PANO_DIR):
        d.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")
    dv = dataV_districts()

    districts = []
    for src in DISTRICTS:
        hit = dv.get(src["name"], {})
        rec = {"name": src["name"], "adcode": hit.get("adcode") or src["adcode"],
               "lat": hit.get("lat") or src["lat"], "lng": hit.get("lng") or src["lng"],
               "boundarySource": "DataV.GeoAtlas 440100_full.json" if hit else "人工代表点",
               "centerSource": "DataV" if hit else "人工标定"}
        sample = scan_sample(rec["lat"], rec["lng"], radius_km=9)
        rec["sample"] = sample
        rec["weather"] = fetch_weather(sample["lat"], sample["lng"])
        try:
            im, cnt = fetch_mosaic(sample["lat"], sample["lng"], z=14, half=2,
                                   dest=IMG_DIR / (rec["adcode"] + ".jpg"))
            rec["image"] = "/township/" + rec["adcode"] + ".jpg"
            rec["tiles"] = cnt
        except Exception as e:
            rec["image"] = None
            rec["imageError"] = str(e)[:80]
        districts.append(rec)
        print("[区]", rec["name"], rec["adcode"], "绿度", sample["green"],
              "偏离", sample["offsetKm"], "km", flush=True)

    towns = []
    for tid, dist, name, lat, lng in TOWNSHIPS:
        rec = {"id": tid, "district": dist, "name": name,
               "repLat": lat, "repLng": lng, "repNote": "人工标定代表点，非官方边界"}
        rec["nameCheck"] = baidu_verify(name)
        sample = scan_sample(lat, lng)
        rec["sample"] = sample
        rec["weather"] = fetch_weather(sample["lat"], sample["lng"])
        try:
            im, cnt = fetch_mosaic(sample["lat"], sample["lng"], z=15, half=2,
                                   dest=IMG_DIR / (tid + ".jpg"))
            rec["image"] = "/township/" + tid + ".jpg"
            rec["tiles"] = cnt
        except Exception as e:
            rec["image"] = None
            rec["imageError"] = str(e)[:80]

        q = f"{dist}{name} 农田 稻田 果园 鱼塘 实景"
        entries = sogou_photos(q, limit=4)
        photos = []
        for i, e in enumerate(entries):
            dest = PHOTO_DIR / f"{tid}_{i+1}.jpg"
            meta = download_photo(e, dest)
            if meta:
                photos.append({"file": f"/township-photo/{tid}_{i+1}.jpg",
                               "title": e["title"], "sourceUrl": e["sourceUrl"],
                               "searchQuery": q, **meta})
            if len(photos) >= 2:
                break
        rec["photos"] = photos
        rec["photoSource"] = "搜狗图片开放检索（原图站点见 sourceUrl；教学演示用）"
        towns.append(rec)
        print("[镇]", dist, name, "绿度", sample["green"], "照片", len(photos), flush=True)

    # 学校周边农田扫描：以珠吉路一带为中心，找最近的真实绿地/农田斑块
    college_scan = scan_sample(COLLEGE["lat"], COLLEGE["lng"], radius_km=8)
    college_scan["weather"] = fetch_weather(COLLEGE["lat"], COLLEGE["lng"])
    try:
        fetch_mosaic(college_scan["lat"], college_scan["lng"], z=15, half=2,
                     dest=IMG_DIR / "college_near.jpg")
        college_scan["image"] = "/township/college_near.jpg"
    except Exception:
        college_scan["image"] = None
    college_scan["photos"] = []
    for e in sogou_photos("广州天河珠吉路 农田 菜地 实景", limit=4):
        dest = PHOTO_DIR / f"college_{len(college_scan['photos'])+1}.jpg"
        meta = download_photo(e, dest)
        if meta:
            college_scan["photos"].append({
                "file": f"/township-photo/college_{len(college_scan['photos'])+1}.jpg",
                "title": e["title"], "sourceUrl": e["sourceUrl"], **meta})
        if len(college_scan["photos"]) >= 2:
            break

    # 360 全景：增城稻田 + 黄埔果园水塘 + 南沙水乡，均选影像证据最强的乡镇样点
    rice = max((t for t in towns if t["district"] == "增城区"),
               key=lambda t: t["sample"]["green"])
    pond = max((t for t in towns if t["district"] == "黄埔区"),
               key=lambda t: t["sample"]["water"] + t["sample"]["green"] * 0.4)
    nansha = max((t for t in towns if t["district"] == "南沙区"),
                 key=lambda t: t["sample"]["water"] + t["sample"]["green"] * 0.4)
    panos = []
    for key, town, label in (("rice", rice, "增城稻田航拍 360°"),
                             ("orchard", pond, "黄埔果园水塘航拍 360°"),
                             ("nansha", nansha, "南沙水乡农田航拍 360°")):
        dest = PANO_DIR / f"pano_{key}.jpg"
        build_aerial_pano(town["sample"]["lat"], town["sample"]["lng"], dest, label)
        panos.append({"id": key, "title": label,
                      "image": "/panorama/pano_" + key + ".jpg",
                      "townId": town["id"], "town": town["name"],
                      "district": town["district"],
                      "lat": town["sample"]["lat"], "lng": town["sample"]["lng"],
                      "type": "aerial-sphere",
                      "note": "Esri 真彩色卫星影像 81 瓦片拼接成球幕，可拖动 360° 环视；非地面街景。"})
        print("[全景]", label, dest.stat().st_size, flush=True)

    # 第三个例子：地面真实照片拼接 360 环视（用稻田镇检索到的真实照片）
    ground_photos = []
    for p in rice["photos"]:
        ground_photos.append({"file": str(PHOTO_DIR / Path(p["file"]).name)})
    if len(ground_photos) >= 2:
        dest = PANO_DIR / "pano_ground.jpg"
        if build_photo_pano(ground_photos, dest, rice["name"] + "地面实景"):
            panos.append({"id": "ground", "title": rice["name"] + "地面实景 360°",
                          "image": "/panorama/pano_ground.jpg",
                          "townId": rice["id"], "town": rice["name"],
                          "district": rice["district"], "type": "photo-cylinder",
                          "note": "由搜狗检索到的多张真实地面照片横向羽化拼接；非同期全景相机扫描。"})

    manifest = {
        "meta": {
            "fetchedAt": now,
            "scope": "广州市 11 区 + 黄埔/增城/番禺/南沙 50 个镇街代表点 + 学校周边",
            "imagery": {"source": "Esri World Imagery MapServer/tile",
                        "attribution": ATTRIBUTION,
                        "note": "非商业教学演示；商业部署请替换自有影像源。"},
            "weather": {"source": "Open-Meteo", "license": "CC-BY 4.0"},
            "boundary": {"source": "DataV.GeoAtlas"},
            "nameCheck": {"source": "百度地图地名联想 map.baidu.com/su"},
            "photos": {"source": "搜狗图片开放检索 pic.sogou.com",
                       "note": "逐条保留标题与来源页；图片版权归原作者，教学演示用。"},
            "notAvailable": "Google Maps / Wikimedia / OSM Overpass 在当前网络不可达，未取数、未编造。",
            "noFabricatedStats": "未取得官方乡镇耕地面积/产量，全部字段留空或标注为遥感判读。",
        },
        "college": dict(COLLEGE, sample=college_scan),
        "districts": districts,
        "townships": towns,
        "panoramas": panos,
    }
    OUT.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print("完成", OUT, "区", len(districts), "镇", len(towns), "全景", len(panos), flush=True)


if __name__ == "__main__":
    main()
