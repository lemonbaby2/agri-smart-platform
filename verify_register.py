# -*- coding: utf-8 -*-
"""浏览器实测：注册新账号 -> 跳过密保 -> 用新账号登录 -> 进入工作台。
用法：python verify_register.py [url] [截图路径]
"""
import sys
import time
from playwright.sync_api import sync_playwright

URL = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8099").rstrip("/")
SHOT = (sys.argv[2] if len(sys.argv) > 2
        else r"E:\现代信息\agri-smart-platform\docs\register_verify.png")
USER = "stu%d" % (int(time.time()) % 100000)
PASS = "test123456"

with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--no-proxy-server", "--ignore-certificate-errors"])
    ctx = b.new_context(viewport={"width": 1440, "height": 900}, ignore_https_errors=True)
    pg = ctx.new_page()
    fails, errs, api = [], [], []
    pg.on("requestfailed", lambda r: fails.append(f"{r.method} {r.url} -> {r.failure}"))
    pg.on("console", lambda m: errs.append(f"{m.type}: {m.text}") if m.type == "error" else None)
    pg.on("response", lambda r: api.append((r.status, r.url.split("?")[0]))
          if "/user/" in r.url else None)

    print("== 1. 打开注册页 ==")
    pg.goto(URL + "/app/register", wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2500)
    print("   URL:", pg.url, "| 标题含注册:", "注册" in pg.locator("body").inner_text())

    print("== 2. 填写并提交 ==")
    ins = pg.locator("input")
    print("   输入框数量:", ins.count())
    ins.nth(0).fill(USER)
    ins.nth(1).fill(PASS)
    ins.nth(2).fill(PASS)
    pg.locator("button").filter(has_text="注").first.click()
    pg.wait_for_timeout(3500)

    body = pg.locator("body").inner_text()
    print("   提示含注册成功:", "注册成功" in body or "安全问题" in body)
    # 密保弹窗点「跳过」
    skip = pg.locator("button").filter(has_text="跳过")
    if skip.count() > 0:
        skip.first.click()
        print("   已跳过密保设置")
        pg.wait_for_timeout(2500)
    print("   当前 URL:", pg.url)

    print("== 3. 用新账号登录 ==")
    if "/register" in pg.url:
        pg.goto(URL + "/app/login", wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(2000)
    ins = pg.locator("input")
    ins.nth(0).fill(USER)
    ins.nth(1).fill(PASS)
    pg.locator("button").filter(has_text="登录").first.click()
    pg.wait_for_timeout(6000)

    body = pg.locator("body").inner_text()
    print("   登录后 URL:", pg.url)
    print("   进入工作台:", any(k in body for k in ("工作台", "凌晨好", "早上好", "场主", "总览")))
    print("   仍停在登录页:", "BangBang Agro" in body and ins.count() >= 2 and "登录" in body)

    pg.screenshot(path=SHOT, full_page=True)
    print("== 接口调用 ==")
    for s, u in api:
        print(f"   {s}  {u}")
    print("失败请求:", fails[:4] if fails else "无")
    print("console error:", errs[:6] if errs else "无")
    print("截图:", SHOT)
    b.close()
