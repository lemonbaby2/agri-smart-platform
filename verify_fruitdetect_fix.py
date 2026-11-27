"""FruitDetect 监控模式状态与抓拍分析回归测试。

先启动：python -m http.server 8766 --bind 127.0.0.1 --directory frontend/dist
再运行：python verify_fruitdetect_fix.py
"""
import json
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8766"
TOKEN_JS = """
(() => {
  const p = btoa(JSON.stringify({ exp: Math.floor(Date.now() / 1000) + 3600 }));
  const token = 'x.' + p.replace(/\\+/g, '-').replace(/\\//g, '_').replace(/=+$/, '') + '.x';
  sessionStorage.setItem('user', JSON.stringify({ token, username: 'probe' }));
  sessionStorage.setItem('menus', JSON.stringify([
    { path: '/fruit-detect', name: 'FruitDetect', pagePath: 'views/FruitDetect.vue' }
  ]));
})();
"""


def main():
    result = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        page.add_init_script(TOKEN_JS)

        def fulfil(route, payload):
            route.fulfill(status=200, content_type="application/json", body=json.dumps(payload))

        page.route("**/statistic/page", lambda r: fulfil(r, {"code": "200", "data": {"records": []}}))
        page.route("**/crop-analysis/llm/health", lambda r: fulfil(r, {"code": "200", "data": {"configured": True, "model": "test-vlm"}}))
        page.route("**/crop-analysis/health", lambda r: fulfil(r, {"code": "200", "data": {"status": "UP"}}))
        page.route("**/crop-analysis/llm", lambda r: fulfil(r, {
            "code": "200",
            "data": {
                "ai_summary": "测试摘要：叶片发黄",
                "ai_advice": "测试建议：补施氮肥并复核",
                "detections": [],
                "ripeness_analysis": {"detections": [], "ripened_count": 1,
                                      "unriped_count": 0, "ripened_ratio": 100},
            },
        }))

        page.goto(BASE + "/app/index.html#/fruit-detect", wait_until="commit", timeout=60000)
        page.wait_for_selector(".decision-header .el-tag", timeout=30000)
        page.wait_for_timeout(1200)
        result["initial_status"] = page.locator(".decision-header .el-tag").inner_text()
        result["initial_hint"] = page.locator(".decision-content .empty-text").inner_text()

        # 切到监控设备：旧逻辑会误报「画面已捕获就绪」，新逻辑必须显示等待视频流。
        page.get_by_text("监控设备", exact=True).click()
        page.wait_for_timeout(400)
        result["stream_idle_status"] = page.locator(".decision-header .el-tag").inner_text()
        result["stream_idle_hint"] = page.locator(".decision-content .empty-text").inner_text()

        # 用一张本地图当 MJPEG 流源，验证 load -> 状态 -> 抓拍自动分析。
        page.locator(".stream-input input").fill(BASE + "/Logo.jpg")
        page.get_by_text("启动", exact=True).click()
        page.wait_for_timeout(1200)
        result["stream_loaded_status"] = page.locator(".decision-header .el-tag").inner_text()
        result["stream_loaded_hint"] = page.locator(".decision-content .empty-text").inner_text()

        page.get_by_text("抓拍分析", exact=True).click()
        page.wait_for_timeout(2500)
        result["after_capture_status"] = page.locator(".decision-header .el-tag").inner_text()
        result["analysis_summary"] = page.locator(".ai-narrative .narrative-text").first.inner_text()
        result["qa_visible"] = page.locator(".ai-ask").count() > 0

        browser.close()

    result["passed"] = (
        result["initial_status"] == "等待输入图像样本"
        and result["stream_idle_status"] == "等待接入视频流"
        and "配置 MJPEG 地址" in result["stream_idle_hint"]
        and result["stream_loaded_status"] == "实时画面已接入"
        and result["after_capture_status"] == "分析报告已生成"
        and "测试摘要" in result["analysis_summary"]
        and result["qa_visible"] is True
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
