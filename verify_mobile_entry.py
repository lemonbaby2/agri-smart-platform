"""手机端分享入口回归测试。

用法：python verify_mobile_entry.py
验证：
1. 旧根路径 /?sharecode=... 会被 WorkBuddy 网关判为「链接不完整」（回归证据）；
2. 正确的 /app/?sharecode=... 在手机 UA 下可打开、注册/登录、保留登录态；
3. 旧 .ts.net 固定入口仅作回归诊断，当前返回 502，不再计入通过条件。
"""
import json
import time
from playwright.sync_api import sync_playwright

BASE = "https://brics-agent-prep.app.workbuddy.host"
SHARE = "QQTKP5VRM6"
PERMANENT = "https://lemonbaby2.github.io/agri-entry/"
ENTRY = f"{BASE}/app/?sharecode={SHARE}"
LEGACY = f"{BASE}/?sharecode={SHARE}"
FALLBACK = "https://pc-20251018bohh.tail83f79e.ts.net/app/"
PROBE_USER = "probe_m_1128"
PROBE_PASS = "Probe@123456"
UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) "
      "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1")


def main():
    result = {"permanent": PERMANENT, "entry": ENTRY, "legacy": LEGACY, "fallback": FALLBACK}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(user_agent=UA, viewport={"width": 390, "height": 844},
                                  device_scale_factor=3, is_mobile=True, has_touch=True)

        # 1) 旧根路径在网关层会 302 且把 sharecode 从 Location 中吞掉
        old_resp = ctx.request.get(LEGACY, max_redirects=0)
        result["legacy_http_status"] = old_resp.status
        result["legacy_location"] = old_resp.headers.get("location")
        result["legacy_status"] = (
            result["legacy_http_status"] in (301, 302, 303, 307, 308)
            and "sharecode=" not in (result["legacy_location"] or "")
        )

        # 2) 永久入口：无查询参数，自动跳到带 sharecode 的完整 /app/ 路径
        perm = ctx.new_page()
        perm_resp = perm.goto(PERMANENT, wait_until="networkidle", timeout=60000)
        result["permanent_status"] = perm_resp.status if perm_resp else None
        result["permanent_final_url"] = perm.url
        result["permanent_title"] = perm.title()
        html = perm.content()
        result["permanent_has_full_link"] = ENTRY in html
        result["permanent_has_qr"] = "qr-entry" in html
        perm.close()

        # 3) 正确入口：首次访问拿网关 cookie，API 注册/登录，前端登录
        page = ctx.new_page()
        result["console_errors"] = []
        result["api_responses"] = []
        page.on("console", lambda m: result["console_errors"].append(m.text)
                if m.type == "error" else None)
        page.on("response", lambda r: result["api_responses"].append(
            {"url": r.url, "status": r.status})
            if "/user/" in r.url else None)
        resp = page.goto(ENTRY, wait_until="networkidle", timeout=60000)
        result["entry_status"] = resp.status if resp else None
        result["entry_title"] = page.title()

        reg = ctx.request.post(
            f"{BASE}/user/register",
            data={"username": PROBE_USER, "password": PROBE_PASS,
                  "confirmPassword": PROBE_PASS},
            headers={"Content-Type": "application/json"},
        )
        reg_body = reg.json()
        result["register_code"] = reg_body.get("code")
        result["register_msg"] = reg_body.get("msg")
        # 已存在账号时 registration 返回 400，不阻断后续登录

        page.goto(f"{BASE}/app/login?sharecode={SHARE}", wait_until="networkidle", timeout=60000)
        page.get_by_placeholder("请输入用户名").fill(PROBE_USER)
        page.get_by_placeholder("请输入密码").fill(PROBE_PASS)
        page.get_by_role("button", name="登录", exact=True).click()
        page.wait_for_timeout(2500)
        result["after_login_url"] = page.url
        result["has_token"] = bool(page.evaluate(
            "() => (sessionStorage.getItem('user') || localStorage.getItem('user') || '').length > 20"))
        result["login_visible"] = page.get_by_text("登录", exact=True).count() > 0
        page.close()

        # 诊断旧固定域名：当前返回 502，已从交付入口移除，不计入 passed。
        fb = ctx.new_page()
        try:
            r2 = fb.goto(FALLBACK, wait_until="domcontentloaded", timeout=15000)
            result["fallback_status"] = r2.status if r2 else None
            result["fallback_title"] = fb.title()
        except Exception as exc:
            result["fallback_status"] = None
            result["fallback_error"] = str(exc)[:160]
        fb.close()

        browser.close()
    result["passed"] = (
        # 固定入口页已改成落地页（不再自动跳转），只要能打开、标题正确、
        # 且页面里出现完整带 sharecode 的链接就判定通过
        result.get("permanent_status") == 200
        and "帮帮农" in (result.get("permanent_title") or "")
        and result.get("permanent_has_full_link") is True
        and result.get("entry_status") == 200
        and result.get("entry_title") == "Bang Bang Agro"
        and result.get("register_code") in ("200", 200, "400")
        and "/login" not in (result.get("after_login_url") or "")
        and result.get("has_token") is True
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
