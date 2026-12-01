# -*- coding: utf-8 -*-
"""最小可用 HTTP CONNECT 代理，仅用于本地工具链直连上网。

背景：本机 Clash 实际未监听 7890，而部分客户端（含内置发布工具）读死
HTTP_PROXY=http://127.0.0.1:7890，导致 ECONNREFUSED 而无法发布。
这里在 7890 上起一个纯直连的隧道代理：CONNECT 直接建 TCP，不经过任何上游。
仅监听 127.0.0.1，用完可随时关掉。
"""
import socket
import threading

LISTEN = ("127.0.0.1", 7890)
BUF = 65536


class Countdown:
    """两个方向都收完之后再真正关闭套接字。"""

    def __init__(self, n=2):
        self.lock = threading.Lock()
        self.left = n

    def decrement_and_should_close(self):
        with self.lock:
            self.left -= 1
            return self.left <= 0


def pipe(src, dst, done):
    """单向转发。收尾只做半关闭（SHUT_WR），避免把另一方向还在路上的数据丢掉，
    这是 TLS/大上传经隧道时出现 'unexpected eof while reading' 的常见原因。"""
    try:
        while True:
            data = src.recv(BUF)
            if not data:
                break
            dst.sendall(data)
    except OSError:
        pass
    finally:
        try:
            dst.shutdown(socket.SHUT_WR)
        except OSError:
            pass
        if done.decrement_and_should_close():
            for s in (src, dst):
                try:
                    s.close()
                except OSError:
                    pass


def handle(conn):
    try:
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = conn.recv(BUF)
            if not chunk:
                return
            head += chunk
            if len(head) > 65536:
                return
        line = head.split(b"\r\n", 1)[0].decode("latin-1")
        parts = line.split()
        if len(parts) < 2:
            return
        method, target = parts[0].upper(), parts[1]
        if method != "CONNECT":
            # 普通 HTTP 代理请求：按绝对 URI 取主机名直接转发
            if not target.startswith("http://"):
                conn.sendall(b"HTTP/1.1 400 Bad Request\r\n\r\n")
                return
            rest = target[7:]
            host_port = rest.split("/", 1)[0]
            path = "/" + rest.split("/", 1)[1] if "/" in rest else "/"
            host, _, port = host_port.partition(":")
            upstream = socket.create_connection((host, int(port or 80)), timeout=20)
            headers = head.split(b"\r\n")
            newhead = [f"{parts[0]} {path} {parts[2] if len(parts) > 2 else 'HTTP/1.1'}".encode()]
            newhead += [h for h in headers[1:] if h]
            upstream.sendall(b"\r\n".join(newhead) + b"\r\n\r\n")
        else:
            host, _, port = target.partition(":")
            upstream = socket.create_connection((host, int(port or 443)), timeout=20)
            # 建立后必须解除超时：keep-alive 的隧道常空闲超过 20 秒，
            # 带着 settimeout(20) 的套接字会让 recv 抛 timeout 而误关连接（Proxy CONNECT aborted）。
            upstream.settimeout(None)
            conn.settimeout(None)
            conn.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
        done = Countdown(2)
        threading.Thread(target=pipe, args=(conn, upstream, done), daemon=True).start()
        threading.Thread(target=pipe, args=(upstream, conn, done), daemon=True).start()
    except Exception:
        try:
            conn.close()
        except OSError:
            pass


def main():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(LISTEN)
    srv.listen(64)
    print(f"[relay] listening {LISTEN[0]}:{LISTEN[1]} direct-connect", flush=True)
    while True:
        conn, _ = srv.accept()
        threading.Thread(target=handle, args=(conn,), daemon=True).start()


if __name__ == "__main__":
    main()
