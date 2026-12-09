#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""农业现场网关（Jetson）
========================
把已存在的边缘服务统一成一个给网站/App 调用的入口：
  GET  /health                 服务健康（含摄像头在线状态，绝不伪造画面）
  GET  /video                  MJPEG 视频流（来自 /dev/video0；无设备返回 503）
  GET  /snapshot                单帧 JPEG
  POST /voice/chat              上传音频 -> SenseVoice ASR -> 农业应答 -> Piper TTS
  POST /voice/chat/text         纯文本 -> 农业应答 -> Piper TTS
  GET  /models                  已部署的农业模型清单

设计原则：没有真实设备时明确报错，不生成假视频/假识别结果。
"""
import io
import json
import os
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import urllib.parse
import uuid
from pathlib import Path

import cv2
import numpy as np
from flask import Flask, Response, jsonify, request

BASE = Path(__file__).resolve().parent
ASR_URL = "http://127.0.0.1:7863"
TTS_URL = "http://127.0.0.1:8891"
VLM_URL = "http://127.0.0.1:18085"
VIDEO_DEV = os.environ.get("AGRI_VIDEO_DEV", "/dev/video0")
UPLOAD_DIR = BASE / "voice_uploads"
UPLOAD_DIR.mkdir(exist_ok=True)

app = Flask(__name__)
app.config["JSON_AS_ASCII"] = False

_camera_lock = threading.Lock()
_camera = None
_camera_fail = None


def ok(data, msg="ok"):
    return jsonify({"code": "200", "msg": msg, "data": data})


def err(msg, code="500"):
    return jsonify({"code": code, "msg": msg, "data": None}), 200


# ------------------------------------------------------------------ 摄像头
def get_camera():
    """返回真实摄像头；没有设备时抛异常，不允许回退到假画面。"""
    global _camera, _camera_fail
    with _camera_lock:
        if _camera is not None:
            return _camera
        if not Path(VIDEO_DEV).exists():
            raise RuntimeError(f"摄像头未连接：{VIDEO_DEV} 不存在（请检查影石 Link 2C 是否插到 USB-A/USB3 口）")
        cap = cv2.VideoCapture(VIDEO_DEV, cv2.CAP_V4L2)
        if not cap.isOpened():
            cap.release()
            raise RuntimeError(f"摄像头无法打开：{VIDEO_DEV}（UVC 枚举失败或设备被占用）")
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        cap.set(cv2.CAP_PROP_FPS, 30)
        _camera = cap
        _camera_fail = None
        return cap


def camera_status():
    if _camera is not None and _camera.isOpened():
        return {"online": True, "device": VIDEO_DEV}
    dev = Path(VIDEO_DEV)
    if not dev.exists():
        return {"online": False, "device": VIDEO_DEV,
                "reason": "设备节点不存在——摄像头未接入或未供电"}
    cap = cv2.VideoCapture(VIDEO_DEV, cv2.CAP_V4L2)
    opened = cap.isOpened()
    cap.release()
    return {"online": bool(opened), "device": VIDEO_DEV,
            "reason": "" if opened else "设备存在但 UVC 枚举/打开失败"}


def read_frame():
    cap = get_camera()
    okf, frame = cap.read()
    if not okf or frame is None:
        # 设备掉线：释放句柄，下次重新枚举，绝不返回上一帧冒充实时
        with _camera_lock:
            global _camera
            try:
                cap.release()
            finally:
                _camera = None
        raise RuntimeError("摄像头读取失败，设备可能已断开")
    return frame


def jpeg_bytes(frame):
    okj, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
    if not okj:
        raise RuntimeError("JPEG 编码失败")
    return buf.tobytes()


@app.route("/health")
def health():
    services = {}
    for name, url in (("asr", ASR_URL + "/health"), ("tts", TTS_URL + "/health"),
                      ("vlm", VLM_URL + "/health"), ("diagnosis", "http://127.0.0.1:5000/api/health")):
        try:
            with urllib.request.urlopen(url, timeout=3) as r:
                services[name] = r.status == 200
        except Exception:
            services[name] = False
    return ok({"service": "agri-live", "camera": camera_status(), "services": services})


@app.route("/video")
def video():
    try:
        # 先确认能读到真实帧，再开始推流
        read_frame()
    except Exception as e:
        return Response("CAMERA_UNAVAILABLE: " + str(e), status=503, mimetype="text/plain")

    def gen():
        last = 0.0
        while True:
            try:
                frame = read_frame()
                data = jpeg_bytes(frame)
            except Exception:
                break
            now = time.time()
            if now - last < 1.0 / 20:  # 限流 20fps，避免占满 CPU
                time.sleep(0.01)
                continue
            last = now
            yield (b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + data + b"\r\n")

    return Response(gen(), mimetype="multipart/x-mixed-replace; boundary=frame")


@app.route("/snapshot")
def snapshot():
    try:
        data = jpeg_bytes(read_frame())
        return Response(data, mimetype="image/jpeg")
    except Exception as e:
        return Response("CAMERA_UNAVAILABLE: " + str(e), status=503, mimetype="text/plain")


# ------------------------------------------------------------------ 语音对话
AGRI_INTENTS = [
    (("浇水", "缺水", "灌溉", "干旱", "水"), "灌溉建议：先取叶片与土壤照片做诊断。若叶色整体发黄、老叶先黄多为缺氮；叶缘焦枯多为缺钾。浇水前先确认土壤湿度，避免积水诱发根腐。"),
    (("虫", "红蜘蛛", "蚜虫", "白粉虱", "害虫"), "虫害处置：先用「病虫害识别」上传叶片特写确认虫种。红蜘蛛可用联苯肼酯/乙螨唑轮换；蚜虫可用吡虫啉。注意安全间隔期与轮换用药。"),
    (("病", "疫病", "霜霉", "白粉", "炭疽", "锈病"), "病害处置：请上传病叶特写，系统会给出发病类别、严重度和药剂方案。同一药剂连续使用不超过 2 次，避免抗药性。"),
    (("温度", "湿度", "大棚", "通风"), "环境建议：大棚白天 25~30℃、夜间 15~18℃较适宜，相对湿度 60~75%。高于 85% 需及时通风降湿，否则病害风险显著上升。"),
    (("价格", "市场", "销售", "收购"), "行情说明：本项目暂未接入实时市场价格接口。请到「市场中心」查看已录入的行情数据。"),
    (("你好", "你是谁", "帮助", "能做什么"), "我是帮帮农现场助手，可以帮你做病虫害识别、缺素诊断、灌溉与用药建议，并查看现场实时画面。请直接说出你的问题。"),
]


def agri_reply(text):
    t = str(text or "").strip()
    if not t:
        return "没有听清，请再说一遍。"
    for keywords, reply in AGRI_INTENTS:
        if any(k in t for k in keywords):
            return reply
    return f"我记录了你的问题：「{t}」。建议先上传一张作物叶片特写，我会给出识别结果和处置方案；也可以问我浇水、虫害、病害、温湿度管理。"


def http_json(url, payload, timeout=60):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def asr_transcribe(wav_path):
    # SenseVoice 服务接受服务器侧文件路径
    result = http_json(ASR_URL + "/transcribe", {"path": str(wav_path)}, timeout=90)
    return result.get("text", "")


def tts_synthesize(text):
    data = json.dumps({"text": text}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(TTS_URL + "/tts", data=data,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return r.read()


@app.route("/voice/chat", methods=["POST"])
def voice_chat():
    try:
        if "file" not in request.files:
            return err("缺少 file 音频参数", "400")
        f = request.files["file"]
        name = uuid.uuid4().hex + ".wav"
        path = UPLOAD_DIR / name
        f.save(str(path))
        try:
            text = asr_transcribe(path)
            reply = agri_reply(text)
            wav = tts_synthesize(reply)
        finally:
            try:
                path.unlink()
            except OSError:
                pass
        return Response(wav, mimetype="audio/wav", headers={
            "X-ASR-Text": urllib.parse.quote(text),
            "X-Reply-Text": urllib.parse.quote(reply)})
    except Exception as e:
        traceback.print_exc()
        return err(f"语音对话失败：{type(e).__name__}: {e}")


@app.route("/voice/chat/text", methods=["POST"])
def voice_chat_text():
    try:
        text = request.get_json(silent=True) or {}
        reply = agri_reply(text.get("text", ""))
        wav = tts_synthesize(reply)
        return Response(wav, mimetype="audio/wav", headers={
            "X-Reply-Text": urllib.parse.quote(reply)})
    except Exception as e:
        traceback.print_exc()
        return err(f"语音合成失败：{type(e).__name__}: {e}")


@app.route("/models")
def models():
    d = Path("/home/nvidia/agri-models")
    files = []
    if d.exists():
        for p in sorted(d.iterdir()):
            if p.suffix.lower() in (".onnx", ".pt"):
                files.append({"name": p.name, "size": p.stat().st_size})
    return ok({"extra_models": files, "builtin_models": [
        "tomato_best.onnx", "corn_best.onnx", "rice_best.onnx",
        "strawberry_best.onnx", "ripeness_best.onnx"]})


if __name__ == "__main__":
    print("[agri-live] Jetson live gateway on :18777", flush=True)
    app.run(host="0.0.0.0", port=18777, threaded=True, debug=False)
