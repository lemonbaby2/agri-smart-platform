# -*- coding: utf-8 -*-
"""
帮帮农智慧农业平台 · 桌面客户端
================================================================
双击即进入系统界面，不打开任何浏览器。

设计要点
--------
1. 主界面用 Qt WebEngine（内嵌 Chromium）承载现有 Vue 工作台，
   等效于「去掉地址栏的专用客户端」，视觉与交互都是桌面软件。
2. 启动时自动按序拉起 MariaDB → 诊断引擎 → 业务服务，就绪后再加载页面；
   加载期间显示内置启动页（进度条 + 当前步骤），不是浏览器白屏。
3. 关闭窗口 = 最小化到托盘（像 QQ）；托盘菜单里才有「退出」，
   退出时才停服务，避免误关导致数据未落盘。
4. 若机器缺少 WebEngine 内核，自动降级为提示面板 + 系统浏览器，功能不丢。

命令行参数
----------
    --no-start   只打开窗口，不自动拉起后端服务
    --console    走旧版状态控制台（launcher_qt_console_backup.py 可单独运行）
"""

import os
import sys
import socket
import json
import subprocess
import urllib.request
from pathlib import Path

# ---- WebEngine 必须在 QApplication 之前设好环境 ----
os.environ.setdefault(
    "QTWEBENGINE_CHROMIUM_FLAGS",
    "--disable-gpu --disable-software-rasterizer --autoplay-policy=no-user-gesture-required",
)

# 排障用：设置 AGRI_DEBUG_PORT=9222 后可用 Chrome DevTools / Playwright 连入内嵌页面，
# 复现「页面加载不出来」这类问题时不必靠猜。默认关闭，不影响正常使用。
_debug_port = os.environ.get("AGRI_DEBUG_PORT")
if _debug_port:
    os.environ["QTWEBENGINE_REMOTE_DEBUGGING"] = _debug_port

from PySide6.QtCore import Qt, QUrl, QTimer
from PySide6.QtGui import QIcon, QFont, QPixmap, QColor, QAction
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QLabel, QPushButton, QVBoxLayout,
    QHBoxLayout, QFrame, QSystemTrayIcon, QMenu, QMessageBox,
)

try:
    from PySide6.QtWebEngineWidgets import QWebEngineView
    HAS_WEBENGINE = True
except Exception:  # 没装 WebEngine 时降级
    HAS_WEBENGINE = False

ROOT = Path(__file__).resolve().parents[2]
ICON_PATH = ROOT / "favicon.ico"
LOG_DIR = ROOT / "logs"
BASE = "http://127.0.0.1:9090"
ENTRY = BASE + "/app/"

C_CARD = "#ffffff"
C_TEXT = "#1f2937"
C_SUB = "#6b7280"
C_GREEN = "#22c55e"
C_AMBER = "#f59e0b"

CREATE_NO_WINDOW = 0x08000000


# ============================================================
#  服务探活与拉起
# ============================================================

def _http_ok(url, timeout=1.5):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return 200 <= r.status < 400
    except Exception:
        return False


