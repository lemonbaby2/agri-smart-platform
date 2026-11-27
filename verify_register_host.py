# -*- coding: utf-8 -*-
"""公网 .host 环境实测：注册 -> 登录 -> 工作台（sharecode 先建立 cookie）。"""
import sys
import time
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright

SHARE = "https://brics-agent-prep.app.workbuddy.host/app/?sharecode=QQTKP5VRM6"
BASE = "{0.scheme}://{0.netloc}".format(urlparse(SHARE))
SHOT = r"E:\现代信息\agri-smart-platform\docs\host_register.png"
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

    print("== 0. 带 sharecode 打开首页建立会话 ==")
    pg.goto(SHARE, wait_until="domcontentloaded", timeout=90000)
    pg.wait_for_timeout(3000)
    print("   落地:", pg.url)

    print("== 1. 注册页 ==")
    pg.goto(BASE + "/app/register", wait_until="domcontentloaded", timeout=90000)
    pg.wait_for_timeout(3000)
    print("   URL:", pg.url, "| 有注册卡片:", "注册" in pg.locator("body").inner_text())

    print("== 2. 提交注册 ==")
    ins = pg.locator("input")
    print("   输入框:", ins.count())
    ins.nth(0).fill(USER)
    ins.nth(1).fill(PASS)
    ins.nth(2).fill(PASS)
    pg.locator("button").filter(has_text="注").first.click()
    pg.wait_for_timeout(5000)
    body = pg.locator("body").inner_text()
    print("   注册成功提示:", "注册成功" in body or "安全问题" in body)
    skip = pg.locator("button").filter(has_text="跳过")
    if skip.count() > 0:
        skip.first.click()
        print("   已跳过密保")
        pg.wait_for_timeout(3000)
    print("   当前 URL:", pg.url)

    print("== 3. 用新账号登录 ==")
    if "/register" in pg.url:
        pg.goto(BASE + "/app/login", wait_until="domcontentloaded", timeout=90000)
        pg.wait_for_timeout(2500)
    ins = pg.locator("input")
    ins.nth(0).fill(USER)
    ins.nth(1).fill(PASS)
    pg.locator("button").filter(has_text="登录").first.click()
    pg.wait_for_timeout(8000)
    body = pg.locator("body").inner_text()
    print("   登录后 URL:", pg.url)
    print("   进入工作台:", any(k in body for k in ("工作台", "凌晨好", "早上好", "下午好", "场主", "总览")))

    pg.screenshot(path=SHOT, full_page=True)
    print("== 接口 ==")
    for s, u in api:
        print(f"   {s}  {u}")
    print("失败请求:", fails[:4] if fails else "无")
    print("console error:", errs[:6] if errs else "无")
    b.close()
