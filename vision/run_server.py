# encoding: utf-8
"""
视觉诊断服务启动入口（生产用 waitress）。

为什么不直接用 `python diagnosis_service.py`：
  那条路径跑的是 Flask 自带开发服务器，单进程、无并发保护，
  只适合调试。安装包内一律用 waitress（纯 Python 的 WSGI 服务器，
  多线程、无额外依赖），保证多人同时上传图片时不会排队卡死。

用法（由 start 脚本调用）：
  runtime\\python\\python.exe app\\vision\\run_server.py
"""
import os
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))

os.environ.setdefault("VISION_BACKEND", "onnx")
os.environ.setdefault("VISION_DEVICE", "cpu")

from diagnosis_service import DEVICE, KB_PATH, app, load_kb, warmup  # noqa: E402

PORT = int(os.environ.get("VISION_PORT", "5000"))


def main():
    print(f"[crop-diagnosis] 知识库 {KB_PATH}", flush=True)
    print(f"[crop-diagnosis] 服务端口 {PORT}", flush=True)
    load_kb()
    if os.environ.get("VISION_WARMUP", "1") == "1":
        warmup()

    try:
        from waitress import serve
    except ImportError:
        print("[crop-diagnosis] 未安装 waitress，回退到 Flask 开发服务器", flush=True)
        app.run(host="0.0.0.0", port=PORT, debug=False, threaded=True)
        return

    print(f"[crop-diagnosis] waitress 已就绪，监听 0.0.0.0:{PORT}", flush=True)
    serve(
        app,
        host="0.0.0.0",
        port=PORT,
        threads=4,
        channel_timeout=180,     # 单张图推理 + 上传，留足时间
        connection_limit=100,
        ident="crop-diagnosis",
    )


if __name__ == "__main__":
    main()
