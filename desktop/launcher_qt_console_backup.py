# encoding: utf-8
"""
帮帮农智慧农业平台 —— Qt 桌面控制台
=====================================

定位：给不熟悉命令行的使用者一个可双击的桌面入口。
   · 一眼看清三个服务的运行状态（数据库 / 诊断引擎 / 业务服务）
   · 一键启停，不用记 bat 名字
   · 实时滚动日志，出问题当场能看到原因
   · 点「进入系统」直接打开浏览器工作台

技术选择：
   用 PySide6(Qt6) 只做原生控件，不内嵌 WebEngine。
   原因：QtWebEngine 会让安装包多出约 400MB，而系统界面本身是 Vue 写的，
   用默认浏览器打开体验一致且能省下这笔体积。控制台只负责"把服务拉起来"。

启动方式（由 启动智慧农业平台.bat 调用）：
   runtime\\python\\pythonw.exe app\\desktop\\launcher_qt.py
"""
import os
import socket
import subprocess
import sys
import webbrowser
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

# app/desktop/launcher_qt.py -> 安装根目录
ROOT = Path(__file__).resolve().parents[2]
LOGS = ROOT / "logs"
ICON = ROOT / "favicon.ico"

SERVICES = [
    # (键, 显示名, 端口, 说明)
    ("mysql", "数据库 MariaDB", 3306, "存放业务数据与诊断记录"),
    ("vision", "作物诊断引擎", 5000, "ONNX 本地推理，四作物二十三病害"),
    ("backend", "业务服务与界面", 9090, "Spring Boot + 前端工作台"),
]

PORTAL = "http://localhost:9090"

# 深色科技风配色（与前端工作台一致）
C_BG = "#0f1720"
C_CARD = "#16212d"
C_LINE = "#22303f"
C_TEXT = "#e6edf3"
C_DIM = "#8b9bab"
C_GREEN = "#2ea043"
C_RED = "#d9534f"
C_AMBER = "#d29922"
C_ACCENT = "#3fb950"


def port_open(port: int, timeout: float = 0.35) -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        return s.connect_ex(("127.0.0.1", port)) == 0
    except OSError:
        return False
    finally:
        s.close()


