#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""手机端全站体检：iPhone 视口逐页打开，检测横向溢出/字太小/触控目标过小/控制台错误。

用法：
    python audit_mobile.py                # 体检线上站点
    python audit_mobile.py http://127.0.0.1:9090/app/   # 体检本地站点
"""
import json
import os
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "docs" / "shots" / "mobile"
OUT.mkdir(parents=True, exist_ok=True)

DEFAULT_BASE = "https://brics-agent-prep.app.workbuddy.host/app/"
SHARE = "QQTKP5VRM6"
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

PROBE = r"""
() => {
  const de = document.documentElement;
  const vw = window.innerWidth;
  const overflowX = Math.max(0, de.scrollWidth - vw);
  // 找出实际超出右边界最多的元素
  let worst = null, worstRight = vw;
  document.querySelectorAll('body *').forEach(el => {
    const r = el.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) return;
    if (r.right > worstRight + 2) { worstRight = r.right; worst = el; }
  });
  const smallTaps = [...document.querySelectorAll('button, a, .el-button, .el-menu-item')]
    .filter(el => { const r = el.getBoundingClientRect();
      return r.width > 0 && r.height > 0 && r.height < 26; }).length;
  const bodyStyle = getComputedStyle(document.body);
  return {
    vw, docW: de.scrollWidth, overflowX,
    worstTag: worst ? worst.tagName + '.' + (worst.className || '').toString().slice(0, 60) : null,
    worstRight: Math.round(worstRight),
    smallTaps,
    bodyFont: bodyStyle.fontSize,
    textLen: (document.body.innerText || '').replace(/\s+/g, '').length,
    hasSidebar: !!document.querySelector('.aside, .el-aside, aside'),
  };
}
"""


def main():
    base = (sys.argv[1] if len(sys.argv) > 1 else DEFAULT_BASE).split("?")[0].rstrip("/")
    # 网关要求每个 URL 都带 sharecode，不能只在入口带一次
    suffix = f"?sharecode={SHARE}" if "workbuddy.host" in base else ""
    route = lambda slug: f"{base}/{slug}{suffix}"
    os.environ.pop("HTTP_PROXY", None)
    os.environ.pop("HTTPS_PROXY", None)
    os.environ.pop("http_proxy", None)
    os.environ.pop("https_proxy", None)

    report = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True,
                                    args=["--use-gl=swiftshader", "--enable-unsafe-swiftshader"])
        ctx = browser.new_context(
            viewport={"width": 390, "height": 844},
            device_scale_factor=2, is_mobile=True, has_touch=True,
            user_agent=("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) "
                        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"),
        )
        # 云端若重新部署过，旧账号会消失，这里先确保测试账号存在
        try:
            ctx.request.post(base.replace("/app", "") + "/user/register",
                             data={"username": USER, "password": PWD, "confirmPassword": PWD},
                             headers={"Content-Type": "application/json"}, timeout=25000)
        except Exception as e:
            print("REGISTER-SKIP", str(e)[:100])

        pg = ctx.new_page()
        pg.goto(route("login"), wait_until="domcontentloaded", timeout=45000)
        pg.wait_for_timeout(2000)
        try:
            ins = pg.locator("input")
            ins.nth(0).fill(USER)
            ins.nth(1).fill(PWD)
            pg.locator("button").filter(has_text="登").first.click()
            pg.wait_for_timeout(4500)
        except Exception as e:
            print("LOGIN-FAIL", str(e)[:120])

        for slug, name in PAGES:
            errs = []
            handler = lambda m: errs.append(m.text[:150]) if m.type == "error" else None
            pg.on("console", handler)
            try:
                pg.goto(route(slug), wait_until="domcontentloaded", timeout=30000)
                pg.wait_for_timeout(3000 if slug != "farmmap3d" else 6500)
                info = pg.evaluate(PROBE)
                shot = OUT / f"m-{slug}.png"
                pg.screenshot(path=str(shot))
                info.update({"slug": slug, "name": name, "errors": errs[:4], "shot": str(shot)})
                print(f"{name:12s} vw={info['vw']} docW={info['docW']:4d} "
                      f"overflow={info['overflowX']:4d} taps<26={info['smallTaps']:2d} "
                      f"text={info['textLen']:5d} err={len(errs)} {info['worstTag'] or ''}")
            except Exception as e:
                info = {"slug": slug, "name": name, "exception": str(e)[:180]}
                print(f"{name:12s} EXCEPTION {str(e)[:70]}")
            finally:
                pg.remove_listener("console", handler)
            report.append(info)

        browser.close()

    (OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    bad = [r for r in report if r.get("exception") or r.get("overflowX", 0) > 4
           or r.get("errors") or r.get("textLen", 0) < 80]
    print(f"\nTOTAL={len(report)} PROBLEM={len(bad)}")
    for r in bad:
        print("  !", r["name"], "overflow=", r.get("overflowX"), "text=", r.get("textLen"),
              "err=", r.get("errors"), r.get("exception", ""))


if __name__ == "__main__":
    main()
