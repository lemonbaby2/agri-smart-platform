# -*- coding: utf-8 -*-
"""本地预览云端 webapp：把 /app/* 映射到 cloud/webapp/*，用于不发布就验证页面。

用法： python preview_webapp.py [端口]
然后浏览器打开 http://127.0.0.1:4173/app/#/satellite-live
"""
import os
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WEBAPP = ROOT / "cloud" / "webapp"


class Handler(SimpleHTTPRequestHandler):
    def translate_path(self, path):
        # 去掉 /app 前缀，其余交给父类按目录解析
        clean = path.split("?", 1)[0].split("#", 1)[0]
        if clean.startswith("/app"):
            clean = clean[4:] or "/"
        return str(WEBAPP / clean.lstrip("/").replace("/", os.sep))

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 4173
    os.chdir(WEBAPP)
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print("serving %s at http://127.0.0.1:%d/app/" % (WEBAPP, port), flush=True)
    srv.serve_forever()