def run_hidden(args, cwd=None):
    """静默启动子进程，不弹黑框。"""
    flags = 0
    if os.name == "nt":
        flags = subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS
    return subprocess.Popen(args, cwd=str(cwd or ROOT), creationflags=flags,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class StatusCard(QFrame):
    """单个服务的状态卡片：圆点 + 名称 + 端口 + 状态文字。"""

    def __init__(self, title: str, port: int, desc: str):
        super().__init__()
        self.port = port
        self.setObjectName("card")
        self.setStyleSheet(
            f"#card{{background:{C_CARD};border:1px solid {C_LINE};border-radius:10px;}}"
        )
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFixedHeight(74)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(12)

        self.dot = QLabel("●")
        self.dot.setFont(QFont("Segoe UI", 18))
        self.dot.setStyleSheet(f"color:{C_DIM};")
        self.dot.setFixedWidth(22)
        lay.addWidget(self.dot)

        col = QVBoxLayout()
        col.setSpacing(2)
        t = QLabel(title)
        t.setStyleSheet(f"color:{C_TEXT};font-size:14px;font-weight:600;")
        d = QLabel(f"{desc}   ·   127.0.0.1:{port}")
        d.setStyleSheet(f"color:{C_DIM};font-size:11px;")
        col.addWidget(t)
        col.addWidget(d)
        lay.addLayout(col, 1)

        self.state = QLabel("检测中")
        self.state.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.state.setStyleSheet(f"color:{C_DIM};font-size:12px;")
        lay.addWidget(self.state)

    def set_running(self, running: bool):
        if running:
            self.dot.setStyleSheet(f"color:{C_GREEN};")
            self.state.setText("运行中")
            self.state.setStyleSheet(f"color:{C_GREEN};font-size:12px;font-weight:600;")
        else:
            self.dot.setStyleSheet(f"color:{C_RED};")
            self.state.setText("已停止")
            self.state.setStyleSheet(f"color:{C_RED};font-size:12px;")


class Launcher(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("帮帮农智慧农业平台 · 控制台")
        self.resize(760, 620)
        self.setMinimumSize(680, 560)
        # 便携版 Python 的 Qt 不会自动继承系统中文字体，
        # 不显式指定时中文会渲染成方块，这里统一指定并给出回退链。
        self.setFont(QFont("Microsoft YaHei UI", 9))
        self.setStyleSheet(
            f"QMainWindow{{background:{C_BG};}}"
            f"QWidget{{font-family:'Microsoft YaHei UI','Microsoft YaHei','SimHei',sans-serif;}}"
        )
        if ICON.exists():
            self.setWindowIcon(QIcon(str(ICON)))

        root = QWidget()
        self.setCentralWidget(root)
        v = QVBoxLayout(root)
        v.setContentsMargins(22, 18, 22, 16)
        v.setSpacing(14)

        # ---------- 标题 ----------
        head = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(3)
        h1 = QLabel("帮帮农智慧农业平台")
        h1.setStyleSheet(f"color:{C_TEXT};font-size:21px;font-weight:700;")
        h2 = QLabel("作物生长状态与病虫害智能诊断系统   ·   v1.0.0")
        h2.setStyleSheet(f"color:{C_DIM};font-size:12px;")
        title_col.addWidget(h1)
        title_col.addWidget(h2)
        head.addLayout(title_col, 1)

        self.badge = QLabel("未启动")
        self.badge.setStyleSheet(
            f"color:{C_AMBER};border:1px solid {C_AMBER};border-radius:11px;"
            f"padding:4px 12px;font-size:12px;"
        )
        head.addWidget(self.badge, 0, Qt.AlignTop)
        v.addLayout(head)

        # ---------- 状态卡片 ----------
        self.cards = {}
        for key, name, port, desc in SERVICES:
            card = StatusCard(name, port, desc)
            self.cards[key] = card
            v.addWidget(card)

        # ---------- 按钮 ----------
        btns = QHBoxLayout()
        btns.setSpacing(10)
        self.btn_start = self._btn("一键启动", C_ACCENT, self.on_start, primary=True)
        self.btn_stop = self._btn("停止服务", "#9aa4af", self.on_stop)
        self.btn_open = self._btn("进入系统", "#388bfd", self.on_open)
        self.btn_log = self._btn("打开日志", "#9aa4af", self.on_logs)
        btns.addWidget(self.btn_start)
        btns.addWidget(self.btn_stop)
        btns.addSpacing(12)
        btns.addWidget(self.btn_open, 1)
        btns.addWidget(self.btn_log)
        v.addLayout(btns)

        # ---------- 日志 ----------
        cap = QLabel("运行日志（自动滚动）")
        cap.setStyleSheet(f"color:{C_DIM};font-size:12px;")
        v.addWidget(cap)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setStyleSheet(
            f"background:#0b1218;color:#9fb3c8;border:1px solid {C_LINE};"
            f"border-radius:8px;font-family:Consolas,'Microsoft YaHei UI';font-size:11px;"
        )
        v.addWidget(self.log, 1)

        # ---------- 底部提示 ----------
        tip = QLabel("提示：首次启动约 30 秒（含模型预热）；关闭本窗口不会停止服务，请用「停止服务」按钮。")
        tip.setStyleSheet(f"color:{C_DIM};font-size:11px;")
        v.addWidget(tip)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(1500)
        self.refresh()

        self.append_log("控制台已就绪。点击「一键启动」拉起全部服务。")
        self.append_log(f"安装目录：{ROOT}")

    # ---------------- 组件工具 ----------------
    def _btn(self, text, color, slot, primary=False):
        b = QPushButton(text)
        b.setCursor(Qt.PointingHandCursor)
        b.setFixedHeight(38 if primary else 34)
        weight = 600 if primary else 400
        bg = color if primary else "transparent"
        fg = "#0b1218" if primary else C_TEXT
        b.setStyleSheet(
            f"QPushButton{{background:{bg};color:{fg};border:1px solid {color};"
            f"border-radius:7px;padding:0 18px;font-size:13px;font-weight:{weight};}}"
            f"QPushButton:hover{{opacity:0.85;}}"
            f"QPushButton:disabled{{background:#26323e;color:{C_DIM};border-color:{C_LINE};}}"
        )
        b.clicked.connect(slot)
        return b

    def append_log(self, text):
        self.log.appendPlainText(text)
        sb = self.log.verticalScrollBar()
        sb.setValue(sb.maximum())

    def tail_logs(self, lines=14):
        """把最近日志拼出来显示，让用户不用开文件夹也能看到进展。"""
        out = []
        for name in ("vision.log", "backend-console.log", "mysql-console.log"):
            p = LOGS / name
            if not p.exists():
                continue
            try:
                with open(p, "r", encoding="utf-8", errors="replace") as f:
                    tail = f.readlines()[-lines:]
                for ln in tail:
                    ln = ln.rstrip()
                    if ln:
                        out.append(f"[{name[:-4]}] {ln}")
            except OSError:
                pass
        return out

    # ---------------- 状态刷新 ----------------
    def refresh(self):
        states = {k: port_open(p) for k, _, p, _ in SERVICES}
        for k, ok in states.items():
            self.cards[k].set_running(ok)

        up = sum(states.values())
        if up == 3:
            self.badge.setText("全部运行")
            self.badge.setStyleSheet(
                f"color:{C_GREEN};border:1px solid {C_GREEN};border-radius:11px;"
                f"padding:4px 12px;font-size:12px;"
            )
            self.btn_open.setEnabled(True)
        elif up == 0:
            self.badge.setText("未启动")
            self.badge.setStyleSheet(
                f"color:{C_AMBER};border:1px solid {C_AMBER};border-radius:11px;"
                f"padding:4px 12px;font-size:12px;"
            )
            self.btn_open.setEnabled(False)
        else:
            self.badge.setText(f"启动中 {up}/3")
            self.badge.setStyleSheet(
                f"color:{C_AMBER};border:1px solid {C_AMBER};border-radius:11px;"
                f"padding:4px 12px;font-size:12px;"
            )
            self.btn_open.setEnabled(states.get("backend", False))

    # ---------------- 动作 ----------------
    def on_start(self):
        self.append_log("")
        self.append_log("开始启动服务 …")
        LOGS.mkdir(parents=True, exist_ok=True)

        order = [("mysql", "数据库"), ("vision", "诊断引擎"), ("backend", "业务服务")]
        for key, label in order:
            port = next(p for k, _, p, _ in SERVICES if k == key)
            if port_open(port):
                self.append_log(f"  {label} 已在运行，跳过")
                continue
            script = ROOT / "scripts" / f"run_{key}.bat"
            if not script.exists():
                self.append_log(f"  [错误] 找不到启动脚本 {script}")
                continue
            try:
                run_hidden(["cmd", "/c", str(script)])
                self.append_log(f"  已拉起 {label}，等待就绪 …")
            except OSError as e:
                self.append_log(f"  [错误] {label} 启动失败：{e}")

        # 轮询等待，最多 120 秒
        self._wait_left = 120
        self.btn_start.setEnabled(False)
        self._wait_timer = QTimer(self)
        self._wait_timer.timeout.connect(self._poll_ready)
        self._wait_timer.start(1500)

    def _poll_ready(self):
        self._wait_left -= 1
        up = all(port_open(p) for _, _, p, _ in SERVICES)
        self.refresh()
        if up:
            self._wait_timer.stop()
            self.btn_start.setEnabled(True)
            self.append_log("全部服务已就绪，正在打开工作台 …")
            for line in self.tail_logs(8):
                self.append_log("    " + line)
            webbrowser.open(PORTAL)
            return
        if self._wait_left <= 0:
            self._wait_timer.stop()
            self.btn_start.setEnabled(True)
            self.append_log("[超时] 120 秒内未全部就绪，请点「打开日志」排查。")
            for line in self.tail_logs(20):
                self.append_log("    " + line)

    def on_stop(self):
        self.append_log("")
        self.append_log("正在停止全部服务 …")
        ps = (
            "Get-CimInstance Win32_Process -Filter \"Name='java.exe'\" | "
            "Where-Object { $_.CommandLine -like '*backend.jar*' } | "
            "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }; "
            "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
            "Where-Object { $_.CommandLine -like '*run_server.py*' } | "
            "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
        )
        try:
            run_hidden(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps])
            mysqladmin = ROOT / "runtime" / "mariadb" / "bin" / "mysqladmin.exe"
            if mysqladmin.exists():
                run_hidden([str(mysqladmin), "-u", "root", "--host=127.0.0.1", "-P", "3306", "shutdown"])
        except OSError as e:
            self.append_log(f"  [错误] {e}")
        self.append_log("  已发出停止指令，数据会安全落盘。")
        QTimer.singleShot(2500, self.refresh)

    def on_open(self):
        webbrowser.open(PORTAL)
        self.append_log(f"已在浏览器打开 {PORTAL}（账号 admin / 密码 admin123）")

    def on_logs(self):
        target = LOGS if LOGS.exists() else ROOT
        try:
            os.startfile(str(target))  # noqa: S606  Windows 专用
        except OSError as e:
            self.append_log(f"  打开日志目录失败：{e}")

    def closeEvent(self, event):
        # 关闭窗口只退出控制台，不停止服务，避免误伤正在跑的任务
        self.timer.stop()
        super().closeEvent(event)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("帮帮农智慧农业平台控制台")
    if ICON.exists():
        app.setWindowIcon(QIcon(str(ICON)))
    w = Launcher()
    w.show()
    # 首次进入自动尝试启动，用户双击就能用
    QTimer.singleShot(400, w.on_start)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
