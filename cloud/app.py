# -*- coding: utf-8 -*-
"""
慧眼农诊 · 云端单端口版
================================================================
部署目标：WorkBuddy sites 沙箱（单端口 / 单进程，无外部数据库）。

与本地安装版的差别：
  · 原来 Java(Spring Boot) + MariaDB + Python 三个进程，这里合并为一个 Flask 进程
  · 数据库从 MariaDB 换成 SQLite（随应用文件落盘，无需额外服务）
  · 推理仍是同一套 ONNX 模型与知识库，结果与本地版一致
  · 前端复用同一份 Vue 构建产物，挂在 /app/ 子路径

启动：python app.py   （监听 $PORT，默认 8080）
"""

import os
import io
import json
import sys
import time
import uuid
import hmac
import math
import base64
import hashlib
import socket
import sqlite3
import traceback
import urllib.request
from pathlib import Path

from flask import request, send_from_directory, redirect, jsonify, Response

# ---------------------------------------------------------------- 出站强制 IPv4
# Tailscale Funnel 域名同时解析出 AAAA（2a00:dd80::/32），而运行环境普遍只有 IPv4
# 出口。默认 getaddrinfo 会优先返回 IPv6，导致连到 Funnel 时直接超时。
# 这里把出站解析改成 IPv4 优先，只有在没有 A 记录时才回退 IPv6。
_orig_getaddrinfo = socket.getaddrinfo


def _ipv4_first(host, port, family=0, type=0, proto=0, flags=0):
    infos = _orig_getaddrinfo(host, port, family, type, proto, flags)
    if family in (socket.AF_INET, socket.AF_INET6):
        return infos
    v4 = [i for i in infos if i[0] == socket.AF_INET]
    return v4 if v4 else infos


socket.getaddrinfo = _ipv4_first

BASE = Path(__file__).resolve().parent
# 嵌入式 Python 的 _pth 会限制 sys.path，显式把本目录放进搜索路径
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

# ---- 先修正知识库路径，再导入诊断引擎（它的默认相对路径是按本地安装目录算的）----
import diagnosis_service as ds

ds.KB_PATH = BASE / "knowledge" / "disease_kb.json"

app = ds.app
WEBAPP = BASE / "webapp"

# ------------------------------------------------------------
# 数据库位置：必须放在「部署同步范围之外」。
#
# 历史故障根因：库文件原来是 cloud/data/agri.db 且被 git 跟踪，而发布时
# 上传的是整个 cloud/ 目录 —— 于是每次发布都用仓库里那份很旧的库，
# 把线上库整体覆盖掉，用户新注册的账号全部消失。表现就是
# 「注册老是失败 / 昨天注册的今天登不上 / 用户名被占用 / 好友突然没了」。
#
#   cloud/data/agri.db   随包种子库（只在首次初始化时当模板，之后只读）
#   ../.cloud-runtime/   线上真正在用的库 —— 位于 cloud/ 之外，
#                        发布只同步 cloud/，所以永远不会被覆盖
# ------------------------------------------------------------
import shutil  # noqa: E402

DATA_DIR = BASE / "data"
SEED_DB = DATA_DIR / "agri.db"


def _pick_runtime_dir():
    """挑一个「发布时不覆盖、且当前确实可写」的目录存运行期库。

    优先级：环境变量 AGRI_DATA_DIR → cloud/ 的同级 .cloud-runtime → cloud/data/runtime。
    后两级都做真实写入探测：容器里根目录可能只读，mkdir 成功不代表能写，
    探测失败就降级，绝不让服务因为挑目录而启动不了。
    """
    env_dir = os.environ.get("AGRI_DATA_DIR")
    cands = [Path(env_dir)] if env_dir else []
    cands += [BASE.parent / ".cloud-runtime", DATA_DIR / "runtime"]
    for p in cands:
        try:
            p.mkdir(parents=True, exist_ok=True)
            probe = p / ".writable_probe"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            return p
        except Exception as e:
            print(f"[cloud] 运行期目录不可用 {p}: {type(e).__name__}: {e}", flush=True)
    return DATA_DIR / "runtime"


RUNTIME_DIR = _pick_runtime_dir()
DB_PATH = RUNTIME_DIR / "agri.db"
if not DB_PATH.is_file() and SEED_DB.is_file():
    # 只在线上库还不存在时用种子库铺一次底，之后永不覆盖
    try:
        shutil.copy2(SEED_DB, DB_PATH)
        print(f"[cloud] 首次初始化，从种子库复制 {SEED_DB.name} → {RUNTIME_DIR}", flush=True)
    except Exception as e:
        print(f"[cloud] 种子库复制失败: {e}", flush=True)

# Flask 自带的 /static 路由在 app 创建时就注册了，且优先于后加的同名路由。
# 直接把它的目录指向前端构建产物，省得再注册一条抢不到的规则。
app.static_folder = str(WEBAPP / "static")
app.static_url_path = "/static"

# ============================================================
#  统一返回体（与 Java 版 Result 结构保持字段一致，前端无需改动）
# ============================================================


def ok(data=None, msg=""):
    return jsonify({"code": "200", "msg": msg, "data": data})


def err(msg, code="500"):
    return jsonify({"code": code, "msg": msg, "data": None})


# ============================================================
#  极简存储层：SQLite
# ============================================================

SCHEMA = """
CREATE TABLE IF NOT EXISTS diagnosis_record (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    crop            TEXT,
    crop_cn         TEXT,
    disease_cn      TEXT,
    confidence      REAL,
    severity_cn     TEXT,
    lesion_ratio    REAL,
    health_score    REAL,
    deficiency_key  TEXT,
    conclusion      TEXT,
    growth_json     TEXT,
    plan_json       TEXT,
    elapsed_ms      INTEGER,
    create_time     TEXT
);
"""

USERS_SCHEMA = """
CREATE TABLE IF NOT EXISTS sys_user (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    username          TEXT UNIQUE NOT NULL,
    password          TEXT NOT NULL,
    nickname          TEXT,
    role              TEXT DEFAULT 'ROLE_USER',
    avatar_url        TEXT,
    security_question TEXT,
    security_answer   TEXT,
    create_time       TEXT
);

-- 好友申请：一条记录就是一次「A 想加 B」。
-- status = pending 待对方处理 / accepted 已同意 / rejected 已拒绝 / canceled 申请方撤回
CREATE TABLE IF NOT EXISTS friend_request (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    from_id     INTEGER NOT NULL,
    to_id       INTEGER NOT NULL,
    message     TEXT,
    status      TEXT NOT NULL DEFAULT 'pending',
    create_time TEXT,
    update_time TEXT,
    UNIQUE (from_id, to_id)
);

-- 好友关系：双向各存一条（A→B 与 B→A），查询任意方向都是单表索引
CREATE TABLE IF NOT EXISTS friendship (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    friend_id   INTEGER NOT NULL,
    create_time TEXT,
    UNIQUE (user_id, friend_id)
);

-- 在线状态：前端每 20 秒打一次心跳，60 秒内有心跳即视为在线
CREATE TABLE IF NOT EXISTS user_presence (
    user_id   INTEGER PRIMARY KEY,
    last_seen INTEGER
);

CREATE INDEX IF NOT EXISTS idx_friend_request_to ON friend_request (to_id, status);
CREATE INDEX IF NOT EXISTS idx_friend_request_from ON friend_request (from_id, status);
CREATE INDEX IF NOT EXISTS idx_friendship_user ON friendship (user_id);
"""

FIELD_SCHEMA = """
CREATE TABLE IF NOT EXISTS ble_reading (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id    TEXT,
    device_name  TEXT,
    plot_code    TEXT,
    temperature  REAL,
    humidity     REAL,
    pressure     REAL,
    battery      INTEGER,
    raw_hex      TEXT,
    source       TEXT,
    read_at      TEXT
);

CREATE TABLE IF NOT EXISTS inspection_beacon (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    plot_code    TEXT NOT NULL,
    plot_name    TEXT,
    beacon_uuid  TEXT NOT NULL,
    major        INTEGER DEFAULT 0,
    minor        INTEGER DEFAULT 0,
    enabled      INTEGER DEFAULT 1,
    UNIQUE (beacon_uuid, major, minor)
);

CREATE TABLE IF NOT EXISTS inspection_record (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id      INTEGER,
    username     TEXT,
    plot_code    TEXT,
    plot_name    TEXT,
    beacon_uuid  TEXT,
    major        INTEGER,
    minor        INTEGER,
    rssi         INTEGER,
    distance     REAL,
    temperature  REAL,
    humidity     REAL,
    remark       TEXT,
    check_time   TEXT
);

-- ────────────────────────────────────────────────────────────
--  大棚硬件网关（STM32 + ESP32，见 docs/04_蓝牙底层与大棚网关接入.md）
--  gh_device    设备台账：谁在线、最后心跳、走哪条通道
--  gh_telemetry 遥测流水：S 帧逐条落库，前端画曲线
--  gh_command   下行命令队列：网页写、网关轮询取、板端应答后标已执行
-- ────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS gh_device (
    device_id    TEXT PRIMARY KEY,
    device_name  TEXT,
    plot_code    TEXT,
    transport    TEXT,
    firmware     TEXT,
    last_seen    TEXT,
    created_at   TEXT
);

CREATE TABLE IF NOT EXISTS gh_telemetry (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id    TEXT,
    device_name  TEXT,
    plot_code    TEXT,
    lux          INTEGER,
    temperature  INTEGER,
    humidity     INTEGER,
    mode         INTEGER,
    led          INTEGER,
    fan          INTEGER,
    pump         INTEGER,
    jdq          INTEGER,
    beep         INTEGER,
    th_lux       INTEGER,
    th_temp_up   INTEGER,
    th_temp_lo   INTEGER,
    th_humi      INTEGER,
    raw          TEXT,
    transport    TEXT,
    read_at      TEXT
);

CREATE INDEX IF NOT EXISTS idx_gh_tele_dev ON gh_telemetry (device_id, id);

CREATE TABLE IF NOT EXISTS gh_command (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id    TEXT NOT NULL,
    cmd          TEXT NOT NULL,
    status       TEXT DEFAULT 'pending',
    result       TEXT,
    created_at   TEXT,
    picked_at    TEXT
);

CREATE INDEX IF NOT EXISTS idx_gh_cmd_dev ON gh_command (device_id, status);

-- ---------------------------------------------------------------
-- 广东实景地块 / 社区帖子 / 卫星证据
-- 这五张表原本只存在于 data/agri.db 种子库里，种子库缺失时
-- /community/* 会因 "no such table" 直接 500。这里补齐建表语句，
-- 让「没有种子库」的部署也能正常出空列表，而不是报错。
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS field_evidence (
    adcode          TEXT PRIMARY KEY,
    name            TEXT,
    lng             REAL,
    lat             REAL,
    bbox            TEXT,
    image           TEXT,
    image_bytes     INTEGER,
    crop_hint       TEXT,
    temperature     REAL,
    humidity        REAL,
    precipitation   REAL,
    wind_speed      REAL,
    soil_moisture   REAL,
    weather_text    TEXT,
    observed_at     TEXT,
    data_source     TEXT
);

CREATE TABLE IF NOT EXISTS farm_scene (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER,
    title           TEXT,
    location        TEXT,
    crop            TEXT,
    description     TEXT,
    cover_url       TEXT,
    photo_count     INTEGER DEFAULT 0,
    view_count      INTEGER DEFAULT 0,
    like_count      INTEGER DEFAULT 0,
    is_public       INTEGER DEFAULT 1,
    share_code      TEXT,
    adcode          TEXT,
    create_time     TEXT,
    update_time     TEXT
);

CREATE TABLE IF NOT EXISTS farm_scene_photo (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    scene_id        INTEGER,
    url             TEXT,
    seq             INTEGER DEFAULT 0,
    angle_deg       INTEGER DEFAULT 0,
    caption         TEXT,
    hotspot_label   TEXT,
    hotspot_note    TEXT
);

CREATE TABLE IF NOT EXISTS agri_post (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER,
    content         TEXT,
    images          TEXT,
    tags            TEXT,
    scene_id        INTEGER,
    farm_id         INTEGER,
    visibility      INTEGER DEFAULT 1,
    like_count      INTEGER DEFAULT 0,
    comment_count   INTEGER DEFAULT 0,
    create_time     TEXT
);

CREATE TABLE IF NOT EXISTS agri_post_comment (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id         INTEGER,
    user_id         INTEGER,
    content         TEXT,
    create_time     TEXT
);

CREATE INDEX IF NOT EXISTS idx_scene_user ON farm_scene (user_id);
CREATE INDEX IF NOT EXISTS idx_scene_photo ON farm_scene_photo (scene_id, seq);
CREATE INDEX IF NOT EXISTS idx_post_scene ON agri_post (scene_id, visibility);
CREATE INDEX IF NOT EXISTS idx_post_user ON agri_post (user_id);
CREATE INDEX IF NOT EXISTS idx_comment_post ON agri_post_comment (post_id);
"""

