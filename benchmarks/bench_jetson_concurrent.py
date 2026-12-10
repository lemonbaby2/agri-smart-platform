#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Jetson 并发压力测试：模拟多路同时推理，观察延迟劣化与错误率。

只读压测：仅并发调用既有接口，不改服务 config、不重启进程。
并发梯度：1 / 2 / 4 / 8 路，每路对 corn（核心）+ StrawDet（扩展）各发 N 次。
结果落盘：bench_concurrent.json
"""
import json
import time
import uuid
import threading
import urllib.request
from pathlib import Path

BASE = "http://192.168.1.123:5000"
OUT = Path(r"D:\workbuddy\2026-12-09-21-22-25\bench_concurrent.json")
IMG = Path(r"D:\workbuddy\2026-12-09-21-22-25\agri_samples\A-01.jpg")
LEVELS = [1, 2, 4, 8]
PER_WORKER = 5


def multipart(fields, img):
    boundary = "----bench" + uuid.uuid4().hex
    body = bytearray()
    for k, v in fields.items():
        body += f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode()
    body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; "
             f"filename=\"{img.name}\"\r\nContent-Type: image/jpeg\r\n\r\n").encode()
    body += img.read_bytes()
    body += f"\r\n--{boundary}--\r\n".encode()
    return bytes(body), f"multipart/form-data; boundary={boundary}"


def post(path, fields):
    data, ctype = multipart(fields, IMG)
    req = urllib.request.Request(BASE + path, data=data, headers={"Content-Type": ctype})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            raw = r.read()
        dt = (time.perf_counter() - t0) * 1000
        return dt, json.loads(raw.decode("utf-8")).get("code")
    except Exception as e:
        return (time.perf_counter() - t0) * 1000, f"ERR:{type(e).__name__}"


def run_level(path, fields, level, n):
    results = []
    lock = threading.Lock()
    barrier = threading.Barrier(level)

    def worker():
        barrier.wait()
        for _ in range(n):
            dt, code = post(path, fields)
            with lock:
                results.append((dt, code))

    threads = [threading.Thread(target=worker) for _ in range(level)]
    t0 = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    wall = (time.perf_counter() - t0) * 1000
    dts = sorted(d[0] for d in results)
    errs = sum(1 for d in results if d[1] != "200")
    def pct(p):
        return round(dts[min(len(dts) - 1, int(round((len(dts) - 1) * p)))], 1)
    return {
        "concurrency": level,
        "requests": len(results),
        "errors": errs,
        "wall_ms": round(wall, 1),
        "throughput_rps": round(len(results) / (wall / 1000), 2),
        "avg_ms": round(sum(dts) / len(dts), 1),
        "p50_ms": pct(0.5),
        "p95_ms": pct(0.95),
        "max_ms": round(dts[-1], 1),
    }


def main():
    print("[bench-concurrent] 开始并发压力测试", flush=True)
    result = {"target": BASE, "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
              "per_worker": PER_WORKER, "levels": LEVELS}
    for name, path, fields in [
        ("core:corn", "/api/detect/disease", {"crop_type": "corn"}),
        ("extra:StrawDet", "/api/extra/detect", {"model": "StrawDet-YOLO.onnx"}),
    ]:
        rows = []
        for level in LEVELS:
            r = run_level(path, fields, level, PER_WORKER)
            rows.append(r)
            print(f"  {name:20s} conc={level} rps={r['throughput_rps']:6.2f} "
                  f"avg={r['avg_ms']:7.1f}ms p95={r['p95_ms']:7.1f}ms err={r['errors']}", flush=True)
        result[name] = rows
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[bench-concurrent] 结果已写入 {OUT}", flush=True)


if __name__ == "__main__":
    main()
