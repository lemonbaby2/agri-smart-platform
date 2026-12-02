# -*- coding: utf-8 -*-
"""截图校验：登录看板，检查统计卡片、表格列、状态列是否还重叠。"""
import sys

from playwright.sync_api import sync_playwright

B = "https://brics-agent-prep.app.workbuddy.host"
USER = sys.argv[1] if len(sys.argv) > 1 else None
PW = "test123456"

with sync_playwright() as p:
    br = p.chromium.launch(headless=True)
    ctx = br.new_context(viewport={"width": 1500, "height": 950})
    pg = ctx.new_page()
    pg.goto(f"{B}/app/login?sharecode=QQTKP5VRM6", wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2000)
    ins = pg.locator("input")
    ins.nth(0).fill(USER)
    ins.nth(1).fill(PW)
    pg.locator("button").filter(has_text="登").first.click()
    pg.wait_for_timeout(4500)

    pg.goto(f"{B}/app/online-farmers?sharecode=QQTKP5VRM6", wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(4000)

    labels = pg.locator(".card-label").all_inner_texts()
    nums = pg.locator(".card-num").all_inner_texts()
    print("卡片:", list(zip([x.replace("\n", " ") for x in labels], nums)))

    headers = pg.locator(".el-table__header th").all_inner_texts()
    print("表头:", headers)

    first = pg.locator(".el-table__body tr").first
    if first.count():
        cells = first.locator("td").all_inner_texts()
        print("首行:", [c.replace("\n", " ") for c in cells])
        print("首行操作按钮:", first.locator("button").all_inner_texts())

    pg.screenshot(path="shot_board_v2.png", full_page=True)
    br.close()
    print("截图已保存 shot_board_v2.png")