# 前端读的是驼峰字段，SQL 里直接起别名，省掉一层转换
HISTORY_COLS = """
    id, crop, crop_cn AS cropCn, disease_cn AS diseaseCn, confidence,
    severity_cn AS severityCn, lesion_ratio AS lesionRatio,
    health_score AS healthScore, deficiency_key AS deficiencyKey,
    conclusion, growth_json AS growthJson, plan_json AS planJson,
    elapsed_ms AS elapsedMs, create_time AS createTime
"""


def db():
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with db() as c:
        c.executescript(SCHEMA)
        c.executescript(USERS_SCHEMA)
        c.executescript(FIELD_SCHEMA)
    restore_users_from_snapshot()
    seed_admin()
    seed_beacons()
    seed_guangdong()
    try:
        SEED_TOWNSHIP()
    except Exception as _e:
        print(f"[cloud] 乡镇数据初始化失败: {_e}", flush=True)
    # 兜底：确保 seed_admin 建的账号也进快照
    save_user_snapshot()
    with db() as c:
        n = c.execute("SELECT COUNT(*) FROM sys_user").fetchone()[0]
    print(f"[cloud] 账号库就绪：{DB_PATH}（共 {n} 个账号）", flush=True)


# ------------------------------------------------------------
#  账号快照：账号数据的「第二份保险」
#
#  线上库已经是运行期库（data/runtime/agri.db），正常发布不会再覆盖它。
#  但沙箱若被整体销毁重建，运行期库会跟着消失，此时靠快照自愈。
#
#  · ../.cloud-runtime/user_snapshot.json  运行期权威副本（每次注册/改密后立即重写）
#  · data/user_snapshot.json               随包种子（只读，首次铺底用）
#
#  两者都只存 PBKDF2 哈希，不存明文密码。
# ------------------------------------------------------------
USER_SNAPSHOT = RUNTIME_DIR / "user_snapshot.json"
USER_SNAPSHOT_SEED = DATA_DIR / "user_snapshot.json"

_USER_EXPORT_COLS = ("id,username,password,nickname,role,avatar_url,"
                     "security_question,security_answer,create_time")


def _snapshot_candidates():
    """运行期副本优先，其次随包种子。"""
    for p in (USER_SNAPSHOT, USER_SNAPSHOT_SEED):
        if p.is_file():
            yield p


def _load_user_snapshot():
    for path in _snapshot_candidates():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            users = data.get("users") or []
            if users:
                return users
        except Exception as e:
            print(f"[cloud] 账号快照读取失败 {path.name}: {e}", flush=True)
    return []


def save_user_snapshot():
    """把当前 sys_user 全量导出成快照。

    注册、改密、密保变更后都必须调用：这样即使运行期库哪天丢了，
    账号也能从快照原样恢复，用户不会遇到「注册过却登不上」。
    """
    try:
        with db() as c:
            rows = c.execute(f"SELECT {_USER_EXPORT_COLS} FROM sys_user ORDER BY id").fetchall()
        users = [dict(r) for r in rows]
        payload = json.dumps({"version": 1, "users": users}, ensure_ascii=False, indent=2)
        USER_SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
        tmp = USER_SNAPSHOT.with_suffix(".tmp")
        tmp.write_text(payload, encoding="utf-8")
        os.replace(tmp, USER_SNAPSHOT)   # 原子替换，避免写一半被打断
        return len(users)
    except Exception as e:
        print(f"[cloud] 账号快照写入失败: {e}", flush=True)
        return 0


def restore_users_from_snapshot():
    """启动时把快照里的账号并入运行期库（只增不改，绝不覆盖线上已改的密码）。"""
    users = _load_user_snapshot()
    if not users:
        return
    restored = 0
    with db() as c:
        for u in users:
            name = (u.get("username") or "").strip()
            if not name:
                continue
            if c.execute("SELECT 1 FROM sys_user WHERE username = ?", (name,)).fetchone():
                continue
            # 快照里的 id 可能和库里现存 id 撞车（例如都从 1 开始），撞了就交给自增
            uid = u.get("id")
            if uid is not None and c.execute(
                    "SELECT 1 FROM sys_user WHERE id = ?", (uid,)).fetchone():
                uid = None
            if uid is None:
                c.execute(
                    "INSERT INTO sys_user "
                    "(username,password,nickname,role,avatar_url,security_question,"
                    "security_answer,create_time) VALUES (?,?,?,?,?,?,?,?)",
                    (name, u.get("password"), u.get("nickname"),
                     u.get("role") or "ROLE_USER", u.get("avatar_url"),
                     u.get("security_question"), u.get("security_answer"),
                     u.get("create_time")))
            else:
                c.execute(
                    "INSERT OR REPLACE INTO sys_user "
                    "(id,username,password,nickname,role,avatar_url,security_question,"
                    "security_answer,create_time) VALUES (?,?,?,?,?,?,?,?,?)",
                    (uid, name, u.get("password"), u.get("nickname"),
                     u.get("role") or "ROLE_USER", u.get("avatar_url"),
                     u.get("security_question"), u.get("security_answer"),
                     u.get("create_time")))
            restored += 1
    if restored:
        print(f"[cloud] 已从快照恢复 {restored} 个用户账号", flush=True)
    # 快照可能比库还旧，顺手把库的全量再写一遍，保证快照始终是最新并集
    save_user_snapshot()


def seed_guangdong():
    """首次部署把广东 21 市真实数据灌进 SQLite。

    云端容器的 *.db 不进 Git，所以数据必须能在启动时自愈：
    读 webapp/guangdong/field_evidence.json（与本地安装版同一份清单），
    生成 field_evidence / farm_scene / farm_scene_photo / agri_post 四张表的数据。
    已有数据时直接返回，不重复写入。
    """
    manifest_path = WEBAPP / "guangdong" / "field_evidence.json"
    if not manifest_path.is_file():
        return
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"[cloud] 广东数据清单读取失败: {e}", flush=True)
        return
    cities = manifest.get("cities") or []
    if not cities:
        return
    now = (manifest.get("meta", {}).get("fetchedAt") or "").replace("T", " ")[:19]
    attribution = manifest.get("meta", {}).get("imagery", {}).get("attribution", "Esri")
    with db() as c:
        # 沙盒全新空库时这些表尚未创建（建表脚本不在发行包内），
        # 直接跳过灌数，不能让启动失败。
        exists = c.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='field_evidence'"
        ).fetchone()
        if not exists:
            print("[cloud] field_evidence 表不存在，跳过广东数据灌入", flush=True)
            return
        done = c.execute("SELECT COUNT(*) FROM field_evidence").fetchone()[0]
        if done:
            return
        owner = c.execute("SELECT id FROM sys_user ORDER BY id LIMIT 1").fetchone()
        owner_id = owner[0] if owner else 1
        for ct in cities:
            url = "/app" + ct["image"]
            w = ct.get("weather") or {}
            c.execute(
                "INSERT OR REPLACE INTO field_evidence (adcode,name,lng,lat,bbox,image,image_bytes,"
                "crop_hint,temperature,humidity,precipitation,wind_speed,soil_moisture,weather_text,"
                "observed_at,data_source) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (ct["adcode"], ct["name"], ct["lng"], ct["lat"], ct["bbox"], url,
                 ct.get("imageBytes"), ct.get("cropHint"), w.get("temperature"), w.get("humidity"),
                 w.get("precipitation"), w.get("windSpeed"), w.get("soilMoisture"),
                 w.get("weatherText"), (w.get("time") or "").replace("T", " "),
                 ct.get("dataSource")))
            c.execute(
                "INSERT INTO farm_scene (user_id,title,location,crop,description,cover_url,"
                "photo_count,view_count,like_count,is_public,share_code,adcode,create_time,update_time)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (owner_id, f"粤·{ct['name']} 卫星实景地块",
                 f"广东省{ct['name']}（{ct['lng']:.4f},{ct['lat']:.4f}）", ct.get("cropHint"),
                 f"{ct['name']}公开数据实景：气象实测 {(w.get('time') or '').replace('T', ' ')} "
                 f"{w.get('temperature')}℃ / 湿度 {w.get('humidity')}% / "
                 f"土壤体积含水量 {w.get('soilMoisture')} m³/m³ / {w.get('weatherText')}。"
                 f"影像为地市中心周边约 0.2°×0.2° 的 Esri World Imagery 卫星实景。",
                 url, 1, 0, 0, 1, "GDEV" + ct["adcode"], ct["adcode"], now, now))
            scene_id = c.execute("SELECT last_insert_rowid()").fetchone()[0]
            c.execute(
                "INSERT INTO farm_scene_photo (scene_id,url,seq,angle_deg,caption,hotspot_label,hotspot_note)"
                " VALUES (?,?,?,?,?,?,?)",
                (scene_id, url, 0, 0, f"{ct['name']}行政中心周边遥感实景", "耕地分布",
                 f"署名：{attribution}"))
            soil_pct = min(100, max(0, round(float(w.get("soilMoisture") or 0) / 0.35 * 100)))
            c.execute(
                "INSERT INTO agri_post (user_id,content,images,tags,scene_id,farm_id,visibility,"
                "like_count,comment_count,create_time) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (owner_id,
                 f"【数据实景·{ct['name']}】{w.get('weatherText')} {w.get('temperature')}℃，"
                 f"湿度 {w.get('humidity')}%，土壤含水量 {w.get('soilMoisture')} m³/m³"
                 f"（约田间持水量 {soil_pct}%），风速 {w.get('windSpeed')} m/s。"
                 f"作物布局参考：{ct.get('cropHint')}。图片来源：Esri World Imagery；"
                 f"气象来源：Open-Meteo（CC-BY 4.0）；边界来源：DataV.GeoAtlas。",
                 url, "广东真实数据,农田实景", scene_id, None, 1, 0, 0, now))
    print(f"[cloud] 广东 21 市数据已入库（{len(cities)} 市）", flush=True)


def seed_beacons():
    """首次部署塞几条示例信标，手机上扫到就能直接演示打卡。"""
    sample = [
        ("A1", "1 号大棚 · 番茄区", "f7826da6-4fa2-4e98-8024-bc5b71e0893e", 1, 1),
        ("A2", "2 号大棚 · 草莓区", "f7826da6-4fa2-4e98-8024-bc5b71e0893e", 1, 2),
        ("B1", "3 号大棚 · 育苗区", "f7826da6-4fa2-4e98-8024-bc5b71e0893e", 2, 1),
    ]
    with db() as c:
        n = c.execute("SELECT COUNT(*) FROM inspection_beacon").fetchone()[0]
        if n:
            return
        for row in sample:
            try:
                c.execute(
                    "INSERT INTO inspection_beacon (plot_code, plot_name, beacon_uuid, major, minor, enabled) "
                    "VALUES (?,?,?,?,?,1)", row)
            except sqlite3.IntegrityError:
                pass


