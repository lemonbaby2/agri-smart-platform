# -*- coding: utf-8 -*-
"""临时直连代理中继：监听 127.0.0.1:7890，把请求直连转发出去。

背景：WorkBuddy 宿主进程的环境变量里 HTTP_PROXY/HTTPS_PROXY 写着 127.0.0.1:7890，
但 Clash 已经退出，端口没人监听 → 发布工具报 ECONNREFUSED 127.0.0.1:7890。
本机实测 workbuddy.cn / *.app.workbuddy.host 直连可达，因此起一个不翻墙的
HTTP 代理顶上这个端口，让发布流程恢复。用完即关。

用法：python local_direct_proxy.py [port]
"""
import select
import socket
import sys
import threading
from urllib.parse import urlparse

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 7890


def pipe(a, b):
    try:
        while True:
            r, _, _ = select.select([a, b], [], [], 120)
            if not r:
                break
            for s in r:
                data = s.recv(65536)
                if not data:
                    return
                (b if s is a else a).sendall(data)
    except Exception:
        pass
    finally:
        for s in (a, b):
            try:
                s.close()
            except Exception:
                pass


def handle(client):
    try:
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = client.recv(4096)
            if not chunk:
                return
            buf += chunk
            if len(buf) > 65536:
                return

        head = buf.split(b"\r\n\r\n", 1)
        request_line = head[0].split(b"\r\n")[0].decode("latin-1")
        parts = request_line.split()
        if len(parts) < 2:
            return
        method, target = parts[0], parts[1]

        if method.upper() == "CONNECT":
            host, _, port = target.rpartition(":")
            upstream = socket.create_connection((host, int(port)), timeout=20)
            client.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            pipe(client, upstream)
            return

        u = urlparse(target)
        if not u.hostname:
            return
        upstream = socket.create_connection((u.hostname, u.port or 80), timeout=20)
        path = (u.path or "/") + (("?" + u.query) if u.query else "")
        lines = head[0].split(b"\r\n")
        new_head = [f"{method} {path} HTTP/1.1".encode()] + lines[1:]
        upstream.sendall(b"\r\n".join(new_head) + b"\r\n\r\n")
        if len(head) > 1 and head[1]:
            upstream.sendall(head[1])
        pipe(client, upstream)
    except Exception:
        try:
            client.close()
        except Exception:
            pass


def main():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        srv.bind(("127.0.0.1", PORT))
    except OSError as e:
        print(f"[relay] 端口 {PORT} 绑定失败: {e}", flush=True)
        return
    srv.listen(128)
    print(f"[relay] 直连中继已监听 127.0.0.1:{PORT}", flush=True)
    while True:
        try:
            conn, _ = srv.accept()
            threading.Thread(target=handle, args=(conn,), daemon=True).start()
        except KeyboardInterrupt:
            break


if __name__ == "__main__":
    main()
