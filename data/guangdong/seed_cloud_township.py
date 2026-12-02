# -*- coding: utf-8 -*-
"""用最新 township_evidence.json 强制刷新云端 SQLite。

只覆盖本系统自建的 3 张表（township_farm / farm_panorama / township_meta），
不触碰账号、农友圈、模型等其他业务表。路径前缀与 cloud/cloud_township_api.py
保持一致（/app），保证云端容器启动后读到的仍是同一份数据。
"""
import json
import sqlite3
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "data" / "guangdong" / "township_evidence.json"
DB = ROOT / "cloud" / "data" / "agri.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS township_farm (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    town_id         TEXT UNIQUE NOT NULL,
    district        TEXT,
    name            TEXT,
    rep_lat         REAL,
    rep_lng         REAL,
    sample_lat      REAL,
    sample_lng      REAL,
    green           REAL,
    water           REAL,
    built           REAL,
    offset_km       REAL,
    weather_json    TEXT,
    name_check_json TEXT,
    image           TEXT,
    photos_json     TEXT,
    source          TEXT,
    create_time     TEXT
);
CREATE TABLE IF NOT EXISTS farm_panorama (
    id           TEXT PRIMARY KEY,
    title        TEXT,
    image        TEXT,
    town_id      TEXT,
    district     TEXT,
    town         TEXT,
    lat          REAL,
    lng          REAL,
    type         TEXT,
    note         TEXT,
    create_time  TEXT
);
CREATE TABLE IF NOT EXISTS township_meta (
    key          TEXT PRIMARY KEY,
    value        TEXT
);
"""


def app(path):
    return "/app" + path if path else ""


def main():
    if not MANIFEST.is_file():
        raise SystemExit("缺少 township_evidence.json，请先运行 fetch_township_evidence.py")
    m = json.loads(MANIFEST.read_text(encoding="utf-8"))
    now = time.strftime("%Y-%m-%d %H:%M:%S")

    DB.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB)
    try:
        con.executescript(SCHEMA)
        con.execute("DELETE FROM township_farm")
        con.execute("DELETE FROM farm_panorama")
        con.execute("DELETE FROM township_meta")

        for t in m.get("townships") or []:
            s = t.get("sample") or {}
            con.execute(
                "INSERT INTO township_farm "
                "(town_id,district,name,rep_lat,rep_lng,sample_lat,sample_lng,green,water,built,"
                "offset_km,weather_json,name_check_json,image,photos_json,source,create_time) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (t.get("id"), t.get("district"), t.get("name"),
                 t.get("repLat"), t.get("repLng"), s.get("lat"), s.get("lng"),
                 s.get("green"), s.get("water"), s.get("built"), s.get("offsetKm"),
                 json.dumps(t.get("weather") or {}, ensure_ascii=False),
                 json.dumps(t.get("nameCheck") or {}, ensure_ascii=False),
                 app(t.get("image")),
                 json.dumps([dict(p, file=app(p["file"])) for p in (t.get("photos") or [])],
                            ensure_ascii=False),
                 t.get("photoSource") or "Esri + Open-Meteo + 搜狗图片", now))

        for p in m.get("panoramas") or []:
            con.execute(
                "INSERT INTO farm_panorama "
                "(id,title,image,town_id,district,town,lat,lng,type,note,create_time) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (p.get("id"), p.get("title"), app(p.get("image")),
                 p.get("townId"), p.get("district"), p.get("town"),
                 p.get("lat"), p.get("lng"), p.get("type"), p.get("note"), now))

        college = dict(m.get("college") or {})
        sample = dict(college.get("sample") or {})
        sample["image"] = app(sample.get("image"))
        sample["photos"] = [dict(p, file=app(p["file"])) for p in (sample.get("photos") or [])]
        college["sample"] = sample
        meta = {
            "college": college,
            "meta": m.get("meta") or {},
            "districts": [{**d, "image": app(d.get("image"))} for d in (m.get("districts") or [])],
        }
        for k, v in meta.items():
            con.execute("INSERT OR REPLACE INTO township_meta (key,value) VALUES (?,?)",
                        (k, json.dumps(v, ensure_ascii=False)))
        con.commit()
    finally:
        con.close()
    print("云端 SQLite 已刷新", len(m.get("townships") or []), "镇街 /",
          len(m.get("panoramas") or []), "全景 /", DB)


if __name__ == "__main__":
    main()