def save_record(crop_cn, result, elapsed_ms):
    """从诊断结果里挑出要长期保留的字段。图片不入库。"""
    dg = result.get("diagnosis") or {}
    growth = result.get("growth") or {}
    primary = dg.get("primary") or {}
    sev = dg.get("severity") or {}
    dfc = dg.get("deficiency") or {}
    with db() as c:
        c.execute(
            """INSERT INTO diagnosis_record
               (crop, crop_cn, disease_cn, confidence, severity_cn, lesion_ratio,
                health_score, deficiency_key, conclusion, growth_json, plan_json,
                elapsed_ms, create_time)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                result.get("crop"),
                crop_cn,
                primary.get("name_cn"),
                float(primary.get("confidence") or 0),
                sev.get("level_cn"),
                float(growth.get("lesion_ratio") or 0),
                float(growth.get("health_score") or 0),
                dfc.get("key"),
                dg.get("health_conclusion"),
                json.dumps(growth, ensure_ascii=False),
                json.dumps(dg.get("plan") or {}, ensure_ascii=False),
                int(elapsed_ms or 0),
                time.strftime("%Y-%m-%d %H:%M:%S"),
            ),
        )


# ============================================================
#  账号体系：SQLite 真实落库（注册 / 登录 / 密保找回）
#  之前这里只硬编码了单个 admin，/user/register 被兜底路由吃掉返回空成功，
#  于是「注册提示成功、登录却提示密码错误」。现在改成真正的用户表。
# ============================================================

# 前端路由守卫会解析 token 的 payload 并检查 exp，
# 所以必须签发标准的三段式 JWT（普通随机串会被判为过期而踢回登录页）。
JWT_SECRET = os.environ.get("JWT_SECRET", "agri-cloud-demo-secret-2026").encode()
JWT_TTL = 7 * 86400
PBKDF2_ROUNDS = 120000

# 版本探针：用来确认线上跑的到底是哪一版代码（排查过「改了没生效」）
BUILD_TAG = "2026-12-02-2040-friends-final"


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _b64url_dec(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def hash_password(plain: str) -> str:
    salt = hashlib.sha256(os.urandom(16)).hexdigest()[:16]
    dk = hashlib.pbkdf2_hmac("sha256", plain.encode(), salt.encode(), PBKDF2_ROUNDS)
    return f"pbkdf2${PBKDF2_ROUNDS}${salt}${dk.hex()}"


def verify_password(plain: str, stored: str) -> bool:
    try:
        algo, rounds, salt, digest = (stored or "").split("$")
        if algo != "pbkdf2":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", plain.encode(), salt.encode(), int(rounds))
        return hmac.compare_digest(dk.hex(), digest)
    except Exception:
        return False


def make_token(sub="1"):
    header = {"alg": "HS256", "typ": "JWT"}
    now = int(time.time())
    payload = {"sub": str(sub), "iat": now, "exp": now + JWT_TTL,
               "iss": "agri-cloud"}
    seg = ".".join([
        _b64url(json.dumps(header, separators=(",", ":")).encode()),
        _b64url(json.dumps(payload, separators=(",", ":")).encode()),
    ])
    sig = hmac.new(JWT_SECRET, seg.encode(), hashlib.sha256).digest()
    return f"{seg}.{_b64url(sig)}"


def token_sub():
    """取出用户 id；取不到返回 None。

    踩过的坑（实测结论，别再改回去）：
      · WorkBuddy .host 网关会把 Authorization 头**整个替换成它自己的 JWT**
        （payload 里 iss=cloudstudio.net，没有 sub），所以拿 header 永远解析不出用户；
      · query 参数会被网关清空（sharecode 会被搬进 x-wb-share-code 头）。
    因此 token 走 POST 请求体，这里按「body → query → header」的顺序逐个试，
    取第一个能解出 sub 的，避免被网关的 JWT 抢先命中。
    """
    cands = []

    if request.method not in ("GET", "HEAD", "OPTIONS"):
        try:
            body = request.get_json(silent=True) or {}
        except Exception:
            body = {}
        bt = body.get("token") if isinstance(body, dict) else None
        if bt:
            cands.append(str(bt))

    qt = request.args.get("token")
    if qt:
        cands.append(str(qt))

    ht = request.headers.get("token")
    if ht:
        cands.append(str(ht))

    auth = request.headers.get("Authorization")
    if auth:
        cands.append(str(auth))

    for t in cands:
        if t.lower().startswith("bearer "):
            t = t[7:]
        parts = t.strip().split(".")
        if len(parts) != 3:
            continue
        try:
            payload = json.loads(_b64url_dec(parts[1]))
        except Exception:
            continue
        sub = payload.get("sub")
        # 网关自己的 JWT 没有 sub，靠这一条直接跳过
        if sub:
            return sub
    return None


def user_payload(row):
    """与 Java 版 sanitizeUser 保持同样的字段，前端无需改动。"""
    return {
        "id": row["id"],
        "username": row["username"],
        "password": None,
        "nickname": row["nickname"] or row["username"],
        "avatarUrl": row["avatar_url"],
        "token": make_token(row["id"]),
        "role": row["role"] or "ROLE_USER",
        "menus": [],
    }


def seed_admin():
    """首次启动写入默认管理员 + 演示账号，已有则不动（不会覆盖改过的密码）。

    演示账号是「任何人打开网址点一下就能看」的兜底：
    云端容器重建后 *.db 会被清空，这两个账号必须能自愈重建。
    """
    u = os.environ.get("APP_USER", "admin")
    p = os.environ.get("APP_PASS", "admin123")
    demo_u = os.environ.get("APP_DEMO_USER", "demo")
    demo_p = os.environ.get("APP_DEMO_PASS", "demo123456")
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    with db() as c:
        for name, pwd, role, nick in (
            (u, p, "ROLE_ADMIN", "管理员"),
            (demo_u, demo_p, "ROLE_USER", "演示用户"),
        ):
            hit = c.execute("SELECT id FROM sys_user WHERE username = ?", (name,)).fetchone()
            if hit:
                continue
            c.execute(
                "INSERT INTO sys_user (username, password, nickname, role, create_time) "
                "VALUES (?,?,?,?,?)",
                (name, hash_password(pwd), nick, role, now),
            )
            print(f"[cloud] 已创建账号 {name}", flush=True)


def get_user(username):
    with db() as c:
        return c.execute("SELECT * FROM sys_user WHERE username = ?", (username,)).fetchone()


def get_user_by_id(uid):
    with db() as c:
        return c.execute("SELECT * FROM sys_user WHERE id = ?", (uid,)).fetchone()


# ------------------------------------------------------------
#  乡镇级农田数据（11 区 + 黄埔/增城/番禺/南沙 50 镇街 + 360 全景）
#  必须在 init_db() 之前注册，gunicorn/import 启动也能自愈灌数
# ------------------------------------------------------------
import cloud_township_api  # noqa: E402

SEED_TOWNSHIP = cloud_township_api.register(app, ok, err, db, WEBAPP)


# 表结构在模块加载时就建好：平台若用 gunicorn / import 方式启动，
# 走不到 __main__，只在 __main__ 里建表会导致「no such table」。
try:
    init_db()
except Exception as _e:
    print(f"[cloud] 数据库初始化失败: {_e}", flush=True)


@app.route("/user/login", methods=["POST", "OPTIONS"])
def user_login():
    if request.method == "OPTIONS":
        return ok(None)
    body = request.get_json(silent=True) or {}
    u = (body.get("username") or "").strip()
    p = body.get("password") or ""
    if not u or not p:
        return err("请输入用户名和密码", "400")
    row = get_user(u)
    if not row or not verify_password(p, row["password"]):
        return err("用户名或密码错误", "401")
    _touch_presence(row["id"])   # 登录即在线，看板立刻能统计到
    return ok(user_payload(row))


@app.route("/user/register", methods=["POST", "OPTIONS"])
def user_register():
    if request.method == "OPTIONS":
        return ok(None)
    body = request.get_json(silent=True) or {}
    u = (body.get("username") or "").strip()
    p = body.get("password") or ""
    cp = body.get("confirmPassword")

    if not u or not p:
        return err("用户名和密码不能为空", "400")
    if len(u) < 2 or len(u) > 20:
        return err("用户名长度需在 2 到 20 个字符之间", "400")
    if len(p) < 6 or len(p) > 20:
        return err("密码长度需在 6 到 20 个字符之间", "400")
    if cp is not None and cp != p:
        return err("两次输入的密码不一致", "400")
    if get_user(u):
        return err("用户名已存在，请换一个", "400")

    now = time.strftime("%Y-%m-%d %H:%M:%S")
    with db() as c:
        cur = c.execute(
            "INSERT INTO sys_user (username, password, nickname, role, create_time) "
            "VALUES (?,?,?,?,?)",
            (u, hash_password(p), u, "ROLE_USER", now),
        )
        uid = cur.lastrowid
    print(f"[cloud] 新用户注册 {u} (id={uid})", flush=True)
    _touch_presence(uid)          # 注册即在线
    # 注册成功立刻落快照：这是「注册过就永远登得上」的兜底
    save_user_snapshot()
    return ok(user_payload(get_user_by_id(uid)))


@app.route("/user/password", methods=["POST", "OPTIONS"])
def user_password():
    """修改密码（校验旧密码）。桌面版改密后会调用这里，保持两端口令一致。"""
    if request.method == "OPTIONS":
        return ok(None)
    body = request.get_json(silent=True) or {}
    u = (body.get("username") or "").strip()
    old = body.get("password") or ""
    new = body.get("newPassword") or ""
    if not u or not old or not new:
        return err("参数不完整", "400")
    if len(new) < 6 or len(new) > 20:
        return err("新密码长度需在 6 到 20 个字符之间", "400")
    row = get_user(u)
    if not row or not verify_password(old, row["password"]):
        return err("用户名或密码错误", "401")
    with db() as c:
        c.execute("UPDATE sys_user SET password = ? WHERE id = ?",
                  (hash_password(new), row["id"]))
    print(f"[cloud] 用户改密 {u}", flush=True)
    save_user_snapshot()
    return ok(None, "密码已更新")


@app.route("/user/security-question", methods=["GET"])
def security_question():
    """找回密码第一步：按用户名查安全问题（无需登录）。"""
    u = (request.args.get("username") or "").strip()
    if not u:
        return err("请输入用户名", "400")
    row = get_user(u)
    if not row:
        return err("用户不存在", "404")
    if not row["security_question"]:
        return err("该账号未设置安全问题，请联系管理员重置密码", "400")
    return ok({"question": row["security_question"]})


@app.route("/user/security-question", methods=["POST", "OPTIONS"])
def save_security_question():
    """注册后立即设置密保（此时可能尚未登录，允许用 username 定位账号）。"""
    if request.method == "OPTIONS":
        return ok(None)
    body = request.get_json(silent=True) or {}
    q = (body.get("question") or "").strip()
    a = (body.get("answer") or "").strip()
    if not q or not a:
        return err("问题和答案不能为空", "400")

    row = None
    sub = token_sub()
    if sub:
        row = get_user_by_id(sub)
    if row is None:
        u = (body.get("username") or "").strip()
        if u:
            row = get_user(u)
    if row is None:
        return err("请先登录后再设置安全问题", "401")

    with db() as c:
        c.execute(
            "UPDATE sys_user SET security_question = ?, security_answer = ? WHERE id = ?",
            (q, a, row["id"]),
        )
    save_user_snapshot()
    return ok("安全问题设置成功")


@app.route("/user/username/<name>", methods=["GET"])
def user_by_username(name):
    """登录后前端会按用户名回查一次用户资料。"""
    row = get_user(name.strip())
    if not row:
        return err("用户不存在", "404")
    return ok({k: v for k, v in user_payload(row).items() if k != "token"})


@app.route("/user/<int:uid>", methods=["GET"])
def user_by_id(uid):
    row = get_user_by_id(uid)
    if not row:
        return err("用户不存在", "404")
    return ok({k: v for k, v in user_payload(row).items() if k != "token"})


@app.route("/user/reset-by-question", methods=["POST", "OPTIONS"])
def reset_by_question():
    if request.method == "OPTIONS":
        return ok(None)
    body = request.get_json(silent=True) or {}
    u = (body.get("username") or "").strip()
    a = (body.get("answer") or "").strip()
    np = body.get("newPassword") or ""
    if not u or not a or not np:
        return err("参数不完整", "400")
    if len(np) < 6:
        return err("密码长度至少6位", "400")
    row = get_user(u)
    if not row:
        return err("用户不存在", "404")
    if not row["security_question"]:
        return err("该账号未设置安全问题", "400")
    if a != (row["security_answer"] or "").strip():
        return err("答案错误", "400")
    with db() as c:
        c.execute("UPDATE sys_user SET password = ? WHERE id = ?",
                  (hash_password(np), row["id"]))
    save_user_snapshot()
    return ok("密码重置成功")


# ============================================================
#  好友系统：申请 → 对方同意 → 成为好友
#
#  规则（与用户诉求一致）：
#    · 不能加自己
#    · 已是好友不能重复申请
#    · 对方已向我发过申请时，我直接申请即视为同意（互加）
#    · 只有 status=accepted 才建立 friendship，pending 永远不算好友
# ============================================================

ONLINE_WINDOW_SEC = 60   # 心跳 20s，超过 60s 没心跳算离线


def current_uid():
    """取当前登录用户 id；未登录返回 None。"""
    sub = token_sub()
    if not sub:
        return None
    try:
        return int(sub)
    except (TypeError, ValueError):
        return None


def _require_uid():
    """需要登录的接口统一入口：返回 (uid, None) 或 (None, 错误响应)。"""
    uid = current_uid()
    if uid is None or get_user_by_id(uid) is None:
        return None, err("请先登录", "401")
    return uid, None


def _public_user(uid):
    """对外暴露的用户名片，不含密码与密保。"""
    row = get_user_by_id(uid)
    if not row:
        return None
    with db() as c:
        friend_count = c.execute(
            "SELECT COUNT(*) FROM friendship WHERE user_id = ?", (uid,)).fetchone()[0]
        scene_count = c.execute(
            "SELECT COUNT(*) FROM farm_scene WHERE user_id = ?", (uid,)).fetchone()[0]
        post_count = c.execute(
            "SELECT COUNT(*) FROM agri_post WHERE user_id = ?", (uid,)).fetchone()[0]
    return {
        "userId": row["id"],
        "uid": row["id"],
        "username": row["username"],
        "nickname": row["nickname"] or row["username"],
        "avatar": row["avatar_url"],
        "friendCount": friend_count,
        "sceneCount": scene_count,
        "postCount": post_count,
        "createTime": row["create_time"],
        "online": is_online(uid),
    }


def is_online(uid):
    with db() as c:
        row = c.execute("SELECT last_seen FROM user_presence WHERE user_id = ?",
                        (uid,)).fetchone()
    return bool(row and row[0] and (time.time() - row[0]) <= ONLINE_WINDOW_SEC)


def are_friends(a, b):
    with db() as c:
        return c.execute(
            "SELECT 1 FROM friendship WHERE user_id = ? AND friend_id = ?", (a, b)
        ).fetchone() is not None


def _touch_presence(uid):
    with db() as c:
        c.execute(
            "INSERT INTO user_presence (user_id, last_seen) VALUES (?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET last_seen = excluded.last_seen",
            (uid, int(time.time())))


def _relation(me, other):
    """我和某人的关系：self / friend / pending_out / pending_in / none。"""
    if me == other:
        return "self"
    if are_friends(me, other):
        return "friend"
    with db() as c:
        out = c.execute(
            "SELECT 1 FROM friend_request WHERE from_id=? AND to_id=? AND status='pending'",
            (me, other)).fetchone()
        if out:
            return "pending_out"
        inc = c.execute(
            "SELECT 1 FROM friend_request WHERE from_id=? AND to_id=? AND status='pending'",
            (other, me)).fetchone()
        if inc:
            return "pending_in"
    return "none"


@app.route("/friendship/request", methods=["POST", "OPTIONS"])
def friendship_request():
    """发起好友申请。对方同意后才真正成为好友。"""
    if request.method == "OPTIONS":
        return ok(None)
    me, e = _require_uid()
    if e:
        return e
    body = request.get_json(silent=True) or {}
    try:
        to_id = int(body.get("toUserId") or body.get("toId") or 0)
    except (TypeError, ValueError):
        to_id = 0
    if not to_id:
        return err("缺少对方用户 ID", "400")
    if to_id == me:
        return err("不能加自己为好友", "400")
    if get_user_by_id(to_id) is None:
        return err("对方账号不存在", "404")
    if are_friends(me, to_id):
        return err("你们已经是好友了", "400")

    now = time.strftime("%Y-%m-%d %H:%M:%S")
    msg = (body.get("message") or "").strip()[:100]
    with db() as c:
        # 对方已经申请过我 → 视为我同意，直接互加
        inc = c.execute(
            "SELECT id FROM friend_request WHERE from_id=? AND to_id=? AND status='pending'",
            (to_id, me)).fetchone()
        if inc:
            c.execute("UPDATE friend_request SET status='accepted', update_time=? WHERE id=?",
                      (now, inc["id"]))
            c.execute("INSERT OR IGNORE INTO friendship (user_id,friend_id,create_time) VALUES (?,?,?)",
                      (me, to_id, now))
            c.execute("INSERT OR IGNORE INTO friendship (user_id,friend_id,create_time) VALUES (?,?,?)",
                      (to_id, me, now))
            return ok({"relation": "friend"}, "对方之前已申请过你，已直接成为好友")

        out = c.execute(
            "SELECT id,status FROM friend_request WHERE from_id=? AND to_id=?", (me, to_id)
        ).fetchone()
        if out and out["status"] == "pending":
            return err("已发送申请，等待对方同意", "400")
        c.execute(
            "INSERT INTO friend_request (from_id,to_id,message,status,create_time,update_time) "
            "VALUES (?,?,?,'pending',?,?) "
            "ON CONFLICT(from_id,to_id) DO UPDATE SET "
            "message=excluded.message, status='pending', update_time=excluded.update_time",
            (me, to_id, msg, now, now))
    return ok({"relation": "pending_out"}, "申请已发送，等待对方同意")


@app.route("/friendship/requests", methods=["GET", "POST"])
def friendship_requests():
    """我收到的待处理好友申请。"""
    me, e = _require_uid()
    if e:
        return e
    with db() as c:
        rows = c.execute(
            "SELECT r.id, r.from_id, r.message, r.create_time, "
            "u.username, u.nickname, u.avatar_url "
            "FROM friend_request r JOIN sys_user u ON u.id = r.from_id "
            "WHERE r.to_id = ? AND r.status = 'pending' ORDER BY r.id DESC", (me,)
        ).fetchall()
    return ok([{
        "requestId": r["id"],
        "fromId": r["from_id"],
        "username": r["username"],
        "nickname": r["nickname"] or r["username"],
        "avatar": r["avatar_url"],
        "message": r["message"],
        "createTime": r["create_time"],
        "online": is_online(r["from_id"]),
    } for r in rows])


@app.route("/friendship/sent", methods=["GET", "POST"])
def friendship_sent():
    """我发出去的、还没被处理的申请。"""
    me, e = _require_uid()
    if e:
        return e
    with db() as c:
        rows = c.execute(
            "SELECT r.id, r.to_id, r.create_time, u.username, u.nickname "
            "FROM friend_request r JOIN sys_user u ON u.id = r.to_id "
            "WHERE r.from_id = ? AND r.status = 'pending' ORDER BY r.id DESC", (me,)
        ).fetchall()
    return ok([{"requestId": r["id"], "toId": r["to_id"], "username": r["username"],
                "nickname": r["nickname"] or r["username"],
                "createTime": r["create_time"]} for r in rows])


@app.route("/friendship/accept", methods=["POST", "OPTIONS"])
def friendship_accept():
    """同意好友申请 —— 只有走这里才会真正建立好友关系。"""
    if request.method == "OPTIONS":
        return ok(None)
    me, e = _require_uid()
    if e:
        return e
    body = request.get_json(silent=True) or {}
    try:
        rid = int(body.get("requestId") or 0)
    except (TypeError, ValueError):
        rid = 0
    with db() as c:
        row = c.execute("SELECT * FROM friend_request WHERE id=?", (rid,)).fetchone()
        if not row:
            return err("申请不存在", "404")
        if row["to_id"] != me:
            return err("无权处理该申请", "403")
        if row["status"] != "pending":
            return err("该申请已处理过了", "400")
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        c.execute("UPDATE friend_request SET status='accepted', update_time=? WHERE id=?",
                  (now, rid))
        c.execute("INSERT OR IGNORE INTO friendship (user_id,friend_id,create_time) VALUES (?,?,?)",
                  (me, row["from_id"], now))
        c.execute("INSERT OR IGNORE INTO friendship (user_id,friend_id,create_time) VALUES (?,?,?)",
                  (row["from_id"], me, now))
    return ok({"friend": _public_user(row["from_id"])}, "已同意，你们现在是好友了")


@app.route("/friendship/reject", methods=["POST", "OPTIONS"])
def friendship_reject():
    if request.method == "OPTIONS":
        return ok(None)
    me, e = _require_uid()
    if e:
        return e
    body = request.get_json(silent=True) or {}
    try:
        rid = int(body.get("requestId") or 0)
    except (TypeError, ValueError):
        rid = 0
    with db() as c:
        row = c.execute("SELECT * FROM friend_request WHERE id=?", (rid,)).fetchone()
        if not row:
            return err("申请不存在", "404")
        # 申请方也可以用它撤回自己的申请
        if row["to_id"] != me and row["from_id"] != me:
            return err("无权处理该申请", "403")
        if row["status"] != "pending":
            return err("该申请已处理过了", "400")
        status = "rejected" if row["to_id"] == me else "canceled"
        c.execute("UPDATE friend_request SET status=?, update_time=? WHERE id=?",
                  (status, time.strftime("%Y-%m-%d %H:%M:%S"), rid))
    return ok(None, "已拒绝" if status == "rejected" else "已撤回")


@app.route("/friendship/friends", methods=["GET", "POST"])
def friendship_friends():
    """我的好友列表（只有对方同意过的才会出现在这里）。"""
    me, e = _require_uid()
    if e:
        return e
    with db() as c:
        rows = c.execute(
            "SELECT f.friend_id AS uid, u.username, u.nickname, u.avatar_url, f.create_time "
            "FROM friendship f JOIN sys_user u ON u.id = f.friend_id "
            "WHERE f.user_id = ? ORDER BY f.id DESC", (me,)
        ).fetchall()
    out = []
    for r in rows:
        item = _public_user(r["uid"]) or {}
        item["createTime"] = r["create_time"]
        out.append(item)
    return ok(out)


@app.route("/friendship/remove", methods=["POST", "OPTIONS"])
def friendship_remove():
    if request.method == "OPTIONS":
        return ok(None)
    me, e = _require_uid()
    if e:
        return e
    body = request.get_json(silent=True) or {}
    try:
        fid = int(body.get("friendId") or body.get("userId") or 0)
    except (TypeError, ValueError):
        fid = 0
    with db() as c:
        c.execute("DELETE FROM friendship WHERE (user_id=? AND friend_id=?) "
                  "OR (user_id=? AND friend_id=?)", (me, fid, fid, me))
        c.execute("DELETE FROM friend_request WHERE (from_id=? AND to_id=? AND status='accepted') "
                  "OR (from_id=? AND to_id=? AND status='accepted')", (me, fid, fid, me))
    return ok(None, "已删除好友")


@app.route("/friendship/relation", methods=["GET", "POST"])
def friendship_relation():
    """查我和某个用户的关系，前端据此决定按钮显示。"""
    me, e = _require_uid()
    if e:
        return e
    try:
        other = int(request.args.get("userId") or 0)
    except (TypeError, ValueError):
        other = 0
    return ok({"relation": _relation(me, other)})


# ============================================================
#  诊断相关接口（对齐 Java 版 CropDiagnosisController 的路径）
# ============================================================


@app.route("/crop-diagnosis/models", methods=["GET"])
def cd_models():
    kb = ds.load_kb()
    out = []
    for key, info in kb["crops"].items():
        out.append({
            "key": key,
            "name_cn": info.get("name_cn"),
            "classes": len(info.get("diseases") or {}),
            "weight": f"{key}_best.onnx",
        })
    return ok(out)


@app.route("/crop-diagnosis/analyze", methods=["POST"])
def cd_analyze():
    try:
        if "file" not in request.files:
            return err("缺少 file 参数", "400")

        conf = float(request.form.get("conf") or 0.5)
        crop = (request.form.get("crop_type") or "").strip().lower() or None

        t_raw = request.form.get("temp")
        h_raw = request.form.get("humidity")
        temp = float(t_raw) if t_raw not in (None, "") else None
        humidity = float(h_raw) if h_raw not in (None, "") else None

        img = ds.read_image(request.files["file"])
        t_all = time.time()

        if crop and crop in ds.CROP_MODELS:
            dets, boxes, _ = ds.run_disease(img, crop, conf)
            used = crop
        else:
            used, dets, boxes, _ = ds.collect_crops(img, conf)
            if used is None:
                return err("未能识别作物类型，请指定 crop_type", "400")

        growth = ds.analyze_growth(img, boxes)
        deficiency = ds.infer_deficiency(growth)
        env = ds.env_assessment(temp, humidity)
        result = ds.build_diagnosis(used, dets, boxes, growth, deficiency, env)
        elapsed = int((time.time() - t_all) * 1000)

        payload = {
            "crop": used,
            "crop_cn": ds.load_kb()["crops"][used]["name_cn"],
            "detections": dets,
            "growth": growth,
            "diagnosis": result,
            "elapsed_ms": elapsed,
        }

        try:
            save_record(payload["crop_cn"], payload, elapsed)
        except Exception:
            traceback.print_exc()  # 入库失败不影响诊断返回

        return ok(payload)
    except Exception as e:
        traceback.print_exc()
        return err(f"诊断失败：{type(e).__name__}: {e}")


@app.route("/crop-diagnosis/history", methods=["GET"])
def cd_history():
    limit = request.args.get("limit", 12, type=int)
    crop = request.args.get("crop")
    limit = max(1, min(200, limit or 12))
    sql = f"SELECT {HISTORY_COLS} FROM diagnosis_record"
    args = []
    if crop:
        sql += " WHERE crop = ?"
        args.append(crop)
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(limit)
    with db() as c:
        rows = [dict(r) for r in c.execute(sql, args).fetchall()]
    return ok(rows)


@app.route("/crop-diagnosis/stats", methods=["GET"])
def cd_stats():
    days = request.args.get("days", 30, type=int) or 30
    with db() as c:
        total = c.execute("SELECT COUNT(*) FROM diagnosis_record").fetchone()[0]
        row = c.execute(
            "SELECT AVG(health_score) FROM diagnosis_record "
            "WHERE create_time >= date('now', ?)", (f"-{int(days)} day",)
        ).fetchone()
        by_crop = [dict(r) for r in c.execute(
            "SELECT crop_cn AS cropCn, COUNT(*) AS cnt FROM diagnosis_record "
            "GROUP BY crop_cn ORDER BY cnt DESC"
        ).fetchall()]
    avg = row[0] if row and row[0] is not None else None
    return ok({
        "total": total,
        "avgHealthScore": round(avg, 1) if avg is not None else None,
        "days": days,
        "byCrop": by_crop,
    })


# ============================================================
#  现场巡检：蓝牙传感器读数 + 信标打卡
#  与本地 Java 版同构：手机 App 上报的数据，网页端也能看到
# ============================================================

def _now_text():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _current_user():
    """尽力取当前用户，取不到就返回 (None, None)，不阻断打卡。"""
    try:
        sub = token_sub()
        if not sub:
            return None, None
        u = get_user_by_id(int(sub))
        if u:
            return u["id"], u["username"]
    except Exception:
        pass
    return None, None


def _reading_row(r):
    return {
        "id": r["id"],
        "deviceId": r["device_id"],
        "deviceName": r["device_name"],
        "plotCode": r["plot_code"],
        "temperature": r["temperature"],
        "humidity": r["humidity"],
        "pressure": r["pressure"],
        "battery": r["battery"],
        "raw": r["raw_hex"],
        "source": r["source"],
        "readAt": r["read_at"],
    }


def _beacon_rows(c):
    return [
        {
            "id": r["id"],
            "plotCode": r["plot_code"],
            "plotName": r["plot_name"],
            "beaconUuid": r["beacon_uuid"],
            "major": r["major"],
            "minor": r["minor"],
        }
        for r in c.execute(
            "SELECT * FROM inspection_beacon WHERE enabled = 1 ORDER BY plot_code")
    ]


@app.route("/ble-field/reading", methods=["POST", "OPTIONS"])
def ble_reading_post():
    if request.method == "OPTIONS":
        return ok()
    d = request.get_json(silent=True) or {}
    device_id = str(d.get("deviceId") or "").strip()
    if not device_id:
        return err("缺少设备标识 deviceId", "600")
    try:
        with db() as c:
            cur = c.execute(
                "INSERT INTO ble_reading "
                "(device_id, device_name, plot_code, temperature, humidity, pressure, battery, raw_hex, source, read_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    device_id,
                    d.get("deviceName"),
                    d.get("plotCode"),
                    d.get("temperature"),
                    d.get("humidity"),
                    d.get("pressure"),
                    d.get("battery"),
                    d.get("raw"),
                    d.get("source") or "app",
                    _now_text(),
                ),
            )
            new_id = cur.lastrowid
        return ok({"id": new_id, "accepted": True})
    except Exception as e:
        traceback.print_exc()
        return err(f"读数保存失败：{e}")


@app.route("/ble-field/reading/latest", methods=["GET"])
def ble_reading_latest():
    plot = (request.args.get("plotCode") or "").strip()
    try:
        with db() as c:
            if plot:
                r = c.execute(
                    "SELECT * FROM ble_reading WHERE plot_code = ? ORDER BY id DESC LIMIT 1",
                    (plot,)).fetchone()
            else:
                r = c.execute(
                    "SELECT * FROM ble_reading ORDER BY id DESC LIMIT 1").fetchone()
        return ok(_reading_row(r) if r else None)
    except Exception:
        return ok(None)


@app.route("/ble-field/readings", methods=["GET"])
def ble_readings_list():
    try:
        limit = max(1, min(int(request.args.get("limit", 20)), 200))
    except ValueError:
        limit = 20
    try:
        with db() as c:
            rows = c.execute(
                "SELECT * FROM ble_reading ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return ok([_reading_row(r) for r in rows])
    except Exception:
        return ok([])


@app.route("/ble-field/beacons", methods=["GET", "POST", "OPTIONS"])
def ble_beacons():
    if request.method == "OPTIONS":
        return ok()
    if request.method == "GET":
        try:
            with db() as c:
                return ok(_beacon_rows(c))
        except Exception:
            return ok([])

    d = request.get_json(silent=True) or {}
    plot = str(d.get("plotCode") or "").strip()
    uuid_ = str(d.get("beaconUuid") or "").strip()
    if not plot:
        return err("请填写棚号", "600")
    if not uuid_:
        return err("未识别到信标 UUID", "600")
    major = int(d.get("major") or 0)
    minor = int(d.get("minor") or 0)
    name = d.get("plotName") or plot
    try:
        with db() as c:
            c.execute(
                "INSERT INTO inspection_beacon (plot_code, plot_name, beacon_uuid, major, minor, enabled) "
                "VALUES (?,?,?,?,?,1) "
                "ON CONFLICT(beacon_uuid, major, minor) DO UPDATE SET "
                "plot_code=excluded.plot_code, plot_name=excluded.plot_name, enabled=1",
                (plot, name, uuid_, major, minor),
            )
            return ok(_beacon_rows(c))
    except Exception as e:
        traceback.print_exc()
        return err(f"信标登记失败：{e}")


@app.route("/ble-field/checkin", methods=["POST", "OPTIONS"])
def ble_checkin():
    if request.method == "OPTIONS":
        return ok()
    d = request.get_json(silent=True) or {}
    plot = str(d.get("plotCode") or "").strip()
    if not plot:
        return err("未识别到棚号，请靠近信标后重试", "600")

    uid, uname = _current_user()
    try:
        with db() as c:
            cur = c.execute(
                "INSERT INTO inspection_record "
                "(user_id, username, plot_code, plot_name, beacon_uuid, major, minor, rssi, distance, "
                " temperature, humidity, remark, check_time) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    uid,
                    uname,
                    plot,
                    d.get("plotName"),
                    d.get("beaconUuid"),
                    d.get("major"),
                    d.get("minor"),
                    d.get("rssi"),
                    d.get("distance"),
                    d.get("temperature"),
                    d.get("humidity"),
                    d.get("remark"),
                    _now_text(),
                ),
            )
            new_id = cur.lastrowid
        return ok({"id": new_id, "plotCode": plot, "username": uname}, "打卡成功")
    except Exception as e:
        traceback.print_exc()
        return err(f"打卡失败：{e}")


@app.route("/ble-field/checkins", methods=["GET"])
def ble_checkins_list():
    try:
        limit = max(1, min(int(request.args.get("limit", 30)), 200))
    except ValueError:
        limit = 30
    mine = request.args.get("mine") in ("1", "true", "True")
    uid, _ = _current_user() if mine else (None, None)
    try:
        with db() as c:
            if uid:
                rows = c.execute(
                    "SELECT * FROM inspection_record WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                    (uid, limit)).fetchall()
            else:
                rows = c.execute(
                    "SELECT * FROM inspection_record ORDER BY id DESC LIMIT ?",
                    (limit,)).fetchall()
        return ok([
            {
                "id": r["id"],
                "username": r["username"],
                "plotCode": r["plot_code"],
                "plotName": r["plot_name"],
                "major": r["major"],
                "minor": r["minor"],
                "rssi": r["rssi"],
                "distance": r["distance"],
                "temperature": r["temperature"],
                "humidity": r["humidity"],
                "remark": r["remark"],
                "checkTime": r["check_time"],
            }
            for r in rows
        ])
    except Exception:
        return ok([])


@app.route("/ble-field/summary", methods=["GET"])
def ble_summary():
    plot = (request.args.get("plotCode") or "").strip()
    try:
        with db() as c:
            today = c.execute(
                "SELECT COUNT(*) FROM inspection_record WHERE date(check_time) = date('now','localtime')"
            ).fetchone()[0]
            plots = c.execute(
                "SELECT COUNT(DISTINCT plot_code) FROM inspection_record "
                "WHERE date(check_time) = date('now','localtime')").fetchone()[0]
            if plot:
                latest = c.execute(
                    "SELECT * FROM ble_reading WHERE plot_code = ? ORDER BY id DESC LIMIT 1",
                    (plot,)).fetchone()
            else:
                latest = c.execute(
                    "SELECT * FROM ble_reading ORDER BY id DESC LIMIT 1").fetchone()
            return ok({
                "todayCheckins": today,
                "todayPlots": plots,
                "latestReading": _reading_row(latest) if latest else None,
                "beacons": _beacon_rows(c),
            })
    except Exception:
        return ok({"todayCheckins": 0, "todayPlots": 0,
                   "latestReading": None, "beacons": []})


@app.route("/aether/status", methods=["GET"])
def aether_status():
    # 云端没有接入 OneNET，明确返回空数据，让前端提示"手动填写温湿度"
    return ok({"temperature": None, "humidity": None, "source": "cloud-demo"})


# ---- 自主巡检：本地版由 Java 定时器驱动；云端单进程没有调度器，给只读空状态 ----

@app.route("/api/patrol/status", methods=["GET"])
def patrol_status():
    with db() as c:
        n = c.execute("SELECT COUNT(*) FROM diagnosis_record").fetchone()[0]
    return ok({
        "enabled": False,
        "totalPatrols": n,
        "totalActions": 0,
        "lastPatrolTime": None,
        "latestAiReport": None,
        "aiConfigured": False,
        "mode": "cloud-readonly",
        "note": "云端演示版不运行自主巡检调度，仅展示诊断累计次数",
    })


@app.route("/api/patrol/logs", methods=["GET"])
def patrol_logs():
    limit = max(1, min(200, request.args.get("limit", 100, type=int) or 100))
    with db() as c:
        rows = [dict(r) for r in c.execute(
            f"SELECT {HISTORY_COLS} FROM diagnosis_record ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()]
    # 复用诊断记录当"巡检动作"日志，字段名对齐前端模板
    out = [{
        "id": r["id"],
        "time": r["createTime"],
        "farmName": r["cropCn"],
        "action": f"识别到 {r['diseaseCn'] or '健康叶片'}",
        "detail": r["conclusion"],
        "success": True,
    } for r in rows]
    return ok(out)


@app.route("/api/patrol/toggle", methods=["POST"])
def patrol_toggle():
    return err("云端演示版不运行自主巡检调度，请在本地版使用该功能", "400")


@app.route("/api/patrol/trigger", methods=["POST"])
def patrol_trigger():
    return err("云端演示版不运行自主巡检调度，请在本地版使用该功能", "400")


@app.route("/aether/device/status", methods=["GET"])
def aether_device_status():
    """云端没有物理传感网关，用广东默认地市实测气象代表「环境采集值」。

    字段与 Java 版一致，source 明示取值来源，避免被当成硬件读数。
    """
    try:
        rows = _gd_rows()
        if not rows:
            seed_guangdong()
            rows = _gd_rows()
        city = next((c for c in rows if c["name"] in ("广州市", "广州")), rows[0] if rows else None)
        if not city:
            return ok({"online": False, "temperature": None, "humidity": None, "soil": None,
                       "led": 0, "fan": 0, "pump": 0, "source": "cloud-demo"})
        w = city.get("weather") or {}
        soil = w.get("soilMoisture")
        soil_pct = max(0, min(100, round(float(soil) / 0.35 * 100))) if soil is not None else None
        return ok({
            "online": True,
            "temperature": w.get("temperature"),
            "humidity": w.get("humidity"),
            "soil": soil_pct,
            "led": 0, "fan": 0, "pump": 0,
            "city": city["name"],
            "observedAt": w.get("time"),
            "source": "Open-Meteo 实况（云端托管版无本地传感网关）",
        })
    except Exception as e:
        print(f"[cloud] device status 失败: {e}", flush=True)
        return ok({"online": False, "temperature": None, "humidity": None, "soil": None,
                   "led": 0, "fan": 0, "pump": 0, "source": "cloud-demo"})


# ============================================================
#  大棚硬件网关接入（STM32F103C8T6 + ESP32 → 见 docs/04 与 firmware/）
#
#  和上面 /aether/device/status 的本质区别：
#    那边没有物理网关，返回的是 Open-Meteo 城市气象（source 明确标注）；
#    这里存的是真实板子的 S 帧，source ∈ {esp32-gateway, ble-web}。
#  两条数据流故意分开，避免"演示数据"和"真机数据"混在一张表里被当成硬件读数。
# ============================================================

import re as _re  # noqa: E402

# 设备多久没上报算离线。STM32 一帧 1.5–3 s，留 15 倍余量，容忍 WiFi 抖动。
GH_ONLINE_WINDOW = 45

# 下行命令白名单。网关会把 cmd 原样写进串口，不做白名单等于把串口
# 交给了前端——这一层必须在服务端做，前端校验只是体验优化。
_GH_CMD_RE = _re.compile(
    r"^(\?|A|M|R|I|[LFPHB][01]|T(lux|tup|tlo|humi),\d{1,3})$"
)


def _gh_online(last_seen, now_ts):
    """last_seen 存 unix 秒的字符串；解析不出来就当离线，不抛异常。"""
    try:
        return (now_ts - float(last_seen)) <= GH_ONLINE_WINDOW
    except (TypeError, ValueError):
        return False


def _gh_tele_row(r):
    return {
        "id": r["id"],
        "deviceId": r["device_id"],
        "deviceName": r["device_name"],
        "plotCode": r["plot_code"],
        "lux": r["lux"],
        "temperature": r["temperature"],
        "humidity": r["humidity"],
        "mode": r["mode"],
        "led": r["led"],
        "fan": r["fan"],
        "pump": r["pump"],
        "jdq": r["jdq"],
        "beep": r["beep"],
        "thLux": r["th_lux"],
        "thTempUp": r["th_temp_up"],
        "thTempLo": r["th_temp_lo"],
        "thHumi": r["th_humi"],
        "raw": r["raw"],
        "transport": r["transport"],
        "readAt": r["read_at"],
    }


@app.route("/ble-field/telemetry", methods=["POST", "OPTIONS"])
def gh_telemetry_post():
    """ESP32 网关 / 网页蓝牙把 S 帧转成 JSON 打到这里。

    幂等性：同一条 S 帧重复上报会落多条，这是故意的——保留原始采样序列，
    前端画曲线需要稠密点；去重交给查询时的窗口聚合。
    """
    if request.method == "OPTIONS":
        return ok()
    d = request.get_json(silent=True) or {}
    dev = str(d.get("deviceId") or "").strip()
    if not dev:
        return err("缺少设备标识 deviceId", "600")
    if len(dev) > 64:
        return err("deviceId 过长", "602")

    now_ts = time.time()
    try:
        with db() as c:
            c.execute(
                "INSERT INTO gh_telemetry "
                "(device_id, device_name, plot_code, lux, temperature, humidity, mode, "
                " led, fan, pump, jdq, beep, th_lux, th_temp_up, th_temp_lo, th_humi, "
                " raw, transport, read_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    dev,
                    d.get("deviceName"),
                    d.get("plotCode"),
                    d.get("lux"),
                    d.get("temperature"),
                    d.get("humidity"),
                    d.get("mode"),
                    d.get("led"),
                    d.get("fan"),
                    d.get("pump"),
                    d.get("jdq"),
                    d.get("beep"),
                    d.get("thLux"),
                    d.get("thTempUp"),
                    d.get("thTempLo"),
                    d.get("thHumi"),
                    d.get("raw"),
                    d.get("transport") or d.get("source") or "gateway",
                    _now_text(),
                ),
            )
            # 设备台账 upsert：last_seen 存 unix 秒，便于做在线判定
            c.execute(
                "INSERT INTO gh_device (device_id, device_name, plot_code, transport, last_seen, created_at) "
                "VALUES (?,?,?,?,?,?) "
                "ON CONFLICT(device_id) DO UPDATE SET "
                "  device_name = COALESCE(excluded.device_name, gh_device.device_name), "
                "  plot_code   = COALESCE(excluded.plot_code,   gh_device.plot_code), "
                "  transport   = excluded.transport, "
                "  last_seen   = excluded.last_seen",
                (
                    dev,
                    d.get("deviceName"),
                    d.get("plotCode"),
                    d.get("transport") or d.get("source") or "gateway",
                    str(int(now_ts)),
                    _now_text(),
                ),
            )
        return ok({"accepted": True, "deviceId": dev})
    except Exception as e:
        traceback.print_exc()
        return err(f"遥测入库失败：{e}")


@app.route("/ble-field/devices", methods=["GET", "OPTIONS"])
def gh_devices():
    """设备列表 + 在线状态，供前端「远程网关」下拉选择。"""
    if request.method == "OPTIONS":
        return ok()
    now_ts = time.time()
    try:
        with db() as c:
            rows = c.execute(
                "SELECT device_id, device_name, plot_code, transport, last_seen "
                "FROM gh_device ORDER BY last_seen DESC").fetchall()
        return ok([{
            "deviceId": r["device_id"],
            "deviceName": r["device_name"],
            "plotCode": r["plot_code"],
            "transport": r["transport"],
            "online": _gh_online(r["last_seen"], now_ts),
            "lastSeenAgo": (int(now_ts - float(r["last_seen"]))
                            if r["last_seen"] and _gh_online(r["last_seen"], now_ts) else None),
        } for r in rows])
    except Exception as e:
        traceback.print_exc()
        return err(f"设备列表失败：{e}")


@app.route("/ble-field/status", methods=["GET", "OPTIONS"])
def gh_status():
    """最新一帧 + 在线判定 + 待执行命令数。前端 2 s 轮询这一个就够。

    不带 deviceId 时自动选「最近有上报的那台」——现场通常只有一块板子，
    让用户先选设备是多余操作。
    """
    if request.method == "OPTIONS":
        return ok()
    dev = (request.args.get("deviceId") or "").strip()
    now_ts = time.time()
    try:
        with db() as c:
            if not dev:
                r0 = c.execute(
                    "SELECT device_id FROM gh_device ORDER BY last_seen DESC LIMIT 1").fetchone()
                dev = r0["device_id"] if r0 else ""
            if not dev:
                return ok({"linked": False, "reason": "尚无任何设备上报",
                           "deviceId": None, "online": False})

            dev_row = c.execute(
                "SELECT * FROM gh_device WHERE device_id = ?", (dev,)).fetchone()
            tele = c.execute(
                "SELECT * FROM gh_telemetry WHERE device_id = ? ORDER BY id DESC LIMIT 1",
                (dev,)).fetchone()
            pending = c.execute(
                "SELECT COUNT(*) AS n FROM gh_command WHERE device_id = ? AND status = 'pending'",
                (dev,)).fetchone()["n"]

        out = {
            "linked": True,
            "deviceId": dev,
            "deviceName": (dev_row["device_name"] if dev_row else None) or dev,
            "plotCode": dev_row["plot_code"] if dev_row else None,
            "transport": dev_row["transport"] if dev_row else None,
            "online": _gh_online(dev_row["last_seen"], now_ts) if dev_row else False,
            "pendingCmds": pending,
            "latest": _gh_tele_row(tele) if tele else None,
        }
        return ok(out)
    except Exception as e:
        traceback.print_exc()
        return err(f"状态查询失败：{e}")


@app.route("/ble-field/history", methods=["GET", "OPTIONS"])
def gh_readings():
    """历史遥测，默认最近 200 条，给前端画曲线。

    路径叫 history 而不是 readings——后者已被上面的「蓝牙打卡读数」占用，
    Flask 允许两条 rule 同名但只有先注册的生效，会静默吞掉新接口。
    """
    if request.method == "OPTIONS":
        return ok()
    dev = (request.args.get("deviceId") or "").strip()
    try:
        limit = max(1, min(1000, int(request.args.get("limit") or 200)))
    except ValueError:
        limit = 200
    try:
        with db() as c:
            if dev:
                rows = c.execute(
                    "SELECT * FROM gh_telemetry WHERE device_id = ? ORDER BY id DESC LIMIT ?",
                    (dev, limit)).fetchall()
            else:
                rows = c.execute(
                    "SELECT * FROM gh_telemetry ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return ok([_gh_tele_row(r) for r in rows][::-1])
    except Exception as e:
        traceback.print_exc()
        return err(f"历史查询失败：{e}")


@app.route("/ble-field/command", methods=["GET", "POST", "OPTIONS"])
def gh_command():
    """GET = 网关来取命令（取走后立刻标 picked，避免重复执行）；
    POST = 网页下发命令，只接受协议白名单里的短命令。
    """
    if request.method == "OPTIONS":
        return ok()

    if request.method == "POST":
        d = request.get_json(silent=True) or {}
        dev = str(d.get("deviceId") or "").strip()
        cmd = str(d.get("cmd") or "").strip()
        if not dev:
            return err("缺少 deviceId", "600")
        if not cmd:
            return err("缺少 cmd", "601")
        if not _GH_CMD_RE.match(cmd):
            return err(f"命令不符合协议：{cmd}", "603")
        try:
            with db() as c:
                cur = c.execute(
                    "INSERT INTO gh_command (device_id, cmd, status, created_at) "
                    "VALUES (?,?, 'pending', ?)", (dev, cmd, _now_text()))
                return ok({"id": cur.lastrowid, "cmd": cmd, "status": "pending"})
        except Exception as e:
            traceback.print_exc()
            return err(f"命令入队失败：{e}")

    # GET：网关轮询
    dev = (request.args.get("deviceId") or "").strip()
    if not dev:
        return ok({"cmd": None})
    try:
        with db() as c:
            r = c.execute(
                "SELECT * FROM gh_command WHERE device_id = ? AND status = 'pending' "
                "ORDER BY id LIMIT 1", (dev,)).fetchone()
            if not r:
                return ok({"cmd": None})
            c.execute("UPDATE gh_command SET status = 'sent', picked_at = ? WHERE id = ?",
                      (_now_text(), r["id"]))
            return ok({"id": r["id"], "cmd": r["cmd"]})
    except Exception as e:
        traceback.print_exc()
        return err(f"命令取队失败：{e}")


@app.route("/health", methods=["GET"], endpoint="cloud_health")
def health():
    return ok({
        "status": "UP",
        "app": "bang-bang-agro-cloud",
        "mode": "single-port",
        "crops": list(ds.CROP_MODELS.keys()),
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
    })


# ============================================================
#  广东 21 市真实数据（云端 SQLite 版）
#  数据由 data/guangdong/seed_cloud_guangdong.py 从 field_evidence.json 灌入，
#  与本地安装版 MariaDB 同源，保证「网站看到的」和「软件里看到的」是同一批数据。
# ============================================================

_GD_META = {
    "province": "广东省",
    "imagery": {
        "source": "Esri World Imagery MapServer/export",
        "attribution": "Esri, Maxar, Earthstar Geographics, and the GIS User Community",
        "licenseNote": "仅供非商业教学演示；转发需保留署名。",
    },
    "weather": {"source": "Open-Meteo Forecast API", "license": "CC-BY 4.0"},
    "boundary": {"source": "DataV.GeoAtlas 广东省 21 市边界",
                 "url": "https://geo.datav.aliyun.com/areas_v3/bound/440000_full.json"},
}


def _gd_rows():
    conn = db()
    try:
        rows = conn.execute(
            "SELECT * FROM field_evidence ORDER BY CAST(adcode AS INTEGER)").fetchall()
    finally:
        conn.close()
    out = []
    for r in rows:
        d = dict(r)
        out.append({
            "adcode": d["adcode"],
            "name": d["name"],
            "lng": d["lng"],
            "lat": d["lat"],
            "bbox": d["bbox"],
            "image": d["image"],
            "imageBytes": d["image_bytes"],
            "cropHint": d["crop_hint"],
            "weather": {
                "temperature": d["temperature"],
                "humidity": d["humidity"],
                "precipitation": d["precipitation"],
                "windSpeed": d["wind_speed"],
                "soilMoisture": d["soil_moisture"],
                "weatherText": d["weather_text"],
                "time": (d["observed_at"] or "").replace(" ", "T"),
            },
            "dataSource": d["data_source"],
        })
    return out


@app.route("/guangdong/cities", methods=["GET"])
def gd_cities():
    cities = _gd_rows()
    if not cities:
        # 容器首次冷启动且数据库是空的：现灌一次
        seed_guangdong()
        cities = _gd_rows()
    meta = dict(_GD_META)
    meta["cityCount"] = len(cities)
    meta["fetchedAt"] = cities[0]["weather"]["time"] if cities else ""
    return ok({"meta": meta, "cities": cities})


@app.route("/guangdong/summary", methods=["GET"])
def gd_summary():
    cities = _gd_rows()
    if not cities:
        return ok({"cities": 0})
    temps = [c["weather"]["temperature"] for c in cities if c["weather"]["temperature"] is not None]
    soils = [c["weather"]["soilMoisture"] for c in cities if c["weather"]["soilMoisture"] is not None]
    return ok({
        "cities": len(cities),
        "avgTemperature": round(sum(temps) / len(temps), 1) if temps else None,
        "avgSoilMoisture": round(sum(soils) / len(soils), 4) if soils else None,
        "rainyCities": len([c for c in cities if (c["weather"]["precipitation"] or 0) > 0]),
        "_source": "field_evidence (Esri + Open-Meteo + DataV)",
    })


_SCENE_COLS = ("s.id AS id, s.user_id AS userId, s.title AS title, s.location AS location, "
               "s.crop AS crop, s.description AS description, s.cover_url AS coverUrl, "
               "s.photo_count AS photoCount, s.view_count AS viewCount, s.like_count AS likeCount, "
               "s.is_public AS isPublic, s.share_code AS shareCode, "
               "s.create_time AS createTime, s.update_time AS updateTime")

_POST_COLS = ("p.id AS id, p.user_id AS userId, p.content AS content, p.images AS images, "
              "p.tags AS tags, p.scene_id AS sceneId, p.farm_id AS farmId, p.visibility AS visibility, "
              "p.like_count AS likeCount, p.comment_count AS commentCount, p.create_time AS createTime")


def _author(uid):
    conn = db()
    try:
        r = conn.execute("SELECT id, username, nickname, avatar_url FROM sys_user WHERE id=?",
                         (uid,)).fetchone()
    finally:
        conn.close()
    if not r:
        return {"userId": uid, "username": "unknown", "nickname": "农户", "avatar": None}
    return {"userId": r["id"], "username": r["username"],
            "nickname": r["nickname"] or r["username"], "avatar": r["avatar_url"]}


@app.route("/community/scene/list", methods=["GET"])
def cloud_scene_list():
    scope = request.args.get("scope", "public")
    where = "WHERE s.is_public=1" if scope != "mine" else "WHERE s.user_id=1"
    conn = db()
    try:
        rows = [dict(r) for r in conn.execute(
            f"SELECT {_SCENE_COLS} FROM farm_scene s {where} "
            "ORDER BY s.update_time DESC, s.id ASC LIMIT 60").fetchall()]
        for row in rows:
            photos = [dict(p) for p in conn.execute(
                "SELECT id, scene_id AS sceneId, url, seq, angle_deg AS angleDeg, caption, "
                "hotspot_label AS hotspotLabel, hotspot_note AS hotspotNote "
                "FROM farm_scene_photo WHERE scene_id=? ORDER BY seq", (row["id"],)).fetchall()]
            row["photos"] = photos
            row["author"] = _author(row["userId"])
    finally:
        conn.close()
    return ok(rows)


@app.route("/community/scene/<int:sid>", methods=["GET"])
def cloud_scene_detail(sid):
    conn = db()
    try:
        r = conn.execute(f"SELECT {_SCENE_COLS} FROM farm_scene s WHERE s.id=?", (sid,)).fetchone()
        if not r:
            return err("场景不存在", "404")
        row = dict(r)
        row["photos"] = [dict(p) for p in conn.execute(
            "SELECT id, scene_id AS sceneId, url, seq, angle_deg AS angleDeg, caption, "
            "hotspot_label AS hotspotLabel, hotspot_note AS hotspotNote "
            "FROM farm_scene_photo WHERE scene_id=? ORDER BY seq", (sid,)).fetchall()]
        posts = [dict(p) for p in conn.execute(
            f"SELECT {_POST_COLS} FROM agri_post p WHERE p.scene_id=?", (sid,)).fetchall()]
        row["posts"] = posts
        row["author"] = _author(row["userId"])
        row["isOwner"] = False
    finally:
        conn.close()
    return ok(row)


@app.route("/community/feed", methods=["GET"])
def cloud_feed():
    page = max(1, int(request.args.get("page", 1) or 1))
    size = min(50, max(1, int(request.args.get("size", 10) or 10)))
    tag = (request.args.get("tag") or "").strip()
    sql = f"SELECT {_POST_COLS} FROM agri_post p WHERE p.visibility=1"
    args = []
    if tag:
        sql += " AND p.tags LIKE ?"
        args.append("%" + tag + "%")
    sql += " ORDER BY p.id DESC LIMIT ? OFFSET ?"
    args += [size, (page - 1) * size]
    conn = db()
    try:
        rows = [dict(r) for r in conn.execute(sql, args).fetchall()]
        for row in rows:
            row["author"] = _author(row["userId"])
            # 与本地 Java 版字段对齐：images 存逗号分隔串，接口额外返回 imageList 数组
            row["imageList"] = [u.strip() for u in str(row.get("images") or "").split(",") if u.strip()]
            row["liked"] = False
            row["comments"] = [dict(c) for c in conn.execute(
                "SELECT id, post_id AS postId, user_id AS userId, content, create_time AS createTime "
                "FROM agri_post_comment WHERE post_id=? ORDER BY id", (row["id"],)).fetchall()]
            scene = None
            if row.get("sceneId"):
                scene = conn.execute(
                    "SELECT id, title, share_code AS shareCode FROM farm_scene WHERE id=?",
                    (row["sceneId"],)).fetchone()
            row["scene"] = dict(scene) if scene else None
    finally:
        conn.close()
    return ok(rows)


@app.route("/community/stats", methods=["GET"])
def cloud_community_stats():
    conn = db()
    try:
        scene_count = conn.execute("SELECT COUNT(*) FROM farm_scene").fetchone()[0]
        post_count = conn.execute("SELECT COUNT(*) FROM agri_post").fetchone()[0]
        user_count = conn.execute("SELECT COUNT(*) FROM sys_user").fetchone()[0]
        city_count = conn.execute("SELECT COUNT(*) FROM field_evidence").fetchone()[0]
        today = time.strftime("%Y-%m-%d")
        today_users = conn.execute(
            "SELECT COUNT(*) FROM sys_user WHERE create_time LIKE ?", (today + "%",)
        ).fetchone()[0]
        since = int(time.time()) - ONLINE_WINDOW_SEC
        online = conn.execute(
            "SELECT COUNT(*) FROM user_presence WHERE last_seen >= ?", (since,)
        ).fetchone()[0]
        pairs = conn.execute(
            "SELECT COUNT(DISTINCT MIN(user_id, friend_id) || '-' || MAX(user_id, friend_id)) "
            "FROM friendship").fetchone()[0]
        pending = conn.execute(
            "SELECT COUNT(*) FROM friend_request WHERE status='pending'").fetchone()[0]
    finally:
        conn.close()
    return ok({"scenes": scene_count, "posts": post_count,
               "users": user_count, "cities": city_count,
               "todayUsers": today_users, "onlineUsers": online,
               "friendPairs": pairs, "pendingRequests": pending,
               "build": BUILD_TAG})


@app.route("/community/presence/farmers", methods=["GET"])
def cloud_farmers():
    """农户在线看板：真实在线状态 + 真实好友数 + 我与每个人的关系。"""
    me = current_uid()
    keyword = (request.args.get("keyword") or "").strip()
    conn = db()
    try:
        sql = ("SELECT u.id AS userId, u.username, u.nickname, u.avatar_url AS avatar, "
               "u.create_time AS createTime, p.last_seen AS lastSeen, "
               "(SELECT COUNT(*) FROM farm_scene s WHERE s.user_id=u.id) AS sceneCount, "
               "(SELECT COUNT(*) FROM agri_post a WHERE a.user_id=u.id) AS postCount, "
               "(SELECT COUNT(*) FROM friendship f WHERE f.user_id=u.id) AS friendCount "
               "FROM sys_user u LEFT JOIN user_presence p ON p.user_id = u.id ")
        params = []
        if keyword:
            sql += "WHERE u.username LIKE ? OR u.nickname LIKE ? "
            params += [f"%{keyword}%", f"%{keyword}%"]
        sql += "ORDER BY (p.last_seen IS NULL), p.last_seen DESC, u.id"
        rows = conn.execute(sql, params).fetchall()
    finally:
        conn.close()

    now = time.time()
    out = []
    for r in rows:
        online = bool(r["lastSeen"] and (now - r["lastSeen"]) <= ONLINE_WINDOW_SEC)
        last_seen = r["lastSeen"]
        out.append({
            "userId": r["userId"],
            "username": r["username"],
            "nickname": r["nickname"] or r["username"],
            "avatar": r["avatar"],
            "uid": r["userId"],
            "sceneCount": r["sceneCount"],
            "postCount": r["postCount"],
            "friendCount": r["friendCount"],
            "online": online,
            "lastSeen": (time.strftime("%m-%d %H:%M", time.localtime(last_seen))
                         if last_seen else "暂无记录"),
            "isFriend": are_friends(me, r["userId"]) if me else False,
            "relation": _relation(me, r["userId"]) if me else "none",
            "isMe": me == r["userId"],
            "createTime": r["createTime"],
        })
    return ok(out)


@app.route("/community/user-snapshot/<token>", methods=["GET", "POST"])
@app.route("/community/user-snapshot", methods=["GET", "POST"])
@app.route("/internal/user-snapshot", methods=["GET", "POST"])
def internal_user_snapshot(token=None):
    """账号快照导出：仅用于把线上注册账号同步回仓库，避免容器重建后丢失。

    访问必须带 sharecode 且等于部署时的 SNAPSHOT_TOKEN（默认与 sharecode 一致）。
    GET 返回快照 JSON；POST 把请求体里的 users 写进随包快照文件（本地开发用）。
    """
    token = token or request.args.get("sharecode") or request.headers.get("X-Snapshot-Token")
    expected = os.environ.get("SNAPSHOT_TOKEN", "QQTKP5VRM6")
    authorized = token == expected
    if not authorized:
        # .host 网关会把 sharecode 从 query 里吃掉，页面里拿不到；
        # 因此管理员登录态也放行，方便随时把线上账号导出回本地做种子。
        try:
            who = current_uid()
            row = get_user_by_id(who) if who else None
            authorized = bool(row and (row["role"] or "").startswith("ROLE_ADMIN"))
        except Exception:
            authorized = False
    if not authorized:
        return err("无权限", "403")
    if request.method == "POST":
        body = request.get_json(silent=True) or {}
        users = body.get("users")
        if not isinstance(users, list):
            return err("users 必须是数组", "400")
        USER_SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
        USER_SNAPSHOT.write_text(
            json.dumps({"version": 1, "users": users}, ensure_ascii=False, indent=2),
            encoding="utf-8")
        return ok({"saved": len(users)})
    with db() as c:
        rows = c.execute(
            "SELECT id,username,password,nickname,role,avatar_url,security_question,"
            "security_answer,create_time FROM sys_user ORDER BY id").fetchall()
    users = [dict(r) for r in rows]
    return ok({"version": 1, "users": users})


@app.route("/community/presence/public", methods=["GET"])
def cloud_presence_public():
    """公开看板数据：注册总数 / 今日新增 / 在线人数 / 好友对。"""
    me = current_uid()
    now = int(time.time())
    since = now - ONLINE_WINDOW_SEC
    conn = db()
    try:
        users = conn.execute("SELECT COUNT(*) FROM sys_user").fetchone()[0]
        today = time.strftime("%Y-%m-%d")
        today_users = conn.execute(
            "SELECT COUNT(*) FROM sys_user WHERE create_time LIKE ?", (today + "%",)
        ).fetchone()[0]
        online = conn.execute(
            "SELECT COUNT(*) FROM user_presence WHERE last_seen >= ?", (since,)
        ).fetchone()[0]
        pairs = conn.execute(
            "SELECT COUNT(DISTINCT MIN(user_id, friend_id) || '-' || MAX(user_id, friend_id)) "
            "FROM friendship").fetchone()[0]
        online_friends = 0
        pending_in = 0
        if me:
            online_friends = conn.execute(
                "SELECT COUNT(*) FROM friendship f JOIN user_presence p ON p.user_id = f.friend_id "
                "WHERE f.user_id = ? AND p.last_seen >= ?", (me, since)).fetchone()[0]
            pending_in = conn.execute(
                "SELECT COUNT(*) FROM friend_request WHERE to_id=? AND status='pending'",
                (me,)).fetchone()[0]
        farmers = []
        for r in conn.execute(
                "SELECT u.id, u.username, u.nickname, p.last_seen FROM sys_user u "
                "LEFT JOIN user_presence p ON p.user_id = u.id "
                "ORDER BY (p.last_seen IS NULL), p.last_seen DESC LIMIT 12").fetchall():
            farmers.append({
                "userId": r["id"],
                "nickname": r["nickname"] or r["username"],
                "online": bool(r["last_seen"] and (now - r["last_seen"]) <= ONLINE_WINDOW_SEC),
            })
    finally:
        conn.close()
    return ok({"totalUsers": users, "todayUsers": today_users,
               "onlineUsers": online, "onlineFriends": online_friends,
               "friendPairs": pairs, "pendingRequests": pending_in,
               "farmers": farmers, "source": "cloud-sqlite",
               "serverTime": time.strftime("%Y-%m-%d %H:%M:%S")})


@app.route("/community/presence/heartbeat", methods=["POST", "OPTIONS"])
def cloud_heartbeat():
    """前端每 20 秒打一次，用来算「当前在线」。"""
    if request.method == "OPTIONS":
        return ok(None)
    uid = current_uid()
    if uid is None:
        return ok({"online": False, "reason": "not-logged-in"})
    _touch_presence(uid)
    return ok({"online": True, "serverTime": time.strftime("%Y-%m-%d %H:%M:%S")})


# ============================================================
#  前端托管：挂在 /app/ 下（与本地安装版保持一致，避免路由命名冲突）
# ============================================================


def _redirect_to_app():
    """跳到 /app/ 时必须完整保留 query string。

    WorkBuddy 的 .host 分享链接把 sharecode 放在 URL 查询参数里；
    若用 redirect("/app/") 这种相对地址，遵循 RFC 的相对重定向会丢弃原 query，
    分享码随之丢失，网关即判定「链接不完整」返回 403。
    """
    qs = request.query_string.decode("utf-8", "ignore")
    target = "/app/"
    if qs:
        target += "?" + qs
    return redirect(target)


@app.route("/satellite/tile/<int:z>/<int:x>/<int:y>", methods=["GET"])
@app.route("/app/satellite/tile/<int:z>/<int:x>/<int:y>", methods=["GET"])
def satellite_tile_proxy(z, x, y):
    """同源卫星瓦片中转（解决境外 Esri 瓦片在浏览器里被 ORB/CORS 拦成灰底）。

    只代理学校 30 km 圈内、z<=17 的 Esri 瓦片；缓存落 RUNTIME_DIR，
    不在发布目录里，避免每次重新发布都把瓦片缓存清掉。
    30 km 圈内 z17 = 1.14 m/px，z16 = 2.19 m/px，均达到「地面 4 m 以下」要求。
    """
    if not (0 <= z <= 19 and 0 <= x < (1 << z) and 0 <= y < (1 << z)):
        return Response("bad tile", status=400)

    n = 1 << z
    lon = x / n * 360.0 - 180.0
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))

    def haversine(a, b, c, d):
        r = 6371.0
        p1, p2 = math.radians(a), math.radians(c)
        dp, dl = p2 - p1, math.radians(d - b)
        v = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
        return 2 * r * math.asin(math.sqrt(v))

    if haversine(23.142046, 113.440032, lat, lon) > 32:
        return Response("outside 30km campus area", status=403)

    # 只缓存 z<=17（30 km 全覆盖的量级）；z18/z19 是"凑近看"的层级，
    # 全量缓存会吃掉数 GB 磁盘，因此按需中转、不落盘，靠浏览器缓存复用。
    cache = RUNTIME_DIR / "satellite_tiles" / str(z) / str(x) / ("%d.jpg" % y)
    if z <= 17 and cache.is_file() and cache.stat().st_size > 1000:
        return Response(cache.read_bytes(), mimetype="image/jpeg",
                        headers={"Cache-Control": "public, max-age=86400"})

    url = ("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/"
           "MapServer/tile/%d/%d/%d" % (z, y, x))
    try:
        # 强制直连：本机历史坏代理 7891 会让所有境外瓦片 000
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        data = opener.open(req, timeout=20).read()
        if len(data) < 1000:
            return Response("empty tile", status=502)
        if z <= 17:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_bytes(data)
        return Response(data, mimetype="image/jpeg",
                        headers={"Cache-Control": "public, max-age=86400"})
    except Exception as e:
        return Response("tile upstream failed: %s" % type(e).__name__, status=502)


@app.route("/")
def root():
    return _redirect_to_app()


@app.route("/app")
def app_no_slash():
    return _redirect_to_app()


@app.route("/app/")
@app.route("/app/<path:sub>")
def spa(sub=""):
    # 真实存在的文件优先返回
    if sub:
        target = WEBAPP / sub
        if target.is_file():
            return send_from_directory(WEBAPP, sub)
    # 其余一律回 index.html，交给前端路由处理
    resp = send_from_directory(WEBAPP, "index.html")
    resp.headers["Cache-Control"] = "no-cache"
    return resp


# 3D/实景页面使用根绝对路径（/models、/textures、/panorama、/township 等），
# 公网网关下这些路径会落到兜底 API 路由，这里显式映射到 webapp 实体文件。
_ROOT_ASSET_DIRS = ("models", "textures", "panorama", "satellite", "township", "township-photo", "guangdong")


def _register_root_asset_routes():
    for _d in _ROOT_ASSET_DIRS:
        def _view(sub="", _dir=_d):
            return send_from_directory(WEBAPP / _dir, sub)
        _ep = "webapp_asset_" + _d.replace("-", "_")
        app.add_url_rule("/%s/<path:sub>" % _d, endpoint=_ep, view_func=_view)


_register_root_asset_routes()


# index.html 里引用的是根路径 /favicon.svg 等，这些不在 /app/ 下，必须单独映射
@app.route("/favicon.ico", endpoint="cloud_favicon_ico")
def cloud_favicon_ico():
    return send_from_directory(WEBAPP, "favicon.ico")


@app.route("/favicon.svg", endpoint="cloud_favicon_svg")
def cloud_favicon_svg():
    return send_from_directory(WEBAPP, "favicon.svg")


@app.route("/favicon.png", endpoint="cloud_favicon_png")
def cloud_favicon_png():
    return send_from_directory(WEBAPP, "favicon.png")


@app.route("/Logo.jpg", endpoint="cloud_logo")
def cloud_logo():
    return send_from_directory(WEBAPP, "Logo.jpg")


# 前端会请求很多本地版独有的业务接口（库存、公告、角色…）。
# 云端版没有这些数据，统一返回**结构正确的空数据**，而不是 data:null。
# 返回 null 会让页面里 `res.data.records` / `res.data.enabled` 直接抛 TypeError，
# 整页渲染中断变白屏——这就是「导航栏点进去一片空白」的根因之一。
# 账号相关接口更不能兜底成 code=200：那样前端会误以为注册成功，接着登录必然失败。
_ARRAY_HINTS = (
    "/list", "/users", "/tags", "/documents", "/logs", "/records",
    "/chains", "/events", "/tasks", "/pending-approval", "/achievements",
    "/notices", "/alerts", "/devices", "/farms",
    # 消息中心：前端用 for...of / 展开运算符处理，返回 {} 会报 "is not iterable"
    "/chat-group", "/contacts", "/messages", "/friends", "/requests",
    "/members", "/groups", "/conversations", "/notifications",
    "/decision-chains", "/sensor-events", "/farmland-advice",
)


def _empty_for(path: str):
    # Flask 的 <path:...> 捕获串不带前导斜杠（"chat-group" 而不是 "/chat-group"），
    # 这里统一补上，否则 endswith("/chat-group") 永远不成立，单段路径会误判成对象。
    p = "/" + path.split("?")[0].strip("/")
    if p.endswith("/page") or p.endswith("/pages"):
        return {"records": [], "total": 0, "size": 10, "current": 1, "pages": 0}
    if p.endswith("/unread") or p.endswith("/count"):
        return 0
    if any(p.endswith(h) or h + "/" in p + "/" for h in _ARRAY_HINTS):
        return []
    return {}


@app.route("/<path:_any>", methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"])
def fallback(_any):
    if request.method == "OPTIONS":
        return ok(None)
    if _any.startswith("user/") or _any == "user":
        return err(f"接口不存在：/{_any}", "404")
    return ok(_empty_for(_any))


# ============================================================
#  启动
# ============================================================


def warmup():
    print("[cloud] 预热模型…", flush=True)
    import numpy as np
    dummy = np.full((ds.IMGSZ, ds.IMGSZ, 3), 128, np.uint8)
    for name in ds.CROP_MODELS.values():
        try:
            t0 = time.time()
            ds.get_model(name).predict(dummy, imgsz=ds.IMGSZ, conf=0.5, verbose=False, device="cpu")
            print(f"[cloud] 预热 {name} OK {int((time.time()-t0)*1000)}ms", flush=True)
        except Exception as e:
            print(f"[cloud] 预热 {name} 失败: {type(e).__name__}: {e}", flush=True)


# ------------------------------------------------------------
#  补齐农户端只读接口（农田总览 / 农情日报 / 实时天气）
#  数据源与广东 21 市一致，均为 field_evidence 实测值
# ------------------------------------------------------------
import cloud_readonly_api  # noqa: E402

cloud_readonly_api.register(app, ok, err, db, _gd_rows, seed_guangdong)


# ---------------------------------------------------------------- 现场网关代理
# 公网页面通过同源 /live/* 访问 Jetson 现场网关，避免前端硬编码局域网 IP。
# 沙盒通常无法访问局域网，此时返回明确 JSON 错误，不伪造数据。
LIVE_BASE = os.environ.get("AGRI_LIVE_BASE", "https://agri-jetson-123.tail83f79e.ts.net")
VISION_BASE = os.environ.get("AGRI_VISION_BASE", "https://agri-jetson-123.tail83f79e.ts.net:8443")

# 让 diagnosis_service 偏精确的 /api/extra/* 路由也优先转发到现场视觉服务，
# 否则它们会先命中 diagnosis_service 的本地占位（deployed:false / 0.0MB）。
try:
    ds.PROXY_VISION_BASE = VISION_BASE
except Exception:
    pass


def _proxy_remote(base, path, timeout=20):
    import urllib.request
    url = base.rstrip("/") + path
    try:
        req = urllib.request.Request(url, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return Response(r.read(), mimetype=r.headers.get("Content-Type", "application/octet-stream"))
    except Exception as e:
        return jsonify({"code": "503", "msg":
                        "现场网关不可达（云端沙盒通常无法访问局域网）。"
                        "请在现场网络或 Tailscale 环境直接访问 Jetson 网关。"
                        "详情：" + type(e).__name__ + ": " + str(e),
                        "data": None}), 503


def _proxy_stream(base, path, timeout=30):
    """MJPEG 等无限流的透传代理。

    不能用 _proxy_remote：它靠 r.read() 等待完整响应体，而 MJPEG 永远不结束，
    会一直阻塞直到超时，前端表现为黑屏。这里逐块转发，保留原始 boundary。
    """
    import urllib.request
    url = base.rstrip("/") + path
    try:
        r = urllib.request.urlopen(url, timeout=timeout)
    except Exception as e:
        return jsonify({"code": "503", "msg":
                        "视频流不可达。详情：" + type(e).__name__ + ": " + str(e),
                        "data": None}), 503

    ctype = r.headers.get("Content-Type", "multipart/x-mixed-replace; boundary=frame")

    def gen():
        try:
            while True:
                chunk = r.read(8192)
                if not chunk:
                    break
                yield chunk
        except Exception:
            pass
        finally:
            try:
                r.close()
            except Exception:
                pass

    resp = Response(gen(), mimetype=ctype)
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["X-Accel-Buffering"] = "no"
    return resp


@app.route("/live/<path:subpath>", methods=["GET", "POST"])
def live_proxy(subpath):
    path = "/" + subpath
    if request.query_string:
        path += "?" + request.query_string.decode("utf-8", errors="replace")
    if request.method == "GET" and subpath in ("video", "stream", "stream_detected", "mjpeg"):
        return _proxy_stream(LIVE_BASE, path)
    body = request.get_data()
    # 必须按 request.method 转发，不能只看 body 是否为空：
    # 页面的 /vprint/identify、/vprint/enroll 都是「无 body 的 POST」，
    # 旧写法会把它们降级成 GET，上游立刻回 405，按钮表现为「服务不可达」。
    if request.method == "POST" or body:
        import urllib.request
        try:
            req = urllib.request.Request(
                LIVE_BASE.rstrip("/") + path,
                data=body if body else b"",
                headers={"Content-Type": request.headers.get(
                    "Content-Type", "application/json")},
                method=request.method)
            with urllib.request.urlopen(req, timeout=90) as r:
                return Response(r.read(), mimetype=r.headers.get(
                    "Content-Type", "application/octet-stream"))
        except Exception as e:
            return jsonify({"code": "503", "msg": "现场网关不可达：" + type(e).__name__ + ": " + str(e),
                            "data": None}), 503
    # 单帧取图经 Funnel 首次建连要 5~9 秒（含 TLS + 中继），20 秒的默认超时会把它掐断，
    # 前端只看到 503。给它更宽的时间，并把上游错误码透传出去便于定位。
    if subpath.startswith("frame") or subpath.startswith("snapshot") or subpath.startswith("video_fast_frame"):
        return _proxy_remote(LIVE_BASE, path, timeout=60)
    return _proxy_remote(LIVE_BASE, path)


@app.route("/diag/outbound")
def diag_outbound():
    """出站连通性自检：看清 DNS 解析出的地址族，以及到现场服务的真实连通性。"""
    from urllib.parse import urlparse
    targets = {"live": LIVE_BASE, "vision": VISION_BASE}
    dns, probe = {}, {}
    for name, base in targets.items():
        try:
            host = urlparse(base).hostname
            dns[name] = sorted({i[4][0] for i in socket.getaddrinfo(host, None)})
        except Exception as e:
            dns[name] = ["ERR " + type(e).__name__ + ": " + str(e)]
        url = base.rstrip("/") + ("/health" if name == "live" else "/api/health")
        t0 = time.time()
        try:
            with urllib.request.urlopen(url, timeout=12) as r:
                probe[name] = {"ok": True, "code": r.status,
                               "ms": round((time.time() - t0) * 1000)}
        except Exception as e:
            probe[name] = {"ok": False, "err": type(e).__name__ + ": " + str(e),
                           "ms": round((time.time() - t0) * 1000)}
    return jsonify({"code": "200", "msg": "",
                    "data": {"dns": dns, "probe": probe,
                             "live_base": LIVE_BASE, "vision_base": VISION_BASE}})


@app.route("/api/extra/<path:subpath>", methods=["GET", "POST"])
def extra_model_proxy(subpath):
    """扩展检测模型接口代理，让公网页面也能用新增的三个模型。"""
    path = "/api/extra/" + subpath
    body = request.get_data()
    if body:
        import urllib.request
        try:
            req = urllib.request.Request(VISION_BASE.rstrip("/") + path, data=body,
                                         headers={"Content-Type": request.headers.get("Content-Type", "multipart/form-data")})
            with urllib.request.urlopen(req, timeout=120) as r:
                return Response(r.read(), mimetype=r.headers.get("Content-Type", "application/json"))
        except Exception as e:
            return jsonify({"code": "503", "msg": "视觉服务不可达：" + type(e).__name__ + ": " + str(e),
                            "data": None}), 503
    return _proxy_remote(VISION_BASE, path, timeout=30)


@app.route("/api/detect/<path:subpath>", methods=["GET", "POST", "OPTIONS"])
@app.route("/api/plantvillage/<path:subpath>", methods=["GET", "POST", "OPTIONS"])
@app.route("/api/health", methods=["GET"], endpoint="vision_health_proxy")
def vision_api_proxy(subpath=None):
    """把病害识别/整叶分类 API 真正代理到 Jetson 视觉服务。

    修复前：catch-all 对这些路径返回 ok({})，前端拿到 code=200 但 data 为空，
    看起来"接口通"实际没有任何检测结果。这里改为转发到 VISION_BASE(:5000)。
    """
    if request.method == "OPTIONS":
        return ok(None)
    if subpath is None:
        path = "/api/health"
    elif request.path.startswith("/api/plantvillage/"):
        path = "/api/plantvillage/" + subpath
    else:
        path = "/api/detect/" + subpath
    body = request.get_data()
    if body:
        import urllib.request
        try:
            req = urllib.request.Request(
                VISION_BASE.rstrip("/") + path, data=body,
                headers={"Content-Type": request.headers.get(
                    "Content-Type", "multipart/form-data")}, method="POST")
            with urllib.request.urlopen(req, timeout=120) as r:
                return Response(r.read(), mimetype=r.headers.get(
                    "Content-Type", "application/json"))
        except Exception as e:
            return jsonify({"code": "503", "msg":
                            "视觉服务不可达：" + type(e).__name__ + ": " + str(e),
                            "data": None}), 503
    return _proxy_remote(VISION_BASE, path, timeout=60)


if __name__ == "__main__":
    init_db()
    ds.load_kb()
    print(f"[cloud] 知识库 {ds.KB_PATH}", flush=True)
    print(f"[cloud] 前端目录 {WEBAPP}", flush=True)
    if os.environ.get("SKIP_WARMUP") != "1":
        warmup()

    port = int(os.environ.get("PORT", "8080"))
    # 沙箱要单进程单端口；threaded 让上传推理与静态资源并发不互相堵
    app.run(host="0.0.0.0", port=port, debug=False, threaded=True)
