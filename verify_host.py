# -*- coding: utf-8 -*-
"""在 .host 公网链接上完整走一遍：登录 -> 菜单进诊断页 -> 上传 -> 出结论。"""
import sys
from playwright.sync_api import sync_playwright

URL = "https://brics-agent-prep.app.workbuddy.host/app/?sharecode=QQTKP5VRM6"
IMG = r"E:\现代信息\agri-smart-platform\data\test_samples\tomato_early_blight_1.jpg"
SHOT = r"E:\现代信息\agri-smart-platform\docs\host_diagnosis.png"

with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--no-proxy-server", "--ignore-certificate-errors"])
    ctx = b.new_context(viewport={"width": 1440, "height": 960}, ignore_https_errors=True)
    pg = ctx.new_page()
    fails = []
    pg.on("requestfailed", lambda r: fails.append(f"{r.method} {r.url} -> {r.failure}"))

    pg.goto(URL, wait_until="domcontentloaded", timeout=90000)
    pg.wait_for_timeout(3000)
    print("落地:", pg.url)

    ins = pg.locator("input")
    ins.nth(0).fill("admin")
    ins.nth(1).fill("admin123")
    pg.locator("button").filter(has_text="登录").first.click()
    pg.wait_for_timeout(6000)
    print("登录后:", pg.url)

    # 用点菜单的方式进诊断页，避免丢失 sharecode
    link = pg.locator("text=作物诊断").first
    if link.count() > 0:
        link.click()
        pg.wait_for_timeout(4000)
    print("诊断页:", pg.url)

    body = pg.locator("body").inner_text()
    print("页面含「作物生长状态诊断」:", "作物生长状态诊断" in body)

    files = pg.locator('input[type="file"]')
    print("file input:", files.count())
    if files.count() > 0:
        files.first.set_input_files(IMG)
        pg.wait_for_timeout(1500)
        btn = pg.locator("button").filter(has_text="开始诊断")
        print("开始诊断按钮:", btn.count())
        if btn.count() > 0:
            btn.first.click()
            print("已提交，等待推理…")
            pg.wait_for_timeout(12000)
        t = pg.locator("body").inner_text()
        for kw in ["早疫", "置信", "健康", "处置", "药剂", "嘧菌酯", "累计诊断"]:
            print(f"   含「{kw}」:", kw in t)
        i = t.find("早疫")
        if i > 0:
            print("  片段:", t[max(0, i-80):i+120].replace("\n", " | "))

    pg.screenshot(path=SHOT, full_page=True)
    print("截图:", SHOT)
    print("失败请求:", fails[:5] if fails else "无")
    b.close()
