# -*- coding: utf-8 -*-
"""把广东 21 市真实数据灌进云端站点数据库（cloud/data/agri.db）。

云端站点是 Flask + SQLite 单进程版，与本地安装版的 MariaDB 是两套库，
但展示的数据必须一致，所以这里用同一份 field_evidence.json 生成：
  · field_evidence    21 行：卫星实景图 + 实测气象 + 土壤含水量 + 来源
  · farm_scene        21 个实景孪生场景（share_code = GDEV + adcode）
  · farm_scene_photo  21 张实景照片
  · agri_post         21 条带来源的数据心得

幂等：只重建这四张表，不触碰 sys_user / diagnosis_record / ble_* / inspection_*。
"""
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "data" / "guangdong" / "field_evidence.json"
DB = ROOT / "cloud" / "data" / "agri.db"
# 云端站点把前端挂在 /app/ 下，静态图片随 webapp 一起发布
IMG_PREFIX = "/app"

SCHEMA = """
CREATE TABLE IF NOT EXISTS field_evidence (
    adcode          TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    lng             REAL,
    lat             REAL,
    bbox            TEXT,
    image           TEXT,
    image_bytes     INTEGER,
    crop_hint       TEXT,
    temperature     REAL,
    humidity        INTEGER,
    precipitation   REAL,
    wind_speed      REAL,
    soil_moisture   REAL,
    weather_text    TEXT,
    observed_at     TEXT,
    data_source     TEXT
);

CREATE TABLE IF NOT EXISTS farm_scene (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    title       TEXT NOT NULL,
    location    TEXT,
    crop        TEXT,
    description TEXT,
    cover_url   TEXT,
    photo_count INTEGER DEFAULT 0,
    view_count  INTEGER DEFAULT 0,
    like_count  INTEGER DEFAULT 0,
    is_public   INTEGER DEFAULT 1,
    share_code  TEXT UNIQUE,
    adcode      TEXT,
    create_time TEXT,
    update_time TEXT
);

CREATE TABLE IF NOT EXISTS farm_scene_photo (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    scene_id      INTEGER NOT NULL,
    url           TEXT NOT NULL,
    seq           INTEGER DEFAULT 0,
    angle_deg     INTEGER DEFAULT 0,
    caption       TEXT,
    hotspot_label TEXT,
    hotspot_note  TEXT
);

CREATE TABLE IF NOT EXISTS agri_post (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       INTEGER NOT NULL,
    content       TEXT,
    images        TEXT,
    tags          TEXT,
    scene_id      INTEGER,
    farm_id       INTEGER,
    visibility    INTEGER DEFAULT 1,
    like_count    INTEGER DEFAULT 0,
    comment_count INTEGER DEFAULT 0,
    create_time   TEXT
);

CREATE TABLE IF NOT EXISTS agri_post_comment (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id     INTEGER NOT NULL,
    user_id     INTEGER NOT NULL,
    content     TEXT NOT NULL,
    create_time TEXT
);

CREATE TABLE IF NOT EXISTS agri_post_like (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id     INTEGER NOT NULL,
    user_id     INTEGER NOT NULL,
    create_time TEXT,
    UNIQUE (post_id, user_id)
);
"""


def main():
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    meta = manifest.get("meta", {})
    cities = manifest["cities"]
    now = meta.get("fetchedAt", "").replace("T", " ")[:19]
    attribution = meta.get("imagery", {}).get("attribution", "Esri")

    conn = sqlite3.connect(DB)
    try:
        cur = conn.cursor()
        for stmt in SCHEMA.split(";"):
            if stmt.strip():
                cur.execute(stmt)

        # 只清自建证据数据，保留账号与业务记录
        cur.execute("DELETE FROM agri_post")
        cur.execute("DELETE FROM farm_scene_photo")
        cur.execute("DELETE FROM farm_scene")
        cur.execute("DELETE FROM field_evidence")

        owner = cur.execute("SELECT id FROM sys_user ORDER BY id LIMIT 1").fetchone()
        owner_id = owner[0] if owner else 1

        for c in cities:
            code = c["adcode"]
            name = c["name"]
            w = c["weather"]
            url = f"{IMG_PREFIX}{c['image']}"
            cur.execute(
                "INSERT INTO field_evidence (adcode,name,lng,lat,bbox,image,image_bytes,crop_hint,"
                "temperature,humidity,precipitation,wind_speed,soil_moisture,weather_text,observed_at,data_source)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (code, name, c["lng"], c["lat"], c["bbox"], url, c.get("imageBytes"),
                 c.get("cropHint"), w.get("temperature"), w.get("humidity"),
                 w.get("precipitation"), w.get("windSpeed"), w.get("soilMoisture"),
                 w.get("weatherText"), (w.get("time") or "").replace("T", " "),
                 c.get("dataSource")),
            )

            title = f"粤·{name} 卫星实景地块"
            location = f"广东省{name}（{c['lng']:.4f},{c['lat']:.4f}）"
            desc = (
                f"{name}公开数据实景：气象实测 {w.get('time', '').replace('T', ' ')} "
                f"{w.get('temperature')}℃ / 湿度 {w.get('humidity')}% / "
                f"土壤体积含水量 {w.get('soilMoisture')} m³/m³ / {w.get('weatherText')}。"
                f"影像为地市中心周边约 0.2°×0.2° 的 Esri World Imagery 卫星实景；"
                f"作物标签为公开产业布局参考，不是当年官方种植面积统计。"
            )
            cur.execute(
                "INSERT INTO farm_scene (user_id,title,location,crop,description,cover_url,"
                "photo_count,view_count,like_count,is_public,share_code,adcode,create_time,update_time)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (owner_id, title, location, c.get("cropHint"), desc, url,
                 1, 0, 0, 1, "GDEV" + code, code, now, now),
            )
            scene_id = cur.lastrowid
            cur.execute(
                "INSERT INTO farm_scene_photo (scene_id,url,seq,angle_deg,caption,hotspot_label,hotspot_note)"
                " VALUES (?,?,?,?,?,?,?)",
                (scene_id, url, 0, 0, f"{name}行政中心周边遥感实景", "耕地分布",
                 f"署名：{attribution}"),
            )

            content = (
                f"【数据实景·{name}】{w.get('weatherText')} {w.get('temperature')}℃，湿度 {w.get('humidity')}%，"
                f"土壤含水量 {w.get('soilMoisture')} m³/m³（约田间持水量 "
                f"{min(100, max(0, round(float(w.get('soilMoisture') or 0) / 0.35 * 100)))}%），"
                f"风速 {w.get('windSpeed')} m/s。作物布局参考：{c.get('cropHint')}。"
                f"图片来源：Esri World Imagery；气象来源：Open-Meteo（CC-BY 4.0）；"
                f"边界来源：DataV.GeoAtlas。"
            )
            cur.execute(
                "INSERT INTO agri_post (user_id,content,images,tags,scene_id,farm_id,visibility,"
                "like_count,comment_count,create_time) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (owner_id, content, url, "广东真实数据,农田实景", scene_id, None, 1, 0, 0, now),
            )

        conn.commit()
        counts = {
            t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            for t in ("field_evidence", "farm_scene", "farm_scene_photo", "agri_post")
        }
        print("SEEDED", counts)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
