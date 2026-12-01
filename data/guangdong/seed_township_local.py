# -*- coding: utf-8 -*-
"""把乡镇级证据灌入安装版本地 MariaDB（只写自建表，不动任何业务/用户数据）。"""
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "data" / "guangdong" / "township_evidence.json"
MYSQL = r"D:\AgriSmartPlatform\runtime\mariadb\bin\mysql.exe"
DB = "smart-agriculture"


def esc(v):
    if v is None:
        return "NULL"
    s = str(v).replace("\\", "\\\\").replace("'", "\\'").replace("\n", "\\n").replace("\r", "")
    return "'" + s + "'"


def execute(stmts):
    payload = ";\n".join(stmts) + ";\n"
    p = subprocess.run([MYSQL, "-u", "root", "--host=127.0.0.1", "-P", "3306", "-D", DB,
                        "--default-character-set=utf8mb4"], input=payload,
                       capture_output=True, text=True, encoding="utf-8")
    if p.returncode:
        raise RuntimeError((p.stderr or p.stdout).strip())


def main():
    m = json.loads(MANIFEST.read_text(encoding="utf-8"))
    stmts = [
        """CREATE TABLE IF NOT EXISTS township_farm (
            town_id VARCHAR(32) PRIMARY KEY, district VARCHAR(32), name VARCHAR(64),
            rep_lat DOUBLE, rep_lng DOUBLE, sample_lat DOUBLE, sample_lng DOUBLE,
            green DOUBLE, water DOUBLE, built DOUBLE, offset_km DOUBLE,
            weather_json TEXT, name_check_json TEXT, image VARCHAR(255),
            photos_json TEXT, source VARCHAR(255), create_time VARCHAR(32)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
        """CREATE TABLE IF NOT EXISTS farm_panorama (
            id VARCHAR(32) PRIMARY KEY, title VARCHAR(128), image VARCHAR(255),
            town_id VARCHAR(32), district VARCHAR(32), town VARCHAR(64),
            lat DOUBLE, lng DOUBLE, type VARCHAR(32), note VARCHAR(500), create_time VARCHAR(32)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
        """CREATE TABLE IF NOT EXISTS township_meta (
            k VARCHAR(32) PRIMARY KEY, v LONGTEXT
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
        "DELETE FROM township_farm",
        "DELETE FROM farm_panorama",
        "DELETE FROM township_meta",
    ]
    for t in m["townships"]:
        s = t.get("sample") or {}
        stmts.append(
            "INSERT INTO township_farm VALUES (" + ",".join([
                esc(t["id"]), esc(t["district"]), esc(t["name"]),
                esc(t.get("repLat")), esc(t.get("repLng")), esc(s.get("lat")), esc(s.get("lng")),
                esc(s.get("green")), esc(s.get("water")), esc(s.get("built")), esc(s.get("offsetKm")),
                esc(json.dumps(t.get("weather") or {}, ensure_ascii=False)),
                esc(json.dumps(t.get("nameCheck") or {}, ensure_ascii=False)),
                esc(t.get("image")), esc(json.dumps(t.get("photos") or [], ensure_ascii=False)),
                esc(t.get("photoSource")), esc((m.get("meta") or {}).get("fetchedAt")),
            ]) + ")")
    for p in m.get("panoramas") or []:
        stmts.append("INSERT INTO farm_panorama VALUES (" + ",".join([
            esc(p.get("id")), esc(p.get("title")), esc(p.get("image")),
            esc(p.get("townId")), esc(p.get("district")), esc(p.get("town")),
            esc(p.get("lat")), esc(p.get("lng")), esc(p.get("type")), esc(p.get("note")),
            esc((m.get("meta") or {}).get("fetchedAt")),
        ]) + ")")
    for k, v in (("meta", m.get("meta") or {}), ("college", m.get("college") or {}),
                 ("districts", m.get("districts") or [])):
        stmts.append("INSERT INTO township_meta VALUES (" + esc(k) + "," +
                     esc(json.dumps(v, ensure_ascii=False)) + ")")
    execute(stmts)
    print("本地 MariaDB 已灌入", len(m["townships"]), "镇街 /",
          len(m.get("panoramas") or []), "全景")


if __name__ == "__main__":
    main()
