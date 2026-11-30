#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""抓取广东省 21 地市真实公开数据（Open-Meteo 气象 + DataV 行政区划）。

数据源（均为公开、免密钥、可复现）：
  1. Open-Meteo Forecast/Historical API  https://open-meteo.com/ (CC-BY 4.0)
  2. DataV.GeoAtlas                      https://geo.datav.aliyun.com/areas_v3/bound/440000_full.json

输出：data/guangdong/guangdong_real_data.json
"""
import json
import time
import urllib.parse
import urllib.request
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
GEO = HERE / "guangdong_21cities.geojson"
OUT = HERE / "guangdong_real_data.json"


def get_json(url, retries=3):
    for i in range(retries):
        try:
            # 强制直连，绕开本机可能存在的坏代理
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(url, timeout=35) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:
            print(f"  retry {i + 1}/{retries}: {e}")
            time.sleep(1.2)
    raise RuntimeError("fetch failed: " + url)


def main():
    geo = json.loads(GEO.read_text(encoding="utf-8"))
    cities = []
    for f in geo["features"]:
        p = f["properties"]
        lng, lat = p["center"]
        cities.append({
            "adcode": str(p["adcode"]),
            "name": p["name"],
            "lng": round(float(lng), 6),
            "lat": round(float(lat), 6),
        })
    print(f"cities={len(cities)}")

    today = date.today()
    start = (today - timedelta(days=7)).isoformat()
    end = (today + timedelta(days=3)).isoformat()

    results = []
    for c in cities:
        print("fetching", c["name"], flush=True)
        q = urllib.parse.urlencode({
            "latitude": c["lat"],
            "longitude": c["lng"],
            "current": ",".join([
                "temperature_2m", "relative_humidity_2m", "apparent_temperature",
                "precipitation", "weather_code", "cloud_cover",
                "wind_speed_10m", "wind_direction_10m", "soil_moisture_0_to_1cm",
                "soil_temperature_0_to_7cm",
            ]),
            "daily": ",".join([
                "temperature_2m_max", "temperature_2m_min", "precipitation_sum",
                "wind_speed_10m_max", "shortwave_radiation_sum", "weather_code",
            ]),
            "hourly": "temperature_2m,relative_humidity_2m,precipitation",
            "timezone": "Asia/Shanghai",
            "start_date": start,
            "end_date": end,
        })
        d = get_json("https://api.open-meteo.com/v1/forecast?" + q)
        results.append({
            **c,
            "elevation": d.get("elevation"),
            "timezone": d.get("timezone"),
            "current": d.get("current"),
            "current_units": d.get("current_units"),
            "daily": d.get("daily"),
            "daily_units": d.get("daily_units"),
            # 每小时序列较大，仅保留最近 24 小时的切片用于曲线展示
            "hourly": {
                k: (v[:24] if isinstance(v, list) else v)
                for k, v in (d.get("hourly") or {}).items()
            } if d.get("hourly") else None,
            "source": "Open-Meteo (CC-BY 4.0)",
            "fetched_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        })

    payload = {
        "meta": {
            "province": "广东省",
            "adcode": "440000",
            "date_range": [start, end],
            "sources": [
                "Open-Meteo API https://open-meteo.com/ (CC-BY 4.0)",
                "DataV.GeoAtlas 广东省地级市边界 https://geo.datav.aliyun.com/",
            ],
            "note": "气象为 API 实测/预报值，非人工编造；地名与经纬度来自公开行政区划边界。",
        },
        "cities": results,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("wrote", OUT, OUT.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
