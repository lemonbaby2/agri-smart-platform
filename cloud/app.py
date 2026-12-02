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
import base64
import hashlib
import sqlite3
import traceback
from pathlib import Path

from flask import request, send_from_directory, redirect, jsonify, Response

BASE = Path(__file__).resolve().parent
# 嵌入式 Python 的 _pth 会限制 sys.path，显式把本目录放进搜索路径
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

# ---- 先修正知识库路径，再导入诊断引擎（它的默认相对路径是按本地安装目录算的）----
import diagnosis_service as ds

ds.KB_PATH = BASE / "knowledge" / "disease_kb.json"

app = ds.app
WEBAPP = BASE / "webapp"
DB_PATH = BASE / "data" / "agri.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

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


# ------------------------------------------------------------
#  账号快照：容器重建后保留用户注册的账号
#  云端沙箱每次发布都会重建 SQLite，只靠 seed_admin() 会丢掉用户账号。
#  仓库随包携带 cloud/data/user_snapshot.json（含 PBKDF2 哈希，不含明文密码），
#  启动时若 sys_user 里除了 admin/demo 之外还有账号则补灌回来。
# ------------------------------------------------------------
USER_SNAPSHOT = BASE / "data" / "user_snapshot.json"


def _load_user_snapshot():
    if not USER_SNAPSHOT.is_file():
        return []
    try:
        data = json.loads(USER_SNAPSHOT.read_text(encoding="utf-8"))
        return data.get("users") or []
    except Exception as e:
        print(f"[cloud] 账号快照读取失败: {e}", flush=True)
        return []


def restore_users_from_snapshot():
    users = _load_user_snapshot()
    if not users:
        return
    default = {os.environ.get("APP_USER", "admin"), os.environ.get("APP_DEMO_USER", "demo")}
    restored = 0
    with db() as c:
        for u in users:
            name = (u.get("username") or "").strip()
            if not name or name in default:
                continue
            if c.execute("SELECT 1 FROM sys_user WHERE username = ?", (name,)).fetchone():
                continue
            c.execute(
                "INSERT OR REPLACE INTO sys_user "
                "(id,username,password,nickname,role,avatar_url,security_question,security_answer,create_time) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (u.get("id"), name, u.get("password"), u.get("nickname"),
                 u.get("role") or "ROLE_USER", u.get("avatar_url"),
                 u.get("security_question"), u.get("security_answer"), u.get("create_time")),
            )
            restored += 1
    if restored:
        print(f"[cloud] 已从快照恢复 {restored} 个用户账号", flush=True)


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
    """从请求头 token / Authorization 里取出用户 id；取不到返回 None。"""
    t = request.headers.get("token") or request.headers.get("Authorization") or ""
    if t.lower().startswith("bearer "):
        t = t[7:]
    parts = t.strip().split(".")
    if len(parts) != 3:
        return None
    try:
        return json.loads(_b64url_dec(parts[1])).get("sub")
    except Exception:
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
    return ok("密码重置成功")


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
    finally:
        conn.close()
    return ok({"scenes": scene_count, "posts": post_count,
               "users": user_count, "cities": city_count})


@app.route("/community/presence/farmers", methods=["GET"])
def cloud_farmers():
    conn = db()
    try:
        rows = conn.execute(
            "SELECT u.id AS userId, u.username, u.nickname, u.avatar_url AS avatar, "
            "(SELECT COUNT(*) FROM farm_scene s WHERE s.user_id=u.id) AS sceneCount, "
            "(SELECT COUNT(*) FROM agri_post p WHERE p.user_id=u.id) AS postCount "
            "FROM sys_user u ORDER BY u.id").fetchall()
    finally:
        conn.close()
    out = [{"userId": r["userId"], "username": r["username"],
            "nickname": r["nickname"] or r["username"], "avatar": r["avatar"],
            "sceneCount": r["sceneCount"], "postCount": r["postCount"],
            "online": False, "isFriend": False, "friendCount": 0} for r in rows]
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
    if token != expected:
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
    conn = db()
    try:
        users = conn.execute("SELECT COUNT(*) FROM sys_user").fetchone()[0]
    finally:
        conn.close()
    return ok({"totalUsers": users, "onlineUsers": 1, "onlineFriends": 0,
               "friendPairs": 0, "farmers": [], "source": "cloud-demo"})


@app.route("/community/presence/heartbeat", methods=["POST", "OPTIONS"])
def cloud_heartbeat():
    if request.method == "OPTIONS":
        return ok(None)
    return ok({"online": True, "mode": "cloud-demo"})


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
