"""安装版验收：对「已安装运行中的实例」做端到端验证。

用法：
    python scripts/verify_install.py                # 默认测 http://127.0.0.1:9090
    python scripts/verify_install.py 9091           # 指定端口

验证项：
 1. /health 健康检查
 2. / 302 跳转、/app/ 200 静态首页
 3. 前端登录页真实登录（Playwright）
 4. 新页面「大棚蓝牙接入」渲染 + 截图 + 控制台零错误
 5. /ble-field/devices 带 token -> 驼峰字段
 6. /ble-field/telemetry 设备口（X-Device-Key）-> 200
 7. /ble-field/command 非法指令 -> 拒绝
 8. /ble-field/status 在线判定 + 待下发数

用 requests 时 trust_env=False 强制直连，避免 Clash 代理把 127.0.0.1 绕出去。
"""
import json
import os
import sys
import time

import requests
from playwright.sync_api import sync_playwright

PORT = sys.argv[1] if len(sys.argv) > 1 else "9090"
BASE = f"http://127.0.0.1:{PORT}"
APP = BASE + "/app"
SHOT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs", "shots")
os.makedirs(SHOT_DIR, exist_ok=True)

S = requests.Session()
S.trust_env = False  # 关键：不吃系统代理

FAILS = []
ROWS = []


def check(name, ok, detail=""):
    ROWS.append((name, "PASS" if ok else "FAIL", detail))
    if not ok:
        FAILS.append(f"{name} :: {detail}")
    print(f"[{'PASS' if ok else 'FAIL'}] {name}  {detail}")


print(f"===== 目标实例 {BASE} =====")

# ---- 1. health ----
try:
    r = S.get(BASE + "/health", timeout=10)
    check("/health 健康检查", r.status_code == 200, f"{r.status_code} {r.text[:120]}")
except Exception as e:
    check("/health 健康检查", False, repr(e)[:160])

# ---- 2. 静态入口 ----
try:
    r = S.get(BASE + "/", timeout=10, allow_redirects=False)
    check("/ 跳转", r.status_code in (301, 302), f"{r.status_code} -> {r.headers.get('Location')}")
except Exception as e:
    check("/ 跳转", False, repr(e)[:160])

try:
    r = S.get(APP + "/", timeout=15)
    ok = r.status_code == 200 and "<div id=\"app\"" in r.text
    check("/app/ 首页", ok, f"{r.status_code} len={len(r.text)}")
except Exception as e:
    check("/app/ 首页", False, repr(e)[:160])

# ---- 3~4. 前端登录 + 新页面 ----
token = ""
console_errors = []
with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, args=[
        f"--unsafely-treat-insecure-origin-as-secure={BASE}",
    ])
    ctx = browser.new_context(viewport={"width": 1560, "height": 1100}, locale="zh-CN")
    page = ctx.new_page()
    page.on("console", lambda m: console_errors.append(f"[console.{m.type}] {m.text}") if m.type == "error" else None)
    page.on("pageerror", lambda e: console_errors.append(f"[pageerror] {e}"))

    try:
        page.goto(APP + "/login", wait_until="networkidle", timeout=60000)
        page.fill('input[placeholder="请输入用户名"]', "admin")
        page.fill('input[placeholder="请输入密码"]', "admin123")
        page.click('button:has-text("登录")')
        page.wait_for_timeout(4000)
        logged = "/login" not in page.url
        check("前端登录", logged, f"URL={page.url}")
        page.screenshot(path=os.path.join(SHOT_DIR, "_install_after_login.png"))

        # 抓 token：遍历 localStorage 找 JWT（两个 '.' 的长串）
        vals = page.evaluate("() => Object.entries(localStorage)")
        for k, v in vals:
            s = str(v)
            if s.count(".") == 2 and len(s) > 40 and s.startswith("ey"):
                token = s
                break
            if s.startswith("{"):
                try:
                    j = json.loads(s)
                    for kk in ("token", "accessToken", "jwt"):
                        if isinstance(j, dict) and isinstance(j.get(kk), str) and j[kk].count(".") == 2:
                            token = j[kk]
                            break
                except Exception:
                    pass
            if token:
                break
        check("取得登录 token", bool(token), f"len={len(token)}")

        # 新页面
        page.goto(APP + "/greenhouse-link", wait_until="networkidle", timeout=60000)
        page.wait_for_timeout(2500)
        try:
            page.wait_for_selector("text=大棚硬件直连接入", timeout=15000)
            title_ok = True
        except Exception as e:
            title_ok = False
            print("   标题未出现:", e)
        check("新页面渲染（标题命中）", title_ok, "")
        bt = page.evaluate("!!navigator.bluetooth")
        print("   navigator.bluetooth 可用:", bt, "| isSecureContext:",
              page.evaluate("window.isSecureContext"))
        shot = os.path.join(SHOT_DIR, "greenhouse-link-installed.png")
        page.screenshot(path=shot, full_page=True)
        print("   截图:", shot)
        body = page.inner_text("body")
        check("页面含执行器引脚标注", ("PB0" in body and "PC13" in body), f"len={len(body)}")
    except Exception as e:
        check("前端登录", False, repr(e)[:200])
    finally:
        browser.close()

