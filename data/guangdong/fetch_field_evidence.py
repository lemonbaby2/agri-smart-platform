# -*- coding: utf-8 -*-
"""为广东 21 市 3D 数字孪生/实景孪生抓取可追溯的公开证据数据。

已实测可达的公开源：
- DataV.GeoAtlas：行政边界与地市中心（guangdong_21cities.geojson / guangdong_real_data.json）
- Open-Meteo（CC-BY 4.0）：逐市实测/预报气象（guangdong_real_data.json）
- Esri World Imagery MapServer/export：逐市中心周边卫星实景图（本脚本）

注意：Esri World Imagery 使用必须保留署名：
  Esri, Maxar, Earthstar Geographics, and the GIS User Community
用途为本项目非商业教学演示；正式商业部署请按 Esri 条款改用自有影像源。
"""
import json
import math
import shutil
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "data" / "guangdong" / "guangdong_real_data.json"
IMG_DIR = ROOT / "data" / "guangdong" / "field_images"
STATIC_DIR = ROOT / "backend" / "src" / "main" / "resources" / "static" / "guangdong"
OUT = ROOT / "data" / "guangdong" / "field_evidence.json"

ESRI_EXPORT = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/export"
ATTRIBUTION = "Esri, Maxar, Earthstar Geographics, and the GIS User Community"

# 与 seed_guangdong.py 保持一致；这是公开产业布局常识标签，不是当年官方种植面积统计。
CROP_BY_CITY = {
    "广州市": "叶菜,番茄", "韶关市": "水稻,烟叶", "深圳市": "叶菜,草莓",
    "珠海市": "水产,水稻", "汕头市": "水稻,蔬菜", "佛山市": "桑葚,蔬菜",
    "江门市": "水稻,陈皮", "湛江市": "甘蔗,菠萝", "茂名市": "荔枝,龙眼",
    "肇庆市": "水稻,蔬菜", "惠州市": "荔枝,蔬菜", "梅州市": "茶叶,柚子",
    "汕尾市": "水稻,水产", "河源市": "茶叶,猕猴桃", "阳江市": "荔枝,水稻",
    "清远市": "清远鸡,茶叶", "东莞市": "蔬菜,花卉", "中山市": "水产,蔬菜",
    "潮州市": "茶叶,柑橘", "揭阳市": "蔬菜,青橄榄", "云浮市": "蚕桑,水稻",
}

WMO = {0: "晴", 1: "晴间多云", 2: "多云", 3: "阴", 45: "雾", 48: "冻雾",
       51: "轻毛毛雨", 53: "毛毛雨", 55: "强毛毛雨", 61: "小雨", 63: "中雨",
       65: "大雨", 71: "小雪", 73: "中雪", 75: "大雪", 80: "阵雨", 81: "中阵雨",
       82: "强阵雨", 95: "雷阵雨", 96: "雷暴伴冰雹", 99: "强雷暴伴冰雹"}

# 绕过系统代理，使用直连（当前机器上集群代理不稳定）。
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def fetch_image(lng: float, lat: float, dest: Path):
    # 市中心周边约 0.2° x 0.2°，足以看到城区、水系与周边农田格局。
    delta = 0.10
    bbox = f"{lng-delta:.5f},{lat-delta:.5f},{lng+delta:.5f},{lat+delta:.5f}"
    query = urllib.parse.urlencode({
        "bbox": bbox, "bboxSR": "4326", "imageSR": "4326",
        "size": "640,480", "format": "jpg", "f": "image",
    })
    req = urllib.request.Request(ESRI_EXPORT + "?" + query,
                                 headers={"User-Agent": "agri-smart-platform/1.0"})
    with opener.open(req, timeout=60) as r:
        data = r.read()
    if len(data) < 5000:
        raise RuntimeError(f"影像过小，疑似错误响应: {len(data)} bytes")
    dest.write_bytes(data)
    return bbox, len(data)


def main():
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    STATIC_DIR.mkdir(parents=True, exist_ok=True)
    data = json.loads(SRC.read_text(encoding="utf-8"))
    now = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")

    cities = []
    for c in data["cities"]:
        adcode = str(c["adcode"])
        name = c["name"]
        lng = float(c["lng"])
        lat = float(c["lat"])
        img = IMG_DIR / f"{adcode}.jpg"
        bbox, size = fetch_image(lng, lat, img)
        shutil.copyfile(img, STATIC_DIR / f"{adcode}.jpg")

        cur = c.get("current", {})
        wmo = cur.get("weather_code")
        cities.append({
            "adcode": adcode,
            "name": name,
            "lng": lng,
            "lat": lat,
            "bbox": bbox,
            "image": f"/guangdong/{adcode}.jpg",
            "imageBytes": size,
            "cropHint": CROP_BY_CITY.get(name, "水稻,蔬菜"),
            "weather": {
                "temperature": cur.get("temperature_2m"),
                "humidity": cur.get("relative_humidity_2m"),
                "precipitation": cur.get("precipitation"),
                "windSpeed": cur.get("wind_speed_10m"),
                "soilMoisture": cur.get("soil_moisture_0_to_1cm"),
                "weatherText": WMO.get(wmo, "未知"),
                "time": cur.get("time"),
            },
            "dataSource": f"Open-Meteo(CC-BY 4.0) 气象 + Esri World Imagery 卫星实景 + DataV 行政边界",
        })
        print(f"[OK] {name} {adcode} {size} bytes")

    manifest = {
        "meta": {
            "province": "广东省",
            "fetchedAt": now,
            "cityCount": len(cities),
            "imagery": {
                "source": "Esri World Imagery MapServer/export",
                "url": ESRI_EXPORT,
                "attribution": ATTRIBUTION,
                "licenseNote": "Esri World Imagery 仅供非商业教学演示；转发需保留署名，商业部署请替换自有影像源。",
            },
            "weather": {
                "source": "Open-Meteo Forecast API",
                "url": "https://open-meteo.com/",
                "license": "CC-BY 4.0",
            },
            "boundary": {
                "source": "DataV.GeoAtlas 广东省 21 市边界",
                "url": "https://geo.datav.aliyun.com/areas_v3/bound/440000_full.json",
            },
            "officialAreaNote": "当前网络下广东统计年鉴站点拒绝自动访问，未取得可复核的 21 市官方耕地面积；本数据包不编造面积字段。",
        },
        "cities": cities,
    }
    OUT.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    shutil.copyfile(OUT, STATIC_DIR / "field_evidence.json")
    print(f"完成: {OUT} / {len(cities)} 市 / 图片目录 {IMG_DIR}")


if __name__ == "__main__":
    main()
