"""打开新页面「大棚蓝牙接入」并截图，验证构建产物真的能跑起来。

用无代理直连 127.0.0.1，避免 Clash 把本地回环流量绕出去。
"""
import sys
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:18080/app"
SHOT = r"E:\现代信息\agri-smart-platform\docs\shots\greenhouse-link.png"

errors = []

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, args=[
        # 让 Playwright 的 http://127.0.0.1 被当成安全上下文，Web Bluetooth 才会出现
        "--unsafely-treat-insecure-origin-as-secure=http://127.0.0.1:18080",
    ])
    ctx = browser.new_context(viewport={"width": 1560, "height": 1100}, locale="zh-CN")
    page = ctx.new_page()
    page.on("console", lambda m: errors.append(f"[console.{m.type}] {m.text}") if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(f"[pageerror] {e}"))

    print("1. 打开登录页", BASE + "/login")
    page.goto(BASE + "/login", wait_until="networkidle", timeout=60000)
    page.screenshot(path=r"E:\现代信息\agri-smart-platform\docs\shots\_login.png")

    print("2. 填账号 admin/admin123")
    page.fill('input[placeholder="请输入用户名"]', "admin")
    page.fill('input[placeholder="请输入密码"]', "admin123")
    page.screenshot(path=r"E:\现代信息\agri-smart-platform\docs\shots\_login_filled.png")

    print("3. 提交登录")
    page.click('button:has-text("登录")')
    page.wait_for_timeout(3500)
    cur = page.url
    print("   登录后 URL:", cur)

    print("4. 直接跳到新页面")
    page.goto(BASE + "/greenhouse-link", wait_until="networkidle", timeout=60000)
    page.wait_for_timeout(2500)

    # 等页面主标题出现
    try:
        page.wait_for_selector("text=大棚硬件直连接入", timeout=15000)
        print("   标题出现 OK")
    except Exception as e:
        print("   !! 标题未出现:", e)

    api_supported = page.evaluate("!!navigator.bluetooth")
    print("   navigator.bluetooth 可用:", api_supported)

    page.screenshot(path=SHOT, full_page=True)
    print("5. 截图保存:", SHOT)

    # 抓取页面上的关键文案，确认渲染的是新页面而不是 404
    body = page.inner_text("body")[:600]
    print("---- 页面文本片段 ----")
    print(body.replace("\n", " | ")[:600])

    browser.close()

print("---- 控制台错误 ----")
if errors:
    for e in errors[:20]:
        print(e)
else:
    print("无")