check("页面控制台零错误", len(console_errors) == 0,
      " | ".join(console_errors[:5]) if console_errors else "无")

# ---- 5~8. 后端接口（带 token）----
# JwtInterceptor 取的是裸 header「token」，值就是 JWT 本身，不带 Bearer 前缀
H = {"token": token} if token else {}

try:
    r = S.get(BASE + "/ble-field/devices", timeout=15)
    j = r.json() if r.text else {}
    check("用户口未登录被拒(401)", str(j.get("code")) == "401", f"{r.status_code} {r.text[:80]}")
except Exception as e:
    check("用户口未登录被拒(401)", False, repr(e)[:160])

DEV = "GH-VERIFY01"
payload = {
    "deviceId": DEV, "deviceName": "验收-1号棚", "plotCode": "V1",
    "temperature": 26, "humidity": 55, "lux": 210, "mode": 1,
    "led": 1, "fan": 0, "pump": 0, "jdq": 0, "beep": 0,
    "thLux": 120, "thTempUp": 38, "thTempLo": 18, "thHumi": 60,
    "raw": "S,210,26,55,1,1,0,0,0,0,120,38,18,60",
    "source": "esp32-gateway", "transport": "wifi",
}
try:
    r = S.post(BASE + "/ble-field/telemetry", json=payload,
               headers={"X-Device-Key": os.environ.get("AGRI_GATEWAY_KEY", "")}, timeout=15)
    check("/ble-field/telemetry 设备口", r.status_code == 200, f"{r.status_code} {r.text[:120]}")
except Exception as e:
    check("/ble-field/telemetry 设备口", False, repr(e)[:160])

try:
    r = S.get(BASE + "/ble-field/devices", headers=H, timeout=15)
    j = r.json() if r.text else {}
    data = j.get("data") if isinstance(j, dict) else None
    first = (data or [{}])[0] if isinstance(data, list) and data else {}
    camel = ("deviceId" in first) and ("deviceName" in first)
    check("/ble-field/devices 驼峰字段", r.status_code == 200 and camel and len(data or []) > 0,
          f"{r.status_code} n={len(data) if isinstance(data, list) else data} keys={list(first)[:6]}")
except Exception as e:
    check("/ble-field/devices 驼峰字段", False, repr(e)[:160])

try:
    r = S.post(BASE + "/ble-field/command", json={"deviceId": DEV, "cmd": "DEL *"}, headers=H, timeout=15)
    j = r.json() if r.text else {}
    check("非法指令被拦", r.status_code == 200 and str(j.get("code")) not in ("200", "0"),
          f"{r.status_code} {r.text[:120]}")
except Exception as e:
    check("非法指令被拦", False, repr(e)[:160])

try:
    r = S.post(BASE + "/ble-field/command", json={"deviceId": DEV, "cmd": "L1"}, headers=H, timeout=15)
    j = r.json() if r.text else {}
    ok1 = r.status_code == 200 and str(j.get("code")) in ("200", "0")
    r2 = S.get(BASE + f"/ble-field/command?deviceId={DEV}", headers=H, timeout=15)
    j2 = r2.json() if r2.text else {}
    d2 = j2.get("data") if isinstance(j2, dict) else {}
    cmd_taken = (d2 or {}).get("cmd") == "L1"
    check("指令下发并可被网关取走", ok1 and cmd_taken, f"post={j.get('code')} get={d2}")
except Exception as e:
    check("指令下发并可被网关取走", False, repr(e)[:160])

try:
    r = S.get(BASE + f"/ble-field/status?deviceId={DEV}", headers=H, timeout=15)
    j = r.json() if r.text else {}
    d = j.get("data") or {}
    check("/ble-field/status 在线判定", r.status_code == 200 and d.get("online") is True,
          f"online={d.get('online')} pending={d.get('pendingCmds')} temp={d.get('temperature')}")
except Exception as e:
    check("/ble-field/status 在线判定", False, repr(e)[:160])

# ---- 汇总 ----
print("\n===== 汇总 =====")
w = max(len(n) for n, _, _ in ROWS)
for n, st, d in ROWS:
    print(f"{st:4} | {n:<{w}} | {d[:90]}")
print(f"\n合计 {len(ROWS)} 项，通过 {len(ROWS) - len(FAILS)}，失败 {len(FAILS)}")
if FAILS:
    print("失败明细：")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("全部通过 ✅")
