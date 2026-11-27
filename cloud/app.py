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
    seed_admin()
    seed_beacons()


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
    """首次启动写入默认管理员，已有则不动（不会覆盖改过的密码）。"""
    u = os.environ.get("APP_USER", "admin")
    p = os.environ.get("APP_PASS", "admin123")
    with db() as c:
        hit = c.execute("SELECT id FROM sys_user WHERE username = ?", (u,)).fetchone()
        if hit:
            return
        c.execute(
            "INSERT INTO sys_user (username, password, nickname, role, create_time) "
            "VALUES (?,?,?,?,?)",
            (u, hash_password(p), u, "ROLE_ADMIN", time.strftime("%Y-%m-%d %H:%M:%S")),
        )
        print(f"[cloud] 已创建默认管理员 {u}", flush=True)


def get_user(username):
    with db() as c:
        return c.execute("SELECT * FROM sys_user WHERE username = ?", (username,)).fetchone()


def get_user_by_id(uid):
    with db() as c:
        return c.execute("SELECT * FROM sys_user WHERE id = ?", (uid,)).fetchone()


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
    return ok({"online": False, "temperature": None, "humidity": None, "soil": None,
               "led": None, "fan": None, "pump": None, "source": "cloud-demo"})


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
