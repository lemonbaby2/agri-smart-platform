#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Jetson 模型性能基准：通过 HTTP 对 8 个 ONNX 模型做多轮推理计时。

只读压测：仅调用既有 /api/detect/disease 与 /api/extra/detect，不改服务、不重启。
统计：min / avg / p50 / p95 / max 的客户端往返耗时与服务端 elapsed_ms。
结果落盘：bench_result.json
"""
import json
import time
import uuid
import urllib.request
from pathlib import Path

BASE = "http://192.168.1.123:5000"
OUT = Path(r"D:\workbuddy\2026-12-09-21-22-25\bench_result.json")
SAMPLES = {
    "A-01.jpg": Path(r"D:\workbuddy\2026-12-09-21-22-25\agri_samples\A-01.jpg"),
    "B-03.jpg": Path(r"D:\workbuddy\2026-12-09-21-22-25\agri_samples\B-03.jpg"),
    "tomato-reference.jpg": Path(r"D:\workbuddy\2026-12-09-21-22-25\agri_samples\tomato-reference.jpg"),
}
ROUNDS = 6  # 每模型热启动轮数；首轮作为冷启动单独记录


def multipart(fields, file_field, file_path):
    boundary = "----bench" + uuid.uuid4().hex
    body = bytearray()
    for k, v in fields.items():
        body += f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode()
    body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{file_field}\"; "
             f"filename=\"{file_path.name}\"\r\nContent-Type: image/jpeg\r\n\r\n").encode()
    body += file_path.read_bytes()
    body += f"\r\n--{boundary}--\r\n".encode()
    return bytes(body), f"multipart/form-data; boundary={boundary}"


def post(path, fields, img_path, timeout=120):
    data, ctype = multipart(fields, "file", img_path)
    req = urllib.request.Request(BASE + path, data=data, headers={"Content-Type": ctype})
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    dt = (time.perf_counter() - t0) * 1000
    return dt, json.loads(raw.decode("utf-8"))


def stats(xs):
    xs = sorted(xs)
    if not xs:
        return {}
    def pct(p):
        idx = min(len(xs) - 1, int(round((len(xs) - 1) * p)))
        return round(xs[idx], 1)
    return {
        "min": round(xs[0], 1),
        "avg": round(sum(xs) / len(xs), 1),
        "p50": pct(0.50),
        "p95": pct(0.95),
        "max": round(xs[-1], 1),
    }


def run_core(crop, img):
    path = "/api/detect/disease"
    cold_dt, cold_resp = post(path, {"crop_type": crop}, img)
    srv = []
    for _ in range(ROUNDS):
        dt, resp = post(path, {"crop_type": crop}, img)
        if resp.get("code") == "200":
            srv.append(float(resp["data"].get("elapsed_ms", 0)))
    return {
        "model": crop, "endpoint": path, "image": img.name,
        "cold_ms": round(cold_dt, 1),
        "client_ms": stats([cold_dt] + [0] * 0),  # 占位，下面覆盖
        "server_elapsed_ms": stats(srv),
        "rounds": ROUNDS,
    }


def run_core_full(crop, img):
    path = "/api/detect/disease"
    client, srv = [], []
    cold_dt = None
    for i in range(ROUNDS + 1):
        dt, resp = post(path, {"crop_type": crop}, img)
        if i == 0:
            cold_dt = dt
        if resp.get("code") == "200" and i > 0:
            client.append(dt)
            srv.append(float(resp["data"].get("elapsed_ms", 0)))
    return {
        "model": crop, "endpoint": path, "image": img.name,
        "cold_ms": round(cold_dt, 1),
        "client_ms": stats(client),
        "server_elapsed_ms": stats(srv),
        "rounds": ROUNDS,
    }


def run_extra(model, img):
    path = "/api/extra/detect"
    client = []
    cold_dt = None
    for i in range(ROUNDS + 1):
        dt, resp = post(path, {"model": model}, img)
        if i == 0:
            cold_dt = dt
        if resp.get("code") == "200" and i > 0:
            client.append(dt)
    return {
        "model": model, "endpoint": path, "image": img.name,
        "cold_ms": round(cold_dt, 1),
        "client_ms": stats(client),
        "rounds": ROUNDS,
    }


def main():
    print("[bench] 开始 Jetson 模型性能基准", flush=True)
    result = {"target": BASE, "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"), "rounds": ROUNDS}
    core = []
    # 每类作物用最具代表性的图；无专属图时统一用 A-01
    crop_img = {
        "tomato": SAMPLES["tomato-reference.jpg"],
        "corn": SAMPLES["A-01.jpg"],
        "rice": SAMPLES["B-03.jpg"],
        "strawberry": SAMPLES["A-01.jpg"],
    }
    for crop, img in crop_img.items():
        try:
            r = run_core_full(crop, img)
            core.append(r)
            print(f"  [core] {crop:12s} cold={r['cold_ms']:7.1f}ms  "
                  f"avg(client)={r['client_ms'].get('avg')}ms  "
                  f"avg(server)={r['server_elapsed_ms'].get('avg')}ms", flush=True)
        except Exception as e:
            core.append({"model": crop, "error": f"{type(e).__name__}: {e}"})
            print(f"  [core] {crop} ERROR {e}", flush=True)
    result["core_models"] = core

    extra = []
    extra_models = ["StrawDet-YOLO.onnx", "sugarcane_yolov8.onnx", "tomato10_best.onnx"]
    for model in extra_models:
        try:
            r = run_extra(model, SAMPLES["A-01.jpg"])
            extra.append(r)
            print(f"  [extra] {model:26s} cold={r['cold_ms']:8.1f}ms  "
                  f"avg(client)={r['client_ms'].get('avg')}ms", flush=True)
        except Exception as e:
            extra.append({"model": model, "error": f"{type(e).__name__}: {e}"})
            print(f"  [extra] {model} ERROR {e}", flush=True)
    result["extra_models"] = extra

    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[bench] 结果已写入 {OUT}", flush=True)


if __name__ == "__main__":
    main()
