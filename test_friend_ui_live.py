# -*- coding: utf-8 -*-
"""浏览器端两人真实交互：A 注册 → A 加 B → B 注册后看到申请并同意 → 互相成为好友。"""
import time

from playwright.sync_api import sync_playwright

B = "https://brics-agent-prep.app.workbuddy.host"
PW = "test123456"
sfx = int(time.time()) % 100000
U1, U2 = f"张三{sfx}", f"李四{sfx}"


def register(pg, username):
    pg.goto(f"{B}/app/register?sharecode=QQTKP5VRM6", wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2500)
    ins = pg.locator("input")
    ins.nth(0).fill(username)
    ins.nth(1).fill(PW)
    ins.nth(2).fill(PW)
    pg.locator("button").filter(has_text="注").first.click()
    pg.wait_for_timeout(3500)
    skip = pg.locator("button").filter(has_text="跳过").first
    if skip.count():
        skip.click()
    pg.wait_for_timeout(2000)


def login(pg, username):
    pg.goto(f"{B}/app/login?sharecode=QQTKP5VRM6", wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2000)
    ins = pg.locator("input")
    ins.nth(0).fill(username)
    ins.nth(1).fill(PW)
    pg.locator("button").filter(has_text="登").first.click()
    pg.wait_for_timeout(5000)
    return "home" in pg.url


with sync_playwright() as p:
    br = p.chromium.launch(headless=True, args=["--ignore-certificate-errors"])

    print("=" * 64)
    print(f"准备两个浏览器会话：A={U1}  B={U2}")

    # ---------- A 注册并登录 ----------
    ca = br.new_context(viewport={"width": 1500, "height": 950})
    pa = ca.new_page()
    register(pa, U1)
    print("A 注册完成，登录:", login(pa, U1))

    # ---------- B 注册 ----------
    cb = br.new_context(viewport={"width": 1500, "height": 950})
    pb = cb.new_page()
    register(pb, U2)
    print("B 注册完成")

    # ---------- A 打开看板，加 B ----------
    print("\n--- A 打开农户在线看板 ---")
    pa.goto(f"{B}/app/online-farmers?sharecode=QQTKP5VRM6", wait_until="domcontentloaded", timeout=60000)
    pa.wait_for_timeout(4000)
    cards = pa.locator(".card-num").all_inner_texts()
    labels = pa.locator(".card-label").all_inner_texts()
    print("统计卡片:", list(zip([l.split("\n")[0] for l in labels], cards)))

    row = pa.locator("tr", has_text=U2).first
    print("找到 B 所在行:", row.count() > 0)
    btn = row.locator("button", has_text="加好友").first
    print("按钮:", btn.inner_text() if btn.count() else "无")
    btn.click()
    pa.wait_for_timeout(3000)
    print("提示:", pa.locator(".el-message").all_inner_texts())
    print("按钮变为:", row.locator("button").all_inner_texts())

    # ---------- B 登录，看待处理申请 ----------
    print("\n--- B 登录并处理申请 ---")
    print("B 登录:", login(pb, U2))
    pb.goto(f"{B}/app/online-farmers?sharecode=QQTKP5VRM6", wait_until="domcontentloaded", timeout=60000)
    pb.wait_for_timeout(4000)
    badge = pb.locator(".req-badge").first
    print("申请红点:", badge.inner_text() if badge.count() else "无")

    pb.locator("button", has_text="好友申请").first.click()
    pb.wait_for_timeout(1500)
    items = pb.locator(".req-item").all_inner_texts()
    print("抽屉里的申请:", [i.replace("\n", " / ")[:60] for i in items])

    accept = pb.locator(".req-ops button", has_text="同意").first
    print("点同意前存在:", accept.count() > 0)
    accept.click()
    pb.wait_for_timeout(3000)
    print("提示:", pb.locator(".el-message").all_inner_texts())
    pb.screenshot(path="shot_friend_accept.png", full_page=True)

    # ---------- 双方验证好友 ----------
    print("\n--- 双方好友列表 ---")
    for name, pg in (("A", pa), ("B", pb)):
        pg.goto(f"{B}/app/online-farmers?sharecode=QQTKP5VRM6", wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(3000)
        pg.locator(".el-radio-button", has_text="我的好友").first.click()
        pg.wait_for_timeout(2000)
        names = pg.locator(".f-name").all_inner_texts()
        print(f"  {name} 的好友页:", names)

    pa.screenshot(path="shot_friend_board.png", full_page=True)
    br.close()
    print("\n✅ 浏览器端全流程完成")
