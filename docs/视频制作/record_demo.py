# encoding: utf-8
"""
智农宝 · 挑战杯演示视频录制
逐段用 Playwright 录真实系统操作，页面内注入红色箭头 SVG 指向关键元素。
每段时长对齐 narration.json 里的旁白时长。
"""
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:9090/app"
WORK = Path("E:/现代信息/_github_push/video_work")
VIDEOS = WORK / "videos"
VIDEOS.mkdir(parents=True, exist_ok=True)
NARR = json.loads((WORK / "narration.json").read_text(encoding="utf-8"))
DUR = {n["name"]: float(__import__("subprocess").check_output(
    ["ffprobe", "-v", "error", "-show_entries", "format=duration",
     "-of", "csv=p=0", n["file"]]).decode().strip()) for n in NARR}

# 每段：镜头路由 + 红色箭头指向的文字（页面内可见文本）+ 镜头内动作
SHOTS = [
    # name, route, arrow_texts (依次指向), action
    ("s00_intro", "/home", ["智能体农情日报", "核心功能"], "home"),
    ("s01_login", "/login", ["请输入用户名", "请输入密码"], "login"),
    ("s02_home", "/home", ["空气温度", "快捷控制", "待办农事"], "home"),
    ("s03_diagnosis", "/crop-diagnosis", ["作物诊断", "开始分析"], "diagnosis"),
    ("s04_visual", "/fruit-detect", ["视觉巡检", "抓拍分析"], "visual"),
    ("s05_field", "/field-inspection", ["现场巡检", "蓝牙"], "field"),
    ("s06_patrol", "/auto-patrol", ["无人农场", "巡检"], "patrol"),
    ("s07_alert", "/alert-center", ["预警", "研判"], "alert"),
    ("s08_twin", "/farmmap3d", ["3D", "数字孪生"], "twin"),
    ("s09_supply", "/supply-center", ["供给协同", "产销协同"], "supply"),
    ("s10_outro", "/home", ["GIS 指挥舱", "智能体农情日报"], "home"),
]

ARROW_JS = """
(targetText, phase) => {
  document.querySelectorAll('#wb-arrow-overlay').forEach(e => e.remove());
  const nodes = Array.from(document.querySelectorAll('body *'));
  // 优先找叶子节点；找不到再找文本最短的容器，避免选中整个 body
  let el = nodes.find(n => n.children.length === 0 &&
      (n.textContent || '').trim().includes(targetText));
  if (!el) {
    const cands = nodes.filter(n => (n.textContent || '').trim().includes(targetText)
        && n.tagName !== 'BODY' && n.tagName !== 'HTML');
    cands.sort((a,b) => (a.textContent||'').length - (b.textContent||'').length);
    el = cands[0];
  }
  if (!el) return false;
  const r = el.getBoundingClientRect();
  if (r.width === 0 || r.height === 0) return false;
  const svg = document.createElementNS('http://www.w3.org/2000/svg','svg');
  svg.id = 'wb-arrow-overlay';
  svg.style.cssText = 'position:fixed;inset:0;width:100vw;height:100vh;' +
      'pointer-events:none;z-index:2147483647;';
  const defs = document.createElementNS('http://www.w3.org/2000/svg','defs');
  defs.innerHTML = '<marker id="wbHead" markerWidth="10" markerHeight="10" ' +
      'refX="8" refY="3" orient="auto" markerUnits="strokeWidth">' +
      '<path d="M0,0 L0,6 L9,3 z" fill="#e02020"/></marker>';
  svg.appendChild(defs);
  const x = r.left + r.width / 2;
  const y = r.top + r.height / 2;
  const x1 = x + 130, y1 = y - 95;
  const line = document.createElementNS('http://www.w3.org/2000/svg','line');
  line.setAttribute('x1', x1); line.setAttribute('y1', y1);
  line.setAttribute('x2', x + 8); line.setAttribute('y2', y + 6);
  line.setAttribute('stroke', '#e02020');
  line.setAttribute('stroke-width', '5');
  line.setAttribute('stroke-linecap', 'round');
  line.setAttribute('marker-end', 'url(#wbHead)');
  line.setAttribute('opacity', '0.92');
  svg.appendChild(line);
  const circle = document.createElementNS('http://www.w3.org/2000/svg','circle');
  circle.setAttribute('cx', x); circle.setAttribute('cy', y);
  circle.setAttribute('r', '9'); circle.setAttribute('fill', 'none');
  circle.setAttribute('stroke', '#e02020'); circle.setAttribute('stroke-width', '3');
  circle.setAttribute('opacity', '0.85');
  svg.appendChild(circle);
  document.body.appendChild(svg);
  return true;
}
"""

# 给关键区域加轻微高亮描边，突出演示对象
HIGHLIGHT_JS = """
(targetText) => {
  document.querySelectorAll('.wb-hl').forEach(e => { e.style.outline=''; e.classList.remove('wb-hl'); });
  const el = Array.from(document.querySelectorAll('body *')).find(n =>
      n.children.length === 0 && (n.textContent || '').trim().includes(targetText));
  if (!el) return false;
  el.classList.add('wb-hl');
  el.style.outline = '3px solid rgba(224,32,32,0.55)';
  el.style.outlineOffset = '4px';
  el.style.borderRadius = '6px';
  return true;
}
"""


def do_action(pg, action):
    """镜头内的真实交互动作，制造画面变化。"""
    if action == "login":
        pg.get_by_placeholder("请输入用户名").fill("admin")
        pg.wait_for_timeout(500)
        pg.get_by_placeholder("请输入密码").fill("admin123")
        pg.wait_for_timeout(500)
        pg.get_by_role("button", name="登录", exact=True).click()
        pg.wait_for_timeout(1800)
    elif action in ("home", "patrol", "alert", "twin", "supply", "field", "visual", "diagnosis"):
        # 缓慢滚动制造画面动感，不触发危险操作
        pg.mouse.move(720, 500)
        pg.mouse.wheel(0, 160)
        pg.wait_for_timeout(700)
        pg.mouse.wheel(0, -160)
        pg.wait_for_timeout(500)


def record_segment(ctx, name, route, arrows, action, duration):
    pg = ctx.new_page()
    target = f"{BASE}{route}"
    pg.goto(target, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2200)
    do_action(pg, action)
    pg.wait_for_timeout(500)

    out = VIDEOS / f"{name}.webm"
    # Playwright 的录屏从 context 级开始；这里用 page.screencast 风格：
    # 关闭当前 page，重开一个带 record_video 的 context 会丢状态，
    # 因此改为在 context 级别统一录屏，用 page 切换时间段切割。
    pg.close()
    return out


def main():
    print("此脚本由 record_all.py 调用；保留 SHOTS / DUR 定义供复用。")
    print("总时长", round(sum(DUR.values()), 2), "s")


if __name__ == "__main__":
    main()