def _run_bat(name):
    bat = ROOT / "scripts" / name
    if not bat.exists():
        return False
    try:
        subprocess.Popen(
            ["cmd", "/c", str(bat)],
            cwd=str(ROOT),
            creationflags=CREATE_NO_WINDOW,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True
    except Exception:
        return False


def db_up():
    s = socket.socket()
    s.settimeout(0.8)
    try:
        s.connect(("127.0.0.1", 3306))
        return True
    except Exception:
        return False
    finally:
        s.close()


def vision_up():
    return _http_ok("http://127.0.0.1:5000/api/health")


def backend_up():
    return _http_ok(BASE + "/health")


# ============================================================
#  启动过渡页
# ============================================================

START_HTML = """<!doctype html><html><head><meta charset="utf-8"><style>
html,body{margin:0;height:100%;background:linear-gradient(160deg,#f0fdf4 0%,#ecfdf5 45%,#f8fafc 100%);
font-family:"Microsoft YaHei UI","Microsoft YaHei","PingFang SC",sans-serif;overflow:hidden}
.wrap{height:100%;display:flex;align-items:center;justify-content:center;flex-direction:column}
.logo{width:78px;height:78px;border-radius:20px;background:linear-gradient(135deg,#22c55e,#16a34a);
display:flex;align-items:center;justify-content:center;box-shadow:0 12px 30px rgba(34,197,94,.28);margin-bottom:26px}
.logo span{font-size:38px}
h1{font-size:22px;color:#1f2937;margin:0 0 8px;font-weight:600}
p.sub{color:#6b7280;font-size:13px;margin:0 0 28px}
.bar{width:300px;height:6px;background:#e5e7eb;border-radius:99px;overflow:hidden}
.bar>i{display:block;height:100%;width:8%;border-radius:99px;
background:linear-gradient(90deg,#22c55e,#16a34a);transition:width .5s ease}
.steps{margin-top:22px;font-size:12.5px;color:#6b7280;line-height:2;text-align:left;min-width:240px}
.hint{margin-top:26px;font-size:12px;color:#9ca3af}
</style></head><body><div class="wrap">
<div class="logo"><span>&#127793;</span></div>
<h1>帮帮农智慧农业平台</h1>
<p class="sub">正在启动本地服务，请稍候…</p>
<div class="bar"><i id="p"></i></div>
<div class="steps" id="s">
  <div id="s1">· 初始化数据库</div>
  <div id="s2">· 加载作物诊断模型</div>
  <div id="s3">· 启动业务服务</div>
</div>
<div class="hint">首次启动约需 30 秒，之后会快很多</div>
</div><script>
window.setStage = function(step, pct){
  document.getElementById('p').style.width = pct + '%';
  for (var i=1;i<=3;i++){
    var el = document.getElementById('s'+i);
    if (!el) continue;
    var txt = el.getAttribute('data-t') || el.textContent.replace(/^[\\u2713\\u00b7]\\s*/,'');
    el.setAttribute('data-t', txt);
    el.textContent = (i < step ? '\\u2713 ' : '\\u00b7 ') + txt;
    el.style.color = (i < step ? '#16a34a' : (i === step ? '#1f2937' : '#9ca3af'));
    el.style.fontWeight = (i === step ? '600' : '400');
  }
};
</script></body></html>"""


# ============================================================
#  主窗口
# ============================================================

class DesktopApp(QMainWindow):
    def __init__(self, autostart=True):
        super().__init__()
        self.autostart = autostart
        self.started = {"db": False, "vision": False, "backend": False}
        self.remain_open = False
        self.tick_count = 0

        self.setWindowTitle("帮帮农智慧农业平台")
        self.resize(1360, 860)
        self.setMinimumSize(1024, 680)
        if ICON_PATH.exists():
            self.setWindowIcon(QIcon(str(ICON_PATH)))

        central = QWidget()
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        outer.addWidget(self._build_toolbar())

        if HAS_WEBENGINE:
            self.view = QWebEngineView()
            self.view.setStyleSheet("border:none;")
            self.view.setHtml(START_HTML, QUrl(BASE + "/"))
            outer.addWidget(self.view, 1)
        else:
            self.view = None
            outer.addWidget(self._fallback_panel(), 1)

        self._build_tray()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(1200)

        # 在线人数独立轮询：即便服务尚未全部就绪，也不影响启动流程
        self.online_timer = QTimer(self)
        self.online_timer.timeout.connect(self._refresh_online)
        self.online_timer.start(5000)
        self._refresh_online()

        if not autostart:
            self.started = {"db": db_up(), "vision": vision_up(), "backend": backend_up()}

    # ---------- 顶部工具条 ----------

    def _build_toolbar(self):
        bar = QFrame()
        bar.setFixedHeight(42)
        bar.setStyleSheet(f"QFrame{{background:{C_CARD};border-bottom:1px solid #e5e7eb;}}")
        hb = QHBoxLayout(bar)
        hb.setContentsMargins(14, 0, 10, 0)
        hb.setSpacing(10)

        title = QLabel("帮帮农 · 作物生长状态诊断平台")
        title.setFont(QFont("Microsoft YaHei UI", 10, QFont.Weight.DemiBold))
        title.setStyleSheet(f"color:{C_TEXT};border:none;")
        hb.addWidget(title)

        self.dot = QLabel("●")
        self.dot.setStyleSheet(f"color:{C_AMBER};font-size:14px;border:none;")
        hb.addWidget(self.dot)

        self.state_label = QLabel("正在启动…")
        self.state_label.setStyleSheet(f"color:{C_SUB};font-size:12px;border:none;")
        hb.addWidget(self.state_label)

        # 农户在线人数：Qt 壳直接读后端聚合接口，不登录也能看到总数；
        # 详情页仍需在工作台登录后访问，避免泄露农户隐私。
        self.online_label = QLabel("在线 — / 农户 —")
        self.online_label.setStyleSheet(
            f"color:{C_GREEN};font-size:12px;font-weight:600;border:none;"
            f"background:#ecfdf5;border-radius:10px;padding:3px 9px;")
        self.online_label.setToolTip("实时在线农户 / 注册农户数，点击打开在线看板")
        self.online_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self.online_label.mousePressEvent = lambda _e: self.go_online()
        hb.addWidget(self.online_label)
        self.online_tick = 0
        hb.addStretch()

        for text, tip, slot in (
            ("在线看板", "查看每个农户的在线状态与好友数", self.go_online),
            ("刷新", "重新加载界面", self.reload_page),
            ("首页", "回到工作台首页", self.go_home),
            ("服务状态", "查看三个服务的运行状态", self.show_console),
            ("退出", "停止全部服务并退出", self.quit_app),
        ):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFixedHeight(26)
            b.setStyleSheet(
                f"QPushButton{{background:transparent;border:none;color:{C_SUB};"
                f"font-size:12.5px;padding:0 10px;border-radius:6px;}}"
                f"QPushButton:hover{{background:#f1f5f9;color:{C_TEXT};}}"
            )
            b.clicked.connect(slot)
            hb.addWidget(b)
        return bar

    # ---------- 降级界面 ----------

    def _fallback_panel(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(60, 60, 60, 60)
        lay.setSpacing(16)
        tip = QLabel(
            "当前安装缺少内嵌浏览器内核（Qt WebEngine），无法以桌面窗口显示主界面。\n"
            "可点击下方按钮在系统浏览器中打开，功能完全一致。"
        )
        tip.setWordWrap(True)
        tip.setStyleSheet(f"color:{C_SUB};font-size:13px;")
        lay.addWidget(tip)

        b = QPushButton("在浏览器中打开工作台")
        b.setFixedHeight(40)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setStyleSheet(
            f"QPushButton{{background:{C_GREEN};color:#fff;border:none;border-radius:8px;"
            f"font-size:14px;font-weight:600;}}QPushButton:hover{{background:#16a34a;}}"
        )
        b.clicked.connect(lambda: __import__("webbrowser").open(ENTRY))
        lay.addWidget(b)
        lay.addStretch()
        return w

    # ---------- 托盘 ----------

    def _build_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = None
            return
        self.tray = QSystemTrayIcon(self)
        if ICON_PATH.exists():
            self.tray.setIcon(QIcon(str(ICON_PATH)))
        else:
            pm = QPixmap(32, 32)
            pm.fill(QColor(C_GREEN))
            self.tray.setIcon(QIcon(pm))
        self.tray.setToolTip("帮帮农智慧农业平台")

        menu = QMenu()
        for text, slot in (("打开主界面", self.show_main),
                           ("重新加载", self.reload_page),
                           ("服务状态", self.show_console)):
            a = QAction(text, self)
            a.triggered.connect(slot)
            menu.addAction(a)
        menu.addSeparator()
        a_quit = QAction("退出（停止服务）", self)
        a_quit.triggered.connect(self.quit_app)
        menu.addAction(a_quit)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: self.show_main()
            if reason == QSystemTrayIcon.ActivationReason.DoubleClick else None
        )
        self.tray.show()

    def show_main(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    # ---------- 启动轮询 ----------

    def _set_stage(self, step, pct, text=None):
        if self.view:
            try:
                self.view.page().runJavaScript(f"window.setStage && window.setStage({step}, {pct});")
            except Exception:
                pass
        if text:
            self.state_label.setText(text)

    def _tick(self):
        self.tick_count += 1

        if not self.started["db"]:
            self.started["db"] = db_up()
            if not self.started["db"]:
                self._set_stage(1, 14, "启动数据库…")
                if self.autostart and self.tick_count % 6 == 3:
                    _run_bat("run_mysql.bat")
                return

        if not self.started["vision"]:
            self.started["vision"] = vision_up()
            if not self.started["vision"]:
                self._set_stage(2, 46, "加载诊断模型…")
                if self.autostart and self.tick_count % 6 == 1:
                    _run_bat("run_vision.bat")
                return

        if not self.started["backend"]:
            self.started["backend"] = backend_up()
            if not self.started["backend"]:
                self._set_stage(3, 78, "启动业务服务…")
                if self.autostart and self.tick_count % 6 == 2:
                    _run_bat("run_backend.bat")
                return

        self.timer.stop()
        self._set_stage(4, 100, "已就绪")
        self.dot.setStyleSheet(f"color:{C_GREEN};font-size:14px;border:none;")
        self.state_label.setText("服务运行中")
        QTimer.singleShot(400, self.load_app)

    def load_app(self):
        if self.view:
            self.view.load(QUrl(ENTRY))

    def _refresh_online(self):
        """从 /community/presence/public 拉取聚合人数（无个人信息）。"""
        if not backend_up():
            return
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(BASE + "/community/presence/public", timeout=2) as r:
                data = json.loads(r.read().decode("utf-8"))
            d = data.get("data") or {}
            self.online_label.setText(
                "在线 %s / 农户 %s" % (d.get("onlineUsers", 0), d.get("totalUsers", 0)))
        except Exception:
            pass  # 后端刚重启时短暂失败属正常，下一轮再取

    # ---------- 工具栏动作 ----------

    def reload_page(self):
        if self.view:
            self.view.reload()
        else:
            self.load_app()

    def go_online(self):
        """标题栏直达农户在线看板：实时在线人数、好友数、农场数。"""
        if self.view:
            self.view.setUrl(QUrl(ENTRY + "online-farmers"))
        else:
            __import__("webbrowser").open(ENTRY + "online-farmers")

    def go_home(self):
        if self.view:
            self.view.load(QUrl(ENTRY))

    def show_console(self):
        lines = [
            f"数据库      3306   {'运行中' if db_up() else '未启动'}",
            f"诊断引擎    5000   {'运行中' if vision_up() else '未启动'}",
            f"业务服务    9090   {'运行中' if backend_up() else '未启动'}",
            "",
            f"安装目录：{ROOT}",
            f"运行日志：{LOG_DIR}",
            f"工作台入口：{ENTRY}",
        ]
        QMessageBox.information(self, "服务状态", "\n".join(lines))

    # ---------- 关闭 = 最小化到托盘 ----------

    def closeEvent(self, ev):
        if self.remain_open and self.tray:
            ev.ignore()
            self.hide()
            if not getattr(self, "_tray_tip_shown", False):
                self.tray.showMessage(
                    "帮帮农",
                    "已最小化到托盘，服务仍在后台运行。\n完全退出请右键托盘图标选「退出」。",
                    QSystemTrayIcon.MessageIcon.Information,
                    4000,
                )
                self._tray_tip_shown = True
            return
        if self.tray:
            self.tray.hide()
        ev.accept()

    def quit_app(self):
        self.remain_open = False
        try:
            subprocess.Popen(
                ["cmd", "/c", str(ROOT / "停止智慧农业平台.bat")],
                cwd=str(ROOT),
                creationflags=CREATE_NO_WINDOW,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception:
            pass
        if self.tray:
            self.tray.hide()
        QApplication.quit()


# ============================================================
#  入口
# ============================================================

def main():
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)
    app = QApplication(sys.argv)
    app.setApplicationName("帮帮农智慧农业平台")
    app.setFont(QFont("Microsoft YaHei UI", 9))

    autostart = "--no-start" not in [a.lower() for a in sys.argv[1:]]

    win = DesktopApp(autostart=autostart)
    win.remain_open = True
    win.show()

    if autostart and db_up() and vision_up() and backend_up():
        win.timer.stop()
        win._set_stage(4, 100, "服务运行中")
        win.dot.setStyleSheet(f"color:{C_GREEN};font-size:14px;border:none;")
        QTimer.singleShot(200, win.load_app)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
