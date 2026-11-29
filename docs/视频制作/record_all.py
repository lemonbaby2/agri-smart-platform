# encoding: utf-8
"""逐段录制真实系统操作，每段独立 context 录屏，箭头随旁白推进切换。"""
import json
import subprocess
import time
from pathlib import Path

from playwright.sync_api import sync_playwright
from record_demo import BASE, WORK, SHOTS, DUR, ARROW_JS, HIGHLIGHT_JS

VIDEOS = WORK / "videos"
VIDEOS.mkdir(parents=True, exist_ok=True)
STATE = WORK / "storage_state.json"


def ffprobe(path):
    return float(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "csv=p=0", str(path)]).decode().strip())


def arrow(pg, text):
    try:
        return pg.evaluate(ARROW_JS, text)
    except Exception:
        return False


def action(pg, kind):
    if kind == "login":
        try:
            pg.get_by_placeholder("请输入用户名").fill("admin")
            pg.wait_for_timeout(350)
            pg.get_by_placeholder("请输入密码").fill("admin123")
            pg.wait_for_timeout(350)
            pg.get_by_role("button", name="登录", exact=True).click()
            pg.wait_for_timeout(1600)
        except Exception as e:
            print("  login action err", str(e)[:100])
    else:
        pg.mouse.move(700, 480)
        pg.mouse.wheel(0, 150)
        pg.wait_for_timeout(400)
        pg.mouse.wheel(0, -150)
        pg.wait_for_timeout(300)


def main():
    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        # 1) 登录一次，保存 storage_state
        ctx = browser.new_context(viewport={"width": 1440, "height": 900},
                                  device_scale_factor=1)
        pg = ctx.new_page()
        pg.goto(BASE + "/login", wait_until="domcontentloaded", timeout=60000)
        pg.get_by_placeholder("请输入用户名").fill("admin")
        pg.get_by_placeholder("请输入密码").fill("admin123")
        pg.get_by_role("button", name="登录", exact=True).click()
        pg.wait_for_timeout(2800)
        ctx.storage_state(path=str(STATE))
        print("storage_state saved, url:", pg.url)
        ctx.close()

        # 2) 逐段录制
        for name, route, arrows, kind in SHOTS:
            target_dur = DUR[name]
            ctx = browser.new_context(
                viewport={"width": 1440, "height": 900},
                device_scale_factor=1,
                storage_state=str(STATE) if route != "/login" else None,
                record_video_dir=str(VIDEOS),
                record_video_size={"width": 1440, "height": 900},
            )
            pg = ctx.new_page()
            # 登录态在 sessionStorage 里，storage_state 恢复不了；每段先登录
            if route != "/login":
                pg.goto(BASE + "/login", wait_until="domcontentloaded", timeout=60000)
                try:
                    pg.get_by_placeholder("请输入用户名").fill("admin", timeout=8000)
                    pg.get_by_placeholder("请输入密码").fill("admin123", timeout=8000)
                    pg.get_by_role("button", name="登录", exact=True).click(timeout=8000)
                    pg.wait_for_timeout(2200)
                except Exception as e:
                    print(f"  {name} login err: {str(e)[:120]}")
            pg.goto(BASE + route, wait_until="domcontentloaded", timeout=60000)
            pg.wait_for_timeout(1800)
            if route != "/login":
                action(pg, kind)
            pg.wait_for_timeout(400)

            # 分段切换箭头：每段总时长平分给各箭头目标
            # 预留 1s 尾巴，避免录屏文件时长不足
            slots = arrows or [None]
            slot_dur = max(3.0, (target_dur - 1.5) / len(slots))
            for i, txt in enumerate(slots):
                if txt:
                    ok = arrow(pg, txt)
                    print(f"  {name} arrow[{i}] {txt}: {ok}")
                pg.wait_for_timeout(int(slot_dur * 1000))

            # 收尾留白
            pg.wait_for_timeout(1400)
            video_path = pg.video.path() if pg.video else None
            ctx.close()  # 关闭时落盘 webm

            if video_path and Path(video_path).exists():
                final = VIDEOS / f"{name}.webm"
                Path(video_path).rename(final)
                actual = ffprobe(final)
                print(f"REC {name} target={target_dur:.1f}s actual={actual:.1f}s -> {final.name}")
                results.append({"name": name, "target": target_dur, "actual": actual,
                                "file": str(final)})
            else:
                print(f"FAIL {name}: no video")

        browser.close()

    (WORK / "record_result.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
