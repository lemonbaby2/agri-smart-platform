#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""农业现场网关（Jetson）
========================
把已存在的边缘服务统一成一个给网站/App 调用的入口：
  GET  /health                 服务健康（含摄像头在线状态，绝不伪造画面）
  GET  /video                  MJPEG 视频流（来自 /dev/video0；无设备返回 503）
  GET  /video_fast             FFmpeg 转码轻量 MJPEG（480p@10fps，手机/Tailscale 用）
  GET  /snapshot                单帧 JPEG
  POST /voice/chat              上传音频 -> SenseVoice ASR -> 农业应答 -> Piper TTS
  POST /voice/chat/text         纯文本 -> 农业应答 -> Piper TTS
  GET  /models                  已部署的农业模型清单
  ALL  /vprint/*                反向代理到声纹服务（18780），公网经 443 可达

设计原则：没有真实设备时明确报错，不生成假视频/假识别结果。
"""
import io
import json
import os
import select
import subprocess
import sys
import tempfile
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
SPEAKER_DEV = os.environ.get("AGRI_SPEAKER_DEVICE", "default")
SPEAKER_ENABLE = os.environ.get("AGRI_SPEAKER_ENABLE", "1").lower() not in ("0", "false", "off")
VIDEO_DEV = os.environ.get("AGRI_VIDEO_DEV", "/dev/video0")
UPLOAD_DIR = BASE / "voice_uploads"
UPLOAD_DIR.mkdir(exist_ok=True)

app = Flask(__name__)
app.config["JSON_AS_ASCII"] = False


@app.after_request
def _cors_headers(resp):
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization, Range"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    resp.headers["Access-Control-Expose-Headers"] = "x-asr-text, x-reply-text, Content-Disposition"
    return resp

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
        # 带宽是延迟主因：720p YUYV@30fps 需约 55MB/s，正好顶满 USB2 的 480Mbps，
        # 一有抖动就积压帧。改走 MJPG 压缩传输降到 5~10MB/s，解码也比 YUYV 转换快。
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        cap.set(cv2.CAP_PROP_FPS, 30)
        # 只保留 1 帧缓冲，否则 read() 会拿到队列里的陈旧帧，画面滞后上百毫秒
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        # 让 V4L2 直接吐 MJPG 原始字节，不做 BGR 转换：
        # /video 可零重编码直通，/snapshot 直接当 JPEG 返回，延迟只受相机出帧限制。
        cap.set(cv2.CAP_PROP_CONVERT_RGB, 0)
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


_frame_lock = threading.Lock()


def read_raw():
    """取一帧原始 MJPG 字节（CONVERT_RGB=0，无解码开销）。

    UVC 设备不支持多线程并发 read，/video 与 /stream_detected 同时在线时必须串行。
    """
    with _frame_lock:
        cap = get_camera()
        okf, buf = cap.read()
    if not okf or buf is None:
        # 设备掉线：释放句柄，下次重新枚举，绝不返回上一帧冒充实时
        with _camera_lock:
            global _camera
            try:
                cap.release()
            finally:
                _camera = None
        raise RuntimeError("摄像头读取失败，设备可能已断开")
    if isinstance(buf, np.ndarray):
        return buf.tobytes()
    return bytes(buf)


def read_frame():
    """解码成 BGR，供 YOLO 推理与生长分析使用。"""
    raw = read_raw()
    img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise RuntimeError("MJPG 帧解码失败")
    return img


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
    return ok({"service": "agri-live", "camera": camera_status(), "services": services,
               "speaker": {"device": SPEAKER_DEV, "enabled": SPEAKER_ENABLE}})


@app.route("/video")
def video():
    try:
        # 先确认能读到真实帧，再开始推流
        read_raw()
    except Exception as e:
        return Response("CAMERA_UNAVAILABLE: " + str(e), status=503, mimetype="text/plain")

    def gen():
        last = 0.0
        while True:
            # 先限速再取帧：保证每次拿到的都是相机最新帧，不把旧帧排进队列积压延迟
            wait = 1.0 / 25 - (time.time() - last)
            if wait > 0:
                time.sleep(wait)
            try:
                raw = read_raw()  # 原始 MJPG 字节本身就是合法 JPEG，直接透传
            except Exception:
                break
            last = time.time()
            yield (b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + raw + b"\r\n")

    resp = Response(gen(), mimetype="multipart/x-mixed-replace; boundary=frame")
    resp.headers["Cache-Control"] = "no-store"
    return resp


# ------------------------------------------------------------------ FFmpeg 低码率快流
# 手机经 Tailscale/公网看 720p 原始 MJPG（约 3 MB/s）会卡：这里用单个常驻 ffmpeg
# 从本机 /video 拉流，缩放为 480p@10fps q=6（约 30~40 KB/s），多客户端共享同一帧。
_fast_cond = threading.Condition()
_fast_state = {"proc": None, "frame": b"", "fid": 0, "refs": 0, "idle_since": 0.0, "cmd": None}
FAST_W, FAST_FPS, FAST_Q = 480, 10, 6


def _fast_reader(proc):
    buf = b""
    try:
        while True:
            r, _, _ = select.select([proc.stdout], [], [], 1.0)
            if r:
                chunk = proc.stdout.read(65536)
                if not chunk:
                    break
                buf += chunk
                while True:
                    s = buf.find(b"\xff\xd8")
                    if s < 0:
                        buf = buf[-1:]
                        break
                    e = buf.find(b"\xff\xd9", s + 2)
                    if e < 0:
                        if s > 0:
                            buf = buf[s:]
                        break
                    frame = buf[s:e + 2]
                    buf = buf[e + 2:]
                    with _fast_cond:
                        _fast_state["frame"] = frame
                        _fast_state["fid"] += 1
                        _fast_cond.notify_all()
            else:
                with _fast_cond:
                    if _fast_state["refs"] <= 0 and _fast_state["idle_since"] and time.time() - _fast_state["idle_since"] > 8:
                        break
                    if proc.poll() is not None:
                        break
    finally:
        try:
            proc.kill()
        except Exception:
            pass
        with _fast_cond:
            if _fast_state["proc"] is proc:
                _fast_state["proc"] = None
                _fast_state["cmd"] = None
            _fast_cond.notify_all()


def _ensure_fast_proc():
    with _fast_cond:
        proc = _fast_state["proc"]
        if proc is not None and proc.poll() is None:
            return proc
        cmd = [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-fflags", "nobuffer",
            "-f", "mpjpeg", "-i", "http://127.0.0.1:18777/video",
            "-vf", f"fps={FAST_FPS},scale={FAST_W}:-2",
            "-c:v", "mjpeg", "-q:v", str(FAST_Q), "-f", "mjpeg", "pipe:1",
        ]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
        _fast_state.update({"proc": proc, "cmd": cmd, "frame": b"", "fid": 0})
        threading.Thread(target=_fast_reader, args=(proc,), daemon=True, name="ffmpeg-fast").start()
        return proc


@app.route("/video_fast")
def video_fast():
    try:
        read_raw()
    except Exception as e:
        return Response("CAMERA_UNAVAILABLE: " + str(e), status=503, mimetype="text/plain")
    _ensure_fast_proc()
    with _fast_cond:
        _fast_state["refs"] += 1
        _fast_state["idle_since"] = 0.0

    def gen():
        last = -1
        try:
            while True:
                with _fast_cond:
                    _fast_cond.wait_for(
                        lambda: _fast_state["fid"] != last or _fast_state["proc"] is None, timeout=5)
                    if _fast_state["proc"] is None:
                        break
                    frame = _fast_state["frame"]
                    fid = _fast_state["fid"]
                if fid == last or not frame:
                    continue
                last = fid
                yield (b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + frame + b"\r\n")
        finally:
            with _fast_cond:
                _fast_state["refs"] = max(0, _fast_state["refs"] - 1)
                if _fast_state["refs"] == 0:
                    _fast_state["idle_since"] = time.time()

    resp = Response(gen(), mimetype="multipart/x-mixed-replace; boundary=frame")
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.route("/video_fast_frame")
def video_fast_frame():
    """返回 FFmpeg 快流的最新一帧 JPEG（约 3.6 KB）。给 Android WebView 用：
    https 页面里 <img> 直接加载 http MJPEG 会被 Mixed Content 拦截，XHR 轮询单帧不受影响。"""
    try:
        read_raw()
    except Exception as e:
        return Response("CAMERA_UNAVAILABLE: " + str(e), status=503, mimetype="text/plain")
    _ensure_fast_proc()
    with _fast_cond:
        _fast_state["refs"] += 1
        _fast_state["idle_since"] = 0.0
        _fast_cond.wait_for(lambda: _fast_state["fid"] > 0 and _fast_state["frame"], timeout=3)
        frame = _fast_state["frame"]
        _fast_state["refs"] = max(0, _fast_state["refs"] - 1)
        if _fast_state["refs"] == 0:
            _fast_state["idle_since"] = time.time()
    if not frame:
        return Response("FRAME_NOT_READY", status=503, mimetype="text/plain")
    resp = Response(frame, mimetype="image/jpeg")
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.route("/snapshot")
def snapshot():
    """/snapshot           原始 MJPG 帧直通（零重编码，局域网用）
    /snapshot?w=640&q=55 缩放+降质的小图，给公网窄链路用。

    实测公网经 Funnel 只有 6~25 KB/s，原图 100 KB 要十几秒，
    所以公网页面必须走小图，否则看起来像卡死。
    """
    try:
        w = request.args.get("w")
        q = request.args.get("q")
        if not w and not q:
            # 原始 MJPG 帧直接作为 JPEG 返回，免一次解码+重编码
            return Response(read_raw(), mimetype="image/jpeg")
        img = read_frame()
        if w:
            tw = max(160, min(1920, int(w)))
            if img.shape[1] != tw:
                th = max(1, int(img.shape[0] * tw / img.shape[1]))
                img = cv2.resize(img, (tw, th), interpolation=cv2.INTER_AREA)
        quality = max(20, min(95, int(q) if q else 70))
        okj, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
        if not okj:
            raise RuntimeError("JPEG 编码失败")
        data = buf.tobytes()
        resp = Response(data, mimetype="image/jpeg")
        resp.headers["X-Img-Bytes"] = str(len(data))
        resp.headers["X-Img-Size"] = f"{img.shape[1]}x{img.shape[0]}"
        resp.headers["Cache-Control"] = "no-store"
        return resp
    except Exception as e:
        return Response("CAMERA_UNAVAILABLE: " + str(e), status=503, mimetype="text/plain")


@app.route("/frame")
def frame_route():
    """公网窄链路用的单帧：可叠加检测框、可缩放降质。

    实测经 Tailscale Funnel 的每次请求有约 3 秒固定往返（与图片体积无关），
    MJPEG 流在这种链路上会累积阻塞、表现为黑屏；改成「每几秒拉一帧」
    之后至少能持续看到当前画面。
    """
    try:
        detect = request.args.get("detect", "1").lower() not in ("0", "false", "no")
        img = read_frame()
        meta = {}
        if detect:
            try:
                cache = _detect_on(img, DET_MODEL_DEFAULT)
                items = cache.get("items") or []
                if items:
                    img = _draw(img, items)
                meta = {"model": cache.get("model"), "detect_ms": cache.get("ms"),
                        "detections": len(items)}
            except Exception as e:
                meta = {"detect_error": f"{type(e).__name__}: {e}"}
        w = request.args.get("w")
        q = request.args.get("q")
        if w:
            tw = max(160, min(1920, int(w)))
            if img.shape[1] != tw:
                th = max(1, int(img.shape[0] * tw / img.shape[1]))
                img = cv2.resize(img, (tw, th), interpolation=cv2.INTER_AREA)
        quality = max(20, min(95, int(q) if q else 70))
        okj, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
        if not okj:
            raise RuntimeError("JPEG 编码失败")
        data = buf.tobytes()
        resp = Response(data, mimetype="image/jpeg")
        resp.headers["X-Meta"] = json.dumps(meta, ensure_ascii=False)
        resp.headers["X-Img-Bytes"] = str(len(data))
        resp.headers["Cache-Control"] = "no-store"
        return resp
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


def play_local_speaker(wav_bytes):
    if not SPEAKER_ENABLE or not SPEAKER_DEV:
        return

    def _run():
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
                f.write(wav_bytes)
                tmp = f.name
            subprocess.run(["aplay", "-q", "-D", SPEAKER_DEV, tmp], timeout=120,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            traceback.print_exc()
        finally:
            if tmp:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass

    threading.Thread(target=_run, daemon=True, name="local-speaker").start()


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
        if request.args.get("local", "1").lower() not in ("0", "false", "off"):
            play_local_speaker(wav)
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
        if request.args.get("local", "1").lower() not in ("0", "false", "off"):
            play_local_speaker(wav)
        return Response(wav, mimetype="audio/wav", headers={
            "X-Reply-Text": urllib.parse.quote(reply)})
    except Exception as e:
        traceback.print_exc()
        return err(f"语音合成失败：{type(e).__name__}: {e}")


# ------------------------------------------------------------------ YOLO 实时检测
# 复用同一份相机句柄，避免与 /video 抢设备（UVC 单属主）
VISION_DIR = Path("/home/nvidia/agri-smart-platform/vision")
if str(VISION_DIR) not in sys.path:
    sys.path.insert(0, str(VISION_DIR))

_ONNX_DIR = VISION_DIR / "model_onnx"
_YOLO_ERR = ""
_MODEL_NAMES = {}
try:
    from onnx_engine import OnnxModel  # noqa: E402

    _MANIFEST = json.loads((_ONNX_DIR / "manifest.json").read_text(encoding="utf-8"))
    _MODEL_NAMES = {it["onnx"]: {int(k): v for k, v in it["names"].items()} for it in _MANIFEST}
    # 合并扩展模型（StrawDet/sugarcane/tomato10）的类别表，否则 /detect?model= 报"清单中缺少"
    try:
        from extra_models import EXTRA_MODELS as _EM
        for _fn, _cfg in _EM.items():
            _MODEL_NAMES.setdefault(_fn, {int(k): v for k, v in _cfg["names"].items()})
    except Exception as _e:
        print(f"[agri-live] 扩展模型类别合并失败：{_e}", flush=True)
except Exception as _e:  # 引擎或权重缺失时明确降级，不伪造检测结果
    _YOLO_ERR = f"{type(_e).__name__}: {_e}"
    print(f"[agri-live] YOLO 引擎加载失败：{_YOLO_ERR}", flush=True)

DET_MODEL_DEFAULT = os.environ.get("AGRI_DET_MODEL", "tomato_best.onnx")
DET_CONF = float(os.environ.get("AGRI_DET_CONF", "0.35"))

_det_models = {}
_det_models_lock = threading.Lock()
_det_cache = {"frame": None, "items": [], "ms": 0.0, "model": None}
_det_lock = threading.Lock()

# 判定为"有问题"的类型（用于染色）；其余按健康处理
_BAD_TYPES = {"fungal", "bacterial", "viral", "pest", "deficiency"}
_EXTRA_CN = {
    "StrawDet-YOLO.onnx": {
        "ripe": "成熟果实", "unripe": "未熟果实", "flower": "花朵", "snake_eye": "蛇眼病",
        "powdery_mildew": "白粉病", "gray_mold": "灰霉病", "anthracnose": "炭疽病",
        "blight": "疫病", "pest": "虫害", "Ca": "缺钙", "Fe": "缺铁", "K_P": "缺钾/磷"},
    "sugarcane_yolov8.onnx": {"insect": "虫害"},
    "tomato10_best.onnx": {
        "healthy": "健康", "early_blight": "早疫病", "late_blight": "晚疫病",
        "leaf_mold": "叶霉病", "bacterial_spot": "细菌性斑点病",
        "septoria_leaf_spot": "叶斑病", "target_spot": "靶斑病",
        "tomato_mosaic_virus": "花叶病毒病", "yellow_leaf_curl_virus": "黄化曲叶病毒病",
        "spider_mites": "红蜘蛛"},
}
_HEALTHY_KEYS = {"healthy", "ripe", "riped", "flower", "unripe", "unriped", "health"}


def _get_det_model(name):
    with _det_models_lock:
        if name in _det_models:
            return _det_models[name]
        path = _ONNX_DIR / name
        if not path.exists():
            raise FileNotFoundError(f"权重不存在：{path}")
        if name not in _MODEL_NAMES:
            raise ValueError(f"清单中缺少 {name}")
        square = name in _EXTRA_CN  # 三个扩展模型导出时固定 640x640
        m = OnnxModel(path, _MODEL_NAMES[name], 640, square=square)
        _det_models[name] = m
        return m


def _draw(frame, items):
    out = frame.copy()
    for it in items:
        x1, y1, x2, y2 = [int(v) for v in it["box"]]
        color = (60, 60, 235) if it["type"] in _BAD_TYPES else (80, 200, 90)
        cv2.rectangle(out, (x1, y1), (x2, y2), color, 2)
        label = f"{it['name_cn']} {it['confidence']:.2f}"
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 1)
        ty = max(th + 6, y1)
        cv2.rectangle(out, (x1, ty - th - 6), (x1 + tw + 6, ty), color, -1)
        cv2.putText(out, label, (x1 + 3, ty - 4),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, cv2.LINE_AA)
    return out


def _detect_on(frame, model_name):
    """对给定帧做一次推理；同一帧不重复推理。

    帧指纹不能用 id(frame)：Python 回收对象后内存地址会复用，
    会导致明明换了画面却命中上一帧的陈旧结果。改用稀疏采样校验和。
    """
    key = (frame.shape, int(frame[::16, ::16].sum()) % (1 << 62))
    with _det_lock:
        if _det_cache["frame"] == key and _det_cache["model"] == model_name:
            return _det_cache
        t0 = time.time()
        model = _get_det_model(model_name)
        res = model.predict(frame, imgsz=640, conf=DET_CONF, verbose=False, device="cpu")[0]
        cn = _EXTRA_CN.get(model_name, {})
        items = []
        for b in res.boxes:
            raw = res.names.get(int(b.cls.item()), "?")
            name_cn = cn.get(raw) or raw
            typ = "healthy" if str(raw).lower().strip() in _HEALTHY_KEYS else "disease"
            x1, y1, x2, y2 = [float(v) for v in b.xyxy[0].tolist()]
            items.append({"class": raw, "name_cn": name_cn, "type": typ,
                          "confidence": round(float(b.conf.item()), 4),
                          "box": [round(x1, 1), round(y1, 1), round(x2, 1), round(y2, 1)]})
        items.sort(key=lambda d: -d["confidence"])
        _det_cache.update({"frame": key, "items": items, "model": model_name,
                           "ms": round((time.time() - t0) * 1000, 1)})
        return _det_cache


@app.route("/yolo")
def yolo_status():
    return ok({"ok": not _YOLO_ERR, "error": _YOLO_ERR,
               "models": sorted(_MODEL_NAMES.keys()),
               "loaded": sorted(_det_models.keys()),
               "default_model": DET_MODEL_DEFAULT,
               "conf": DET_CONF,
               "device": "cpu"})


@app.route("/detect")
def detect_once_route():
    model_name = request.args.get("model", DET_MODEL_DEFAULT)
    try:
        frame = read_frame()
        r = _detect_on(frame, model_name)
    except Exception as e:
        return err(f"检测失败：{type(e).__name__}: {e}", 500)
    return ok({"model": r["model"], "count": len(r["items"]),
               "detections": r["items"], "elapsed_ms": r["ms"]})


@app.route("/annotated")
def annotated():
    model_name = request.args.get("model", DET_MODEL_DEFAULT)
    try:
        frame = read_frame()
        r = _detect_on(frame, model_name)
        return Response(jpeg_bytes(_draw(frame, r["items"])), mimetype="image/jpeg")
    except Exception as e:
        return Response("DETECT_ERROR: " + str(e), status=503, mimetype="text/plain")


@app.route("/stream_detected")
def stream_detected():
    model_name = request.args.get("model", DET_MODEL_DEFAULT)

    def gen():
        last = 0.0
        while True:
            now = time.time()
            if now - last < 1.0 / 12:  # 限速，避免缓存命中时空转重发同一帧
                time.sleep(0.01)
                continue
            last = now
            try:
                frame = read_frame()
                r = _detect_on(frame, model_name)
                out = _draw(frame, r["items"])
                g = _growth_of(frame, r["items"])
                # 底部状态条：模型/耗时 + 长势判定 + 绿黄比例，现场一眼可读
                bar = (f"{model_name} {r['ms']:.0f}ms det={len(r['items'])} | "
                       f"{g['status_cn']} 健康分 {g['health_score']}"
                       f" 绿 {g['green_ratio']:.2f} 黄 {g['yellow_ratio']:.2f}"
                       f" 覆盖 {g['leaf_cover']:.2f}")
                cv2.rectangle(out, (0, out.shape[0] - 34), (out.shape[1], out.shape[0]),
                              (20, 20, 20), -1)
                cv2.putText(out, bar, (10, out.shape[0] - 11),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.58, (0, 230, 255), 2, cv2.LINE_AA)
                yield (b"--frame\r\nContent-Type: image/jpeg\r\n\r\n"
                       + jpeg_bytes(out) + b"\r\n")
            except Exception as e:
                yield (b"--frame\r\nContent-Type: text/plain\r\n\r\n"
                       + ("DETECT_ERROR: " + str(e)).encode() + b"\r\n")
                time.sleep(0.5)

    return Response(gen(), mimetype="multipart/x-mixed-replace; boundary=frame")


# ------------------------------------------------------------------ 叶片生长状况
# 与 vision/diagnosis_service.py 的 analyze_growth 同源，此处内联一份避免
# import 那个模块时连带初始化 5000 服务的 Flask app 与模型，做纯函数复用。
def analyze_growth(img_bgr, lesion_boxes=None):
    """叶色与长势定量分析（纯 CV，毫秒级，无需额外权重）。

    在 HSV 空间切出绿/黄/褐三类叶片像素，按空间分布区分「整体缺素」与「局部病斑」，
    而不是只看平均色。返回健康分与黄化/褐变/病斑/覆盖度等指标。
    """
    h, w = img_bgr.shape[:2]
    hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)
    H = hsv[:, :, 0].astype(np.int16)
    S = hsv[:, :, 1].astype(np.int16)
    V = hsv[:, :, 2].astype(np.int16)

    green = (H >= 35) & (H <= 85) & (S >= 40) & (V >= 40)
    yellow = (H >= 20) & (H <= 34) & (S >= 40) & (V >= 60)
    brown = (H >= 5) & (H <= 19) & (S >= 40) & (V >= 25)

    leaf = green | yellow | brown
    leaf_px = int(leaf.sum())
    total_px = int(h * w)

    if leaf_px < total_px * 0.02:
        return {"status": "unknown", "status_cn": "画面中叶片占比过低",
                "note": "让叶片占画面 50% 以上，光照均匀、避免逆光与强反光",
                "green_ratio": 0.0, "yellow_ratio": 0.0, "brown_ratio": 0.0,
                "lesion_ratio": 0.0, "health_score": None,
                "leaf_cover": round(leaf_px / total_px, 4)}

    g = float(green.sum()) / leaf_px
    y = float(yellow.sum()) / leaf_px
    br = float(brown.sum()) / leaf_px

    half = h // 2
    y_top = float(yellow[:half].sum()) / max(1, int(leaf[:half].sum()))
    y_bottom = float(yellow[half:].sum()) / max(1, int(leaf[half:].sum()))

    margin = max(2, int(min(h, w) * 0.12))
    edge_mask = np.zeros((h, w), bool)
    edge_mask[:margin, :] = edge_mask[-margin:, :] = True
    edge_mask[:, :margin] = edge_mask[:, -margin:] = True
    b_edge = float(brown[edge_mask].sum()) / max(1, int(leaf[edge_mask].sum()))
    b_center = float(brown[~edge_mask].sum()) / max(1, int(leaf[~edge_mask].sum()))

    # 病斑面积必须只算落在框内、且属于黄/褐变的像素；
    # 直接拿矩形面积当病斑会把框内健康组织全算进去（曾把 98% 的假数字修正到 23%）。
    lesion_ratio = 0.0
    if lesion_boxes:
        boxmask = np.zeros((h, w), np.uint8)
        for x1, y1, x2, y2 in lesion_boxes:
            cv2.rectangle(boxmask, (int(x1), int(y1)), (int(x2), int(y2)), 1, -1)
        boxmask = boxmask.astype(bool)
        lesion_px = int(((yellow | brown) & boxmask).sum())
        lesion_ratio = lesion_px / max(1, leaf_px)

    score = 100.0 - y * 60.0 - br * 80.0 - lesion_ratio * 100.0
    score = max(0.0, min(100.0, score))

    if score >= 85:
        status, status_cn = "healthy", "长势良好"
    elif score >= 70:
        status, status_cn = "subhealthy", "轻度异常"
    elif score >= 50:
        status, status_cn = "stressed", "明显异常"
    else:
        status, status_cn = "poor", "严重受损"

    return {"status": status, "status_cn": status_cn,
            "green_ratio": round(g, 4), "yellow_ratio": round(y, 4),
            "brown_ratio": round(br, 4), "lesion_ratio": round(lesion_ratio, 4),
            "leaf_cover": round(leaf_px / total_px, 4),
            "health_score": round(score, 1),
            "yellow_top": round(y_top, 4), "yellow_bottom": round(y_bottom, 4),
            "brown_edge": round(b_edge, 4), "brown_center": round(b_center, 4),
            "exg_index": round(float((2 * img_bgr[:, :, 1].astype(np.float32)
                                      - img_bgr[:, :, 2].astype(np.float32)
                                      - img_bgr[:, :, 0].astype(np.float32)).mean()) / 255.0, 4)}


_GROWTH_CN = {"healthy": "长势良好", "subhealthy": "轻度异常",
              "stressed": "明显异常", "poor": "严重受损", "unknown": "无法判定"}


def _growth_of(frame, items):
    """结合检测框做一次生长状况判定。"""
    bad = [d["box"] for d in items if d.get("type") == "disease"]
    return analyze_growth(frame, bad)


@app.route("/growth")
def growth_route():
    model_name = request.args.get("model", DET_MODEL_DEFAULT)
    try:
        frame = read_frame()
        r = _detect_on(frame, model_name)
        g = _growth_of(frame, r["items"])
        g.update({"model": r["model"], "detections": len(r["items"]),
                  "detect_ms": r["ms"]})
        return ok(g)
    except Exception as e:
        return err(f"生长状况分析失败：{type(e).__name__}: {e}")


@app.route("/stats")
def stats_route():
    with _det_lock:
        det = {"model": _det_cache["model"], "detect_ms": _det_cache["ms"],
               "items": len(_det_cache["items"])}
    return ok({"camera": camera_status(), "last_detect": det,
               "video_fourcc": "MJPG", "buffersize": 1,
               "stream_fps_cap": 12, "default_model": DET_MODEL_DEFAULT,
               "conf": DET_CONF})


VIEWER_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>帮帮农 · 影石实时画面</title>
<style>
  :root{--bg:#0a0e13;--panel:#121a23;--line:#22303f;--fg:#e8eff6;--dim:#8296aa;
        --ok:#2ecc71;--warn:#f0b429;--bad:#e5514a;--accent:#25c2a0;}
  *{box-sizing:border-box;margin:0;padding:0}
  body{background:var(--bg);color:var(--fg);font:13px/1.5 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif;
       min-height:100vh;display:flex;flex-direction:column}
  header{display:flex;align-items:center;gap:12px;padding:10px 16px;background:var(--panel);
         border-bottom:1px solid var(--line);flex-wrap:wrap}
  h1{font-size:14px;font-weight:600}
  .dot{width:8px;height:8px;border-radius:50%;background:var(--warn);flex:none}
  .dot.on{background:var(--ok);box-shadow:0 0 8px var(--ok)}
  .tabs{display:flex;gap:5px}
  .tab{padding:4px 12px;border:1px solid var(--line);border-radius:5px;background:transparent;
       color:var(--dim);cursor:pointer;font-size:11px}
  .tab.active{background:var(--accent);border-color:var(--accent);color:#04231d;font-weight:600}
  main{flex:1;display:flex;gap:12px;padding:12px;min-height:0}
  .stage{flex:1;display:flex;align-items:center;justify-content:center;min-width:0}
  .stage img{max-width:100%;max-height:calc(100vh - 120px);border-radius:8px;
             box-shadow:0 6px 30px rgba(0,0,0,.6);background:#000}
  aside{width:230px;flex:none;display:flex;flex-direction:column;gap:9px;overflow:auto}
  .card{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:10px 12px}
  .card h2{font-size:11px;color:var(--dim);font-weight:500;letter-spacing:.5px;margin-bottom:7px}
  .kv{display:flex;justify-content:space-between;padding:2px 0;font-size:12px}
  .kv span:first-child{color:var(--dim)}
  .kv b{font-weight:600}
  .score{font-size:26px;font-weight:700;line-height:1.1}
  .sub{font-size:11px;color:var(--dim);margin-top:2px}
  .bar{height:5px;border-radius:3px;background:#1d2836;overflow:hidden;margin-top:5px}
  .bar > i{display:block;height:100%;background:var(--accent)}
  footer{padding:6px 16px;font-size:10px;color:var(--dim);border-top:1px solid var(--line);background:var(--panel)}
</style>
</head>
<body>
<header>
  <span class="dot" id="dot"></span>
  <h1>帮帮农 · 影石 Insta360 Link 2C</h1>
  <div class="tabs">
    <button class="tab active" data-mode="detected">YOLO 检测</button>
    <button class="tab" data-mode="raw">原始画面</button>
  </div>
  <div style="margin-left:auto;font-size:11px;color:var(--dim)">
    推理 <b id="ms">—</b> · 帧号 <b id="fid">—</b>
  </div>
</header>
<main>
  <div class="stage"><img id="frame" alt="实时画面"></div>
  <aside>
    <div class="card">
      <h2>叶片生长状况</h2>
      <div class="score" id="hscore">—</div>
      <div class="sub" id="hstatus">等待画面…</div>
      <div class="bar"><i id="hbar" style="width:0%"></i></div>
    </div>
    <div class="card">
      <h2>叶色指标</h2>
      <div class="kv"><span>绿度</span><b id="g_green">—</b></div>
      <div class="kv"><span>黄化率</span><b id="g_yellow">—</b></div>
      <div class="kv"><span>褐变率</span><b id="g_brown">—</b></div>
      <div class="kv"><span>病斑占比</span><b id="g_lesion">—</b></div>
      <div class="kv"><span>叶覆盖度</span><b id="g_cover">—</b></div>
      <div class="kv"><span>ExG 指数</span><b id="g_exg">—</b></div>
    </div>
    <div class="card">
      <h2>检测</h2>
      <div class="kv"><span>模型</span><b id="d_model">—</b></div>
      <div class="kv"><span>目标数</span><b id="d_count">—</b></div>
      <div class="kv"><span>推理耗时</span><b id="d_ms">—</b></div>
    </div>
  </aside>
</main>
<footer id="foot">设备 /dev/video0 · V4L2 MJPG 直通 · 缓冲 1 帧</footer>
<script>
const img = document.getElementById('frame');
function swap(mode){
  img.src = (mode==='detected'?'/stream_detected':'/video') + '?t=' + Date.now();
  document.querySelectorAll('.tab').forEach(t=>t.classList.toggle('active', t.dataset.mode===mode));
}
document.querySelectorAll('.tab').forEach(t=>t.addEventListener('click',()=>swap(t.dataset.mode)));

const fmt = v => (v===null||v===undefined) ? '—' : v;
async function poll(){
  try{
    const h = await (await fetch('/health',{cache:'no-store'})).json();
    const online = h.data.camera.online;
    document.getElementById('dot').classList.toggle('on', online);
    if(!online){
      document.getElementById('hstatus').textContent = '相机离线：' + (h.data.camera.reason||'');
    }
    const g = await (await fetch('/growth',{cache:'no-store'})).json();
    const d = g.data;
    document.getElementById('ms').textContent = fmt(d.detect_ms) + 'ms';
    document.getElementById('d_model').textContent = fmt(d.model);
    document.getElementById('d_count').textContent = fmt(d.detections);
    document.getElementById('d_ms').textContent = fmt(d.detect_ms) + 'ms';
    if(d.health_score===null){
      document.getElementById('hscore').textContent = '—';
      document.getElementById('hstatus').textContent = d.status_cn || '无法判定';
      document.getElementById('hbar').style.width = '0%';
    }else{
      document.getElementById('hscore').textContent = d.health_score + ' 分';
      document.getElementById('hstatus').textContent = d.status_cn;
      document.getElementById('hbar').style.width = d.health_score + '%';
      document.getElementById('hbar').style.background =
        d.health_score>=85 ? 'var(--ok)' : d.health_score>=70 ? 'var(--warn)' : 'var(--bad)';
    }
    document.getElementById('g_green').textContent = fmt(d.green_ratio);
    document.getElementById('g_yellow').textContent = fmt(d.yellow_ratio);
    document.getElementById('g_brown').textContent = fmt(d.brown_ratio);
    document.getElementById('g_lesion').textContent = fmt(d.lesion_ratio);
    document.getElementById('g_cover').textContent = fmt(d.leaf_cover);
    document.getElementById('g_exg').textContent = fmt(d.exg_index);
  }catch(e){
    document.getElementById('hstatus').textContent = '接口异常：' + e.message;
  }
}
swap('detected'); poll(); setInterval(poll, 2000);
</script>
</body>
</html>
"""


@app.route("/viewer")
def viewer():
    return Response(VIEWER_HTML, mimetype="text/html; charset=utf-8")


@app.route("/pointcloud")
def pointcloud():
    """单目几何伪点云 + BEV 数据源。

    注意：现场只有 RGB 相机，没有激光雷达/双目真值。
    这里用地面平面假设 + 亮度/绿度扰动生成 pseudo-LiDAR 点，
    synthetic_depth=True 明确标注它不是测距结果，供 BEV/融合算法联调。
    """
    try:
        frame = read_frame()
    except Exception as e:
        return err(f"摄像头不可用：{e}", "503")
    h, w = frame.shape[:2]
    step = max(3, min(16, int(request.args.get("step", "6"))))
    far = max(6.0, min(40.0, float(request.args.get("far", "18"))))
    camera_h = max(0.4, min(3.0, float(request.args.get("height", "1.4"))))
    max_points = max(500, min(12000, int(request.args.get("max", "4000"))))
    horizon = int(h * 0.42)
    fx = w * 0.92
    cy = h * 0.55
    pts = []
    for v in range(horizon, h, step):
        for u in range(0, w, step):
            b, g, r = (float(x) for x in frame[v, u])
            bright = (b + g + r) / 765.0
            green = max(0.0, g - (b + r) / 2.0)
            t = max(0.0, (v - horizon) / max(1.0, h - horizon))
            z = 0.8 + (t ** 1.55) * (far - 0.8)
            z *= 1.12 - bright * 0.22
            x = (u - w / 2.0) * z / fx
            y = camera_h - (cy - v) * z / fx
            cls = "veg" if green > 13 else ("far" if t < 0.42 else "soil")
            pts.append([round(x, 3), round(y, 3), round(z, 3), cls])
    stride = max(1, len(pts) // max_points)
    pts = pts[::stride]
    zs = [p[2] for p in pts]
    return ok({
        "synthetic_depth": True,
        "note": "单目几何假设生成的伪点云，非 LiDAR 测距结果",
        "algorithm": "ground-plane + luminance/greenness perturbation",
        "frame": [w, h], "count": len(pts),
        "depth_range": [round(min(zs), 2), round(max(zs), 2)] if zs else [0, 0],
        "points": pts,
    })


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


# ------------------------------------------------------------------ 声纹代理
# 声纹服务独立跑在 18780，但公网只经 Funnel 打通了 443->18777。
# 这里做一层反向代理，前端用同源 /live/vprint/* 即可访问，无需再开端口。
VOICEPRINT_URL = os.environ.get("AGRI_VOICEPRINT_URL", "http://127.0.0.1:18780")


@app.route("/vprint/", defaults={"subpath": ""}, methods=["GET", "POST", "DELETE"])
@app.route("/vprint/<path:subpath>", methods=["GET", "POST", "DELETE"])
def vprint_proxy(subpath):
    path = "/" + subpath
    if request.query_string:
        path += "?" + request.query_string.decode("utf-8", errors="replace")
    url = VOICEPRINT_URL.rstrip("/") + path
    body = request.get_data()
    headers = {}
    ct = request.headers.get("Content-Type")
    if ct:
        headers["Content-Type"] = ct
    # 平台的 /live/* 代理有个历史行为：无 body 的 POST 会被降级成 GET。
    # 页面的「识别我 / 注册声纹 / 自检」正是这种请求。这里按路径把 GET
    # 还原成 POST 再转给声纹服务，这样不必重新发布平台也能修好按钮。
    WRITE_OPS = ("identify", "enroll", "selftest", "record")
    method = ("POST" if request.method == "GET" and subpath.startswith(WRITE_OPS)
              else request.method)
    try:
        req = urllib.request.Request(url, data=body if body else b"",
                                     headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=90) as r:
            return Response(r.read(), mimetype=r.headers.get(
                "Content-Type", "application/json; charset=utf-8"))
    except Exception as e:
        return jsonify({"code": "503", "msg": "声纹服务不可达：" +
                        type(e).__name__ + ": " + str(e), "data": None}), 200


if __name__ == "__main__":
    print("[agri-live] Jetson live gateway on :18777", flush=True)
    app.run(host="0.0.0.0", port=18777, threaded=True, debug=False)
