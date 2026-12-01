# -*- coding: utf-8 -*-
"""云端乡镇级农田数据：建表、启动自愈灌数、只读接口。

与安装版共用同一份 township_evidence.json（随包复制到 webapp/township/）。
云端容器重建后 SQLite 会被清空，启动时从清单重新灌入，保证任何设备打开都能看到。
"""
import json
import time
from pathlib import Path

from flask import request

TOWNSHIP_SCHEMA = """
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


def register(app, ok, err, db, webapp: Path):
    manifest_path = webapp / "township" / "township_evidence.json"

    def _load_manifest():
        if not manifest_path.is_file():
            return None
        try:
            return json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception as e:
            print(f"[cloud] 乡镇清单读取失败: {e}", flush=True)
            return None

    def seed_township():
        """空库时灌入 11 区 + 27 镇街 + 全景 + 学校周边证据。"""
        m = _load_manifest()
        if not m or not m.get("townships"):
            return
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        with db() as c:
            c.executescript(TOWNSHIP_SCHEMA)
            if c.execute("SELECT COUNT(*) FROM township_farm").fetchone()[0]:
                # 老库补建全景表后也要能拿到全景
                if not c.execute("SELECT COUNT(*) FROM farm_panorama").fetchone()[0]:
                    for p in m.get("panoramas") or []:
                        c.execute("INSERT OR REPLACE INTO farm_panorama "
                                  "(id,title,image,town_id,district,town,lat,lng,type,note,create_time) "
                                  "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                                  (p.get("id"), p.get("title"), "/app" + (p.get("image") or ""),
                                   p.get("townId"), p.get("district"), p.get("town"),
                                   p.get("lat"), p.get("lng"), p.get("type"), p.get("note"), now))
                return
            for t in m["townships"]:
                s = t.get("sample") or {}
                c.execute(
                    "INSERT OR REPLACE INTO township_farm "
                    "(town_id,district,name,rep_lat,rep_lng,sample_lat,sample_lng,green,water,built,"
                    "offset_km,weather_json,name_check_json,image,photos_json,source,create_time) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (t.get("id"), t.get("district"), t.get("name"),
                     t.get("repLat"), t.get("repLng"), s.get("lat"), s.get("lng"),
                     s.get("green"), s.get("water"), s.get("built"), s.get("offsetKm"),
                     json.dumps(t.get("weather") or {}, ensure_ascii=False),
                     json.dumps(t.get("nameCheck") or {}, ensure_ascii=False),
                     "/app" + (t.get("image") or ""),
                     json.dumps([dict(p, file="/app" + p["file"]) for p in (t.get("photos") or [])],
                                ensure_ascii=False),
                     t.get("photoSource") or "Esri + Open-Meteo + 搜狗图片", now))
            for p in m.get("panoramas") or []:
                c.execute("INSERT OR REPLACE INTO farm_panorama "
                          "(id,title,image,town_id,district,town,lat,lng,type,note,create_time) "
                          "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                          (p.get("id"), p.get("title"), "/app" + (p.get("image") or ""),
                           p.get("townId"), p.get("district"), p.get("town"),
                           p.get("lat"), p.get("lng"), p.get("type"), p.get("note"), now))
            college = dict(m.get("college") or {})
            sample = dict(college.get("sample") or {})
            sample["image"] = "/app" + sample["image"] if sample.get("image") else ""
            sample["photos"] = [dict(p, file="/app" + p["file"]) for p in (sample.get("photos") or [])]
            college["sample"] = sample
            c.execute("INSERT OR REPLACE INTO township_meta (key,value) VALUES ('college',?)",
                      (json.dumps(college, ensure_ascii=False),))
            c.execute("INSERT OR REPLACE INTO township_meta (key,value) VALUES ('meta',?)",
                      (json.dumps(m.get("meta") or {}, ensure_ascii=False),))
            c.execute("INSERT OR REPLACE INTO township_meta (key,value) VALUES ('districts',?)",
                      (json.dumps([{**d, "image": "/app" + d["image"] if d.get("image") else ""}
                                   for d in (m.get("districts") or [])], ensure_ascii=False),))
        print(f"[cloud] 已灌入乡镇数据 {len(m['townships'])} 条 / 全景 {len(m.get('panoramas') or [])} 条", flush=True)

    @app.route("/township/evidence", methods=["GET"])
    def township_evidence():
        seed_township()
        try:
            with db() as c:
                towns = [dict(r) for r in c.execute("SELECT * FROM township_farm ORDER BY id")]
                panos = [dict(r) for r in c.execute("SELECT * FROM farm_panorama ORDER BY rowid")]
                meta_rows = {r["key"]: r["value"] for r in c.execute("SELECT * FROM township_meta")}
            for t in towns:
                t["weather"] = json.loads(t.pop("weather_json") or "{}")
                t["nameCheck"] = json.loads(t.pop("name_check_json") or "{}")
                t["photos"] = json.loads(t.pop("photos_json") or "[]")
                t["sample"] = {"lat": t.pop("sample_lat"), "lng": t.pop("sample_lng"),
                               "green": t.pop("green"), "water": t.pop("water"),
                               "built": t.pop("built"), "offsetKm": t.pop("offset_km")}
                t["repLat"] = t.pop("rep_lat")
                t["repLng"] = t.pop("rep_lng")
            for p in panos:
                p["townId"] = p.pop("town_id")
            return ok({
                "meta": json.loads(meta_rows.get("meta") or "{}"),
                "districts": json.loads(meta_rows.get("districts") or "[]"),
                "college": json.loads(meta_rows.get("college") or "{}"),
                "townships": towns,
                "panoramas": panos,
            })
        except Exception as e:
            return err(f"乡镇数据读取失败：{e}", "500")

    @app.route("/township/stitch-validation", methods=["GET"])
    def township_stitch_validation():
        """投影拼接视觉算法验证结果（SIFT 单应矩阵指标 + 结果图）。"""
        path = webapp / "panorama" / "stitch_validation.json"
        if not path.is_file():
            return err("暂无拼接验证数据", "404")
        try:
            return ok(json.loads(path.read_text(encoding="utf-8")))
        except Exception as e:
            return err(f"验证数据读取失败：{e}", "500")

    @app.route("/township/list", methods=["GET"])
    def township_list():
        resp = township_evidence()
        payload = resp.get_json()
        return ok(payload.get("data", {}).get("townships", []))

    @app.route("/township/panorama/list", methods=["GET"])
    def township_panorama_list():
        resp = township_evidence()
        payload = resp.get_json()
        return ok(payload.get("data", {}).get("panoramas", []))

    return seed_township
