"""调试：安装版 /app/login 究竟渲染了什么。"""
import sys
from playwright.sync_api import sync_playwright

PORT = sys.argv[1] if len(sys.argv) > 1 else "9090"
BASE = f"http://127.0.0.1:{PORT}"
errs = []

with sync_playwright() as p:
    b = p.chromium.launch(headless=True)
    ctx = b.new_context(viewport={"width": 1500, "height": 950}, locale="zh-CN")
    pg = ctx.new_page()
    pg.on("console", lambda m: errs.append(f"[{m.type}] {m.text}"))
    pg.on("pageerror", lambda e: errs.append(f"[pageerror] {e}"))
    pg.on("requestfailed", lambda r: errs.append(f"[reqfail] {r.url} {r.failure}"))
    pg.on("response", lambda r: errs.append(f"[{r.status}] {r.url}") if r.status >= 400 else None)

    pg.goto(BASE + "/app/login", wait_until="networkidle", timeout=60000)
    pg.wait_for_timeout(4000)
    print("URL:", pg.url)
    print("TITLE:", pg.title())
    print("inputs:", pg.eval_on_selector_all("input", "els => els.map(e => e.placeholder || e.type)"))
    print("buttons:", pg.eval_on_selector_all("button", "els => els.map(e => e.innerText.trim())"))
    print("BODY:", pg.inner_text("body")[:400].replace("\n", " | "))
    pg.screenshot(path=r"E:\现代信息\agri-smart-platform\docs\shots\_debug_login.png")
    print("---- events ----")
    for e in errs[-25:]:
        print(e)
    b.close()
