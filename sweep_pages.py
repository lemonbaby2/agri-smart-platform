# -*- coding: utf-8 -*-
"""遍历公网所有左侧菜单页面，采集白屏 / console error / 失败请求，定位哪些功能加载不出来。

用法：python sweep_pages.py [base_url] [sharecode_url]
"""
import sys
import json
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright

SHARE = sys.argv[2] if len(sys.argv) > 2 else "https://brics-agent-prep.app.workbuddy.host/app/?sharecode=QQTKP5VRM6"
BASE = (sys.argv[1] if len(sys.argv) > 1 else "{0.scheme}://{0.netloc}".format(urlparse(SHARE))).rstrip("/")

PAGES = [
    ("工作台", "home"),
    ("无人农场指挥中心", "auto-patrol"),
    ("预警研判中心", "alert-center"),
    ("3D数字孪生", "farmmap3d"),
    ("环境监测", "aether-monitor"),
    ("视觉巡检", "fruit-detect"),
    ("作物诊断", "crop-diagnosis"),
    ("消息中心", "chat"),
    ("监测分析大屏", "dashbordnew"),
    ("地块数据总览", "statistic"),
    ("地块资产图谱", "farmland"),
    ("GIS农场地图", "farm-map-gaode"),
    ("供需协同中心", "supply-center"),
    ("产销协同中心", "market-center"),
    ("系统公告", "notice"),
    ("用户管理", "user"),
    ("数据报表中心", "role"),
    ("无人农场总控仪表盘", "unmanned-dashboard"),
]

results = []

with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--no-proxy-server", "--ignore-certificate-errors"])
    ctx = b.new_context(viewport={"width": 1600, "height": 900}, ignore_https_errors=True)
    pg = ctx.new_page()

    print("== 登录 ==")
    pg.goto(SHARE, wait_until="domcontentloaded", timeout=90000)
    pg.wait_for_timeout(3000)
    ins = pg.locator("input")
    ins.nth(0).fill("admin")
    ins.nth(1).fill("admin123")
    pg.locator("button").filter(has_text="登录").first.click()
    pg.wait_for_timeout(7000)
    print("  登录后:", pg.url)

    for label, path in PAGES:
        errs, fails, api = [], [], []

        def on_console(m):
            if m.type == "error":
                errs.append(m.text[:220])

        def on_fail(r):
            fails.append(f"{r.method} {r.url.split('?')[0][-70:]} :: {r.failure}"[:200])

        def on_resp(r):
            u = r.url
            if "/api/" in u or any(k in u for k in ("/statistic", "/farmland", "/notice", "/user", "/aether",
                                                    "/regional", "/dashboard", "/crop-diagnosis", "/inventory",
                                                    "/purchase", "/sales", "/role", "/chat", "/supply", "/market",
                                                    "/patrol", "/alert", "/3d", "/models", "/files")):
                api.append((r.status, u.split("?")[0][-80:]))

        pg.on("console", on_console)
        pg.on("requestfailed", on_fail)
        pg.on("response", on_resp)

        try:
            pg.goto(f"{BASE}/app/{path}", wait_until="domcontentloaded", timeout=60000)
            pg.wait_for_timeout(5500)
        except Exception as e:
            print(f"[{label}] 打开失败 {e}")

        body = pg.locator("body").inner_text()
        empty = len(body.strip()) < 40
        bad = [s for s in ("加载失败", "请求失败", "Cannot read", "undefined", "暂无数据", "404") if s in body]
        badapi = [f"{s} {u}" for s, u in api if s >= 400]

        results.append({
            "label": label, "path": path, "url": pg.url,
            "textlen": len(body.strip()), "empty": empty,
            "bad_kw": bad, "errs": errs[:3], "fails": fails[:3], "badapi": badapi[:4],
            "api": api[:8],
        })
        print(f"[{label}] {path} 文本 {len(body.strip())} 字 | 关键词 {bad} | 报错 {len(errs)} | 失败请求 {len(fails)} | 4xx/5xx {len(badapi)}")

        pg.remove_listener("console", on_console)
        pg.remove_listener("requestfailed", on_fail)
        pg.remove_listener("response", on_resp)

    b.close()

print("\n================ 明细 ================")
for r in results:
    flag = "BLANK" if r["empty"] else ("WARN" if (r["errs"] or r["badapi"]) else "OK")
    print(f"\n[{flag}] {r['label']} ({r['path']}) 文本{r['textlen']}")
    for e in r["errs"]:
        print("   err:", e)
    for f in r["fails"]:
        print("   fail:", f)
    for a in r["badapi"]:
        print("   api:", a)
    for s, u in r["api"]:
        print(f"   api {s} {u}")

json.dump(results, open(r"E:\现代信息\agri-smart-platform\docs\sweep.json", "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print("\n详情已存 docs/sweep.json")
