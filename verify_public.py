# -*- coding: utf-8 -*-
"""用真实 Chromium 验证公网链接能否打开并登录成功。"""
import sys, json
from playwright.sync_api import sync_playwright

URL = "https://pc-20251018bohh.tail83f79e.ts.net"
SHOT = r"E:\现代信息\agri-smart-platform\docs\public_verify.png"

logs, fails, apis = [], [], []

with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--no-proxy-server", "--ignore-certificate-errors"])
    ctx = b.new_context(viewport={"width": 1440, "height": 900}, ignore_https_errors=True)
    pg = ctx.new_page()
    pg.on("console", lambda m: logs.append(f"{m.type}: {m.text}") if m.type in ("error", "warning") else None)
    pg.on("requestfailed", lambda r: fails.append(f"{r.method} {r.url} -> {r.failure}"))
    pg.on("response", lambda r: apis.append((r.status, r.request.method, r.url)) if "/user/login" in r.url or "/crop-diagnosis" in r.url else None)

    print("[1] 打开根路径")
    pg.goto(URL, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(3000)
    print("    最终 URL:", pg.url)
    print("    页面标题:", pg.title())

    # 如果落在登录页，填表
    if "login" in pg.url.lower() or pg.locator("input").count() > 0:
        print("[2] 填写登录表单")
        inputs = pg.locator("input")
        n = inputs.count()
        print("    输入框数量:", n)
        if n >= 2:
            inputs.nth(0).fill("admin")
            inputs.nth(1).fill("admin123")
            btn = pg.locator("button").filter(has_text="登录")
            if btn.count() == 0:
                btn = pg.locator("button").filter(has_text="登 录")
            if btn.count() == 0:
                btn = pg.locator("button").first
            btn.first.click()
            pg.wait_for_timeout(6000)
            print("    登录后 URL:", pg.url)

    print("[3] 当前页面文本片段")
    txt = pg.locator("body").inner_text()[:400].replace("\n", " | ")
    print("   ", txt)

    pg.screenshot(path=SHOT, full_page=False)
    print("[4] 截图已存:", SHOT)

    # 检查是否残留登录页（判断是否真的登进去了）
    body = pg.locator("body").inner_text()
    ok = ("工作台" in body or "首页" in body or "诊断" in body or "库存" in body) and "登录" not in pg.url.lower().split("#")[-1][:6]
    print("[5] 判定:", "登录成功" if ok else "可能仍在登录页/失败")

    b.close()

print("\n=== 请求失败 ===")
for f in fails[:10]:
    print("  ", f)
print("=== 登录/诊断接口响应 ===")
for s, m, u in apis[:8]:
    print(f"   {s} {m} {u}")
print("=== console error ===")
for l in logs[:10]:
    print("  ", l)
