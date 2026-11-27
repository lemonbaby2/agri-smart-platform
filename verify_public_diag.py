# -*- coding: utf-8 -*-
"""在公网上实测作物诊断页：登录 -> 进诊断页 -> 上传图片 -> 读结论。"""
from playwright.sync_api import sync_playwright

URL = "https://pc-20251018bohh.tail83f79e.ts.net"
IMG = r"E:\现代信息\agri-smart-platform\data\test_samples\tomato_early_blight_1.jpg"
SHOT = r"E:\现代信息\agri-smart-platform\docs\public_diagnosis.png"

with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--no-proxy-server", "--ignore-certificate-errors"])
    ctx = b.new_context(viewport={"width": 1440, "height": 960}, ignore_https_errors=True)
    pg = ctx.new_page()
    fails = []
    pg.on("requestfailed", lambda r: fails.append(f"{r.method} {r.url} -> {r.failure}"))

    pg.goto(URL, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2500)
    ins = pg.locator("input")
    ins.nth(0).fill("admin")
    ins.nth(1).fill("admin123")
    pg.locator("button").filter(has_text="登录").first.click()
    pg.wait_for_timeout(5000)
    print("登录后:", pg.url)

    # 直接走 hash 路由进诊断页
    pg.goto(URL.rstrip("/") + "/app/crop-diagnosis", wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(4000)
    print("诊断页 URL:", pg.url)
    body = pg.locator("body").inner_text()
    print("页面含'作物诊断':", "作物诊断" in body)
    print("文本片段:", body[:260].replace("\n", " | "))

    # 找文件输入并上传
    files = pg.locator('input[type="file"]')
    print("file input 数量:", files.count())
    if files.count() > 0:
        files.first.set_input_files(IMG)
        print("已上传图片，等待推理…")
        pg.wait_for_timeout(9000)
        body2 = pg.locator("body").inner_text()
        for kw in ["早疫", "健康分", "置信", "处置", "药剂", "结论"]:
            print(f"  含「{kw}」:", kw in body2)
        # 打印结论附近文本
        idx = body2.find("健康")
        print("  结论片段:", body2[max(0, idx-160):idx+220].replace("\n", " | ") if idx > 0 else body2[:300].replace("\n", " | "))

    pg.screenshot(path=SHOT, full_page=True)
    print("截图:", SHOT)
    print("失败请求:", fails[:5] if fails else "无")
    b.close()
