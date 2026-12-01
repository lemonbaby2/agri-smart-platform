#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全导航页面链路验收：逐页打开、抓控制台错误、截图、检查空白。"""
import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "docs" / "shots" / "guangdong"
OUT.mkdir(parents=True, exist_ok=True)
BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:9090/app").split("?")[0].rstrip("/")
SHARE = os.environ.get("AGRI_SHARE", "QQTKP5VRM6")
# 云端网关要求每个 URL 都带 sharecode，否则返回「链接不完整」403
SUFFIX = f"?sharecode={SHARE}" if "workbuddy.host" in BASE else ""
route = lambda slug: f"{BASE}/{slug}{SUFFIX}"
USER = os.environ.get("AGRI_USER", "demo")
PWD = os.environ.get("AGRI_PWD", "demo123456")

PAGES = [
    ("home", "工作台"),
    ("auto-patrol", "无人农场指挥中心"),
    ("alert-center", "预警研判中心"),
    ("farmmap3d", "3D数字孪生"),
    ("guangdong-data", "广东农田实景"),
    ("township-farm", "乡镇农田实景"),
    ("community", "农友圈"),
    ("online-farmers", "农户在线看板"),
    ("aether-monitor", "环境监测"),
    ("fruit-detect", "视觉巡检"),
    ("crop-diagnosis", "作物诊断"),
    ("field-inspection", "现场巡检"),
    ("chat", "消息中心"),
    ("dashbordnew", "监测分析大屏"),
    ("reality-twin", "农场实景孪生"),
    ("statistic", "地块数据总览"),
    ("farmland", "地块资产图谱"),
    ("farm-map-gaode", "GIS农场地图"),
    ("supply-center", "供给协同中心"),
    ("market-center", "产销协同中心"),
    ("role", "数据报表中心"),
    ("notice", "系统公告"),
]


def main():
    report = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True,
                                    args=["--use-gl=swiftshader", "--enable-unsafe-swiftshader"])
        ctx = browser.new_context(viewport={"width": 1500, "height": 950},
                                  device_scale_factor=1)
        pg = ctx.new_page()
        pg.goto(route("login"), wait_until="domcontentloaded")
        pg.wait_for_timeout(2200)
        ins = pg.locator("input")
        ins.nth(0).fill(USER)
        ins.nth(1).fill(PWD)
        pg.locator("button").filter(has_text="登").first.click()
        pg.wait_for_timeout(4500)

        for slug, name in PAGES:
            errs = []
            handler = lambda m: errs.append(m.text[:160]) if m.type == "error" else None
            pg.on("console", handler)
            try:
                pg.goto(route(slug), wait_until="domcontentloaded", timeout=30000)
                pg.wait_for_timeout(3200 if slug != "farmmap3d" else 6500)
                path = OUT / f"{slug}.png"
                pg.screenshot(path=str(path))
                body = pg.locator("body").inner_text()
                # 粗略判断：正文太短且无表格/卡片，视为疑似空壳
                tables = pg.locator("table, .el-table, canvas").count()
                report.append({
                    "slug": slug, "name": name,
                    "text_len": len(body), "components": tables,
                    "errors": errs[:5], "shot": str(path),
                })
                print(f"{name:14s} text={len(body):5d} canvas/table={tables:3d} err={len(errs)}")
            except Exception as e:
                report.append({"slug": slug, "name": name, "error": str(e)[:200]})
                print(f"{name:14s} EXCEPTION {str(e)[:80]}")
            finally:
                pg.remove_listener("console", handler)
        browser.close()

    (OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                     encoding="utf-8")
    bad = [r for r in report if r.get("error") or r.get("errors") or r.get("text_len", 0) < 120]
    print(f"\nTOTAL={len(report)} SUSPECT={len(bad)}")
    for r in bad:
        print("SUSPECT", r["name"], r.get("text_len"), r.get("errors"), r.get("error"))


if __name__ == "__main__":
    main()
