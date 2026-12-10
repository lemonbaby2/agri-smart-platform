#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Jetson 语音/VLM 服务延迟基准：TTS 文本转语音、VLM 健康检查、现场网关语音对话。

只读压测。结果落盘：bench_voice.json
"""
import json
import time
import urllib.request
from pathlib import Path

OUT = Path(r"D:\workbuddy\2026-12-09-21-22-25\bench_voice.json")
LIVE = "http://192.168.1.123:18777"
TTS = "http://192.168.1.123:8891"
VLM = "http://192.168.1.123:18085"
ASR = "http://192.168.1.123:7863"


def timed_get(url, timeout=60):
    t0 = time.perf_counter()
    with urllib.request.urlopen(url, timeout=timeout) as r:
        raw = r.read()
    return (time.perf_counter() - t0) * 1000, raw


def post_json(url, payload, timeout=120):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            hdr = dict(r.headers)
        return (time.perf_counter() - t0) * 1000, len(raw), hdr
    except Exception as e:
        return (time.perf_counter() - t0) * 1000, 0, {"error": f"{type(e).__name__}: {e}"}


def main():
    print("[bench-voice] 开始语音/VLM 延迟基准", flush=True)
    result = {"timestamp": time.strftime("%Y-%m-%d %H:%M:%S")}

    # 健康检查延迟
    health = {}
    for name, url in [("asr", ASR + "/health"), ("tts", TTS + "/health"),
                      ("vlm", VLM + "/health"), ("live", LIVE + "/health")]:
        try:
            dt, raw = timed_get(url)
            health[name] = {"ms": round(dt, 1), "bytes": len(raw)}
            print(f"  health {name:6s} {dt:7.1f}ms", flush=True)
        except Exception as e:
            health[name] = {"error": f"{type(e).__name__}: {e}"}
    result["health"] = health

    # 现场网关语音对话（文本->TTS），两种问句
    chat = []
    for q in ["我的番茄叶子上有虫害怎么办", "玉米叶片发黄缺什么肥"]:
        try:
            dt, size, hdr = post_json(LIVE + "/voice/chat/text", {"text": q})
            row = {"question": q, "ms": round(dt, 1), "wav_bytes": size,
                   "reply": hdr.get("X-Reply-Text", "")}
            chat.append(row)
            print(f"  chat {dt:8.1f}ms wav={size}B", flush=True)
        except Exception as e:
            chat.append({"question": q, "error": f"{type(e).__name__}: {e}"})
    result["voice_chat"] = chat

    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[bench-voice] 结果已写入 {OUT}", flush=True)


if __name__ == "__main__":
    main()
