"""农友圈 / 实景孪生 页面截图验收（Playwright）。

用真实账号登录后访问 #/community 与 #/reality-twin，截图落盘到 docs/shots/。
"""
import os
import sys

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:9090/app/"
USER = os.environ.get("AGRI_USER", "demoA1796040284")
PWD = os.environ.get("AGRI_PWD", "123456")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs", "shots")
os.makedirs(OUT, exist_ok=True)


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--use-gl=swiftshader", "--enable-unsafe-swiftshader"])
        ctx = browser.new_context(viewport={"width": 1500, "height": 900}, device_scale_factor=1.5)
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

        page.goto(BASE + "login", wait_until="domcontentloaded")
        page.wait_for_timeout(2500)
        # 登录
        inputs = page.locator("input")
        inputs.nth(0).fill(USER)
        inputs.nth(1).fill(PWD)
        page.locator("button").filter(has_text="登").first.click()
        page.wait_for_timeout(4000)
        print("url after login:", page.url)

        page.goto(BASE + "community", wait_until="domcontentloaded")
        page.wait_for_timeout(3500)
        page.screenshot(path=os.path.join(OUT, "community.png"), full_page=False)
        print("community shot ok")

        page.goto(BASE + "reality-twin", wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        page.screenshot(path=os.path.join(OUT, "reality-twin.png"), full_page=False)
        print("reality-twin shot ok")

        # 3D 页面入口按钮是否渲染
        page.goto(BASE + "farmmap3d", wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        entry = page.locator(".reality-entry")
        print("farmmap3d reality-entry count:", entry.count())
        page.screenshot(path=os.path.join(OUT, "farmmap3d-entry.png"), full_page=False)

        if errors:
            print("---- console errors ----")
            for e in errors[:12]:
                print(" ", e[:200])
        browser.close()


if __name__ == "__main__":
    sys.exit(main())
