# -*- coding: utf-8 -*-
"""实测登录失败时用户看到的提示文案（复现「接口未授权(401)」问题）。

用法：python verify_login_401.py [url]
"""
import sys
from playwright.sync_api import sync_playwright

BASE = (sys.argv[1] if len(sys.argv) > 1
        else "https://brics-agent-prep.app.workbuddy.host/app/?sharecode=QQTKP5VRM6").rstrip("/")
LOGIN = BASE + "#/login"

with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--no-proxy-server", "--ignore-certificate-errors"])
    ctx = b.new_context(viewport={"width": 1280, "height": 800}, ignore_https_errors=True)
    pg = ctx.new_page()
    apis = []
    pg.on("response", lambda r: apis.append((r.status, r.url.split("?")[0],
          (r.text()[:200] if "/user/login" in r.url else ""))) if "/user/login" in r.url else None)
    pg.goto(LOGIN, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2500)
    print("URL:", pg.url)
    ins = pg.locator("input")
    print("输入框:", ins.count())
    if ins.count() >= 2:
        ins.nth(0).fill("admin")
        ins.nth(1).fill("this_password_is_wrong")
        btn = pg.locator("button").filter(has_text="登").first
        btn.click()
        pg.wait_for_timeout(3000)
        body = pg.locator("body").inner_text()
        print("看到 接口未授权:", "接口未授权" in body)
        print("看到 用户名或密码错误:", "用户名或密码错误" in body)
        print("仍在登录页:", "login" in pg.url.lower())
        # 抓取 el-message 弹层的文本
        msgs = pg.locator(".el-message").all_inner_texts()
        print("弹层提示:", msgs)
    print("接口响应:", apis)
    b.close()
