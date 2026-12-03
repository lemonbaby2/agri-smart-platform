# -*- coding: utf-8 -*-
"""第二条公网入口（Tailscale Funnel）的生产级启动器。

为什么不用 `python app.py`：
    Flask 自带的 werkzeug 开发服务器在高并发（一个地图页一次要拉 10+ 张瓦片）
    下容易被 Funnel 的反代拖住，实测出现过"瓦片一直 pending、页面样点空"。
    waitress 是纯 Python 的多线程 WSGI 服务器，Windows 上无需编译，8 线程足够。

用法：
    python cloud/serve_funnel.py            # 默认 18080
    PORT=9000 python cloud/serve_funnel.py
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import app as A  # noqa: E402  cloud/app.py 里的 Flask app

try:
    from waitress import serve
except ImportError:
    print("waitress 未安装，回退到 Flask 开发服务器（pip install waitress）")
    A.app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "18080")), threaded=True)
    raise SystemExit(0)

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "18080"))
    print("[funnel] waitress serving on 0.0.0.0:%d (threads=8)" % port, flush=True)
    serve(A.app, host="0.0.0.0", port=port, threads=8, channel_timeout=60,
          ident="agri-funnel")
