# -*- coding: utf-8 -*-
"""通用前端验证：登录 -> 工作台 -> 诊断页上传图片。用法：python verify_site.py <url>"""
import sys
from playwright.sync_api import sync_playwright

URL = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8099").rstrip("/")
IMG = r"E:\现代信息\agri-smart-platform\data\test_samples\tomato_early_blight_1.jpg"
SHOT = (sys.argv[2] if len(sys.argv) > 2 else r"E:\现代信息\agri-smart-platform\docs\cloud_verify.png")

with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--no-proxy-server", "--ignore-certificate-errors"])
    ctx = b.new_context(viewport={"width": 1440, "height": 900}, ignore_https_errors=True)
    pg = ctx.new_page()
    fails, errs = [], []
    pg.on("requestfailed", lambda r: fails.append(f"{r.method} {r.url} -> {r.failure}"))
    pg.on("console", lambda m: errs.append(f"{m.type}: {m.text}") if m.type == "error" else None)

    pg.goto(URL, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(3000)
    print("落地 URL:", pg.url)

    ins = pg.locator("input")
    print("输入框:", ins.count())
    if ins.count() >= 2:
        ins.nth(0).fill("admin")
        ins.nth(1).fill("admin123")
        pg.locator("button").filter(has_text="登录").first.click()
        pg.wait_for_timeout(6000)
    print("登录后:", pg.url)
    body = pg.locator("body").inner_text()
    print("工作台可见:", any(k in body for k in ("工作台", "凌晨好", "场主")))

    pg.goto(URL + "/app/crop-diagnosis", wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(3500)
    print("诊断页:", pg.url, "| 标题含作物诊断:", "作物诊断" in pg.locator("body").inner_text())

    files = pg.locator('input[type="file"]')
    if files.count() > 0:
        files.first.set_input_files(IMG)
        pg.wait_for_timeout(1200)
        # 点「开始诊断」
        btn = pg.locator("button").filter(has_text="开始诊断")
        if btn.count() > 0:
            btn.first.click()
            print("已点击开始诊断，等待推理…")
            pg.wait_for_timeout(10000)
        t = pg.locator("body").inner_text()
        for kw in ["早疫", "置信", "健康", "处置", "药剂"]:
            print(f"   含「{kw}」:", kw in t)

    pg.screenshot(path=SHOT, full_page=True)
    print("截图:", SHOT)
    print("失败请求:", fails[:4] if fails else "无")
    print("console error:", errs[:4] if errs else "无")
    b.close()
