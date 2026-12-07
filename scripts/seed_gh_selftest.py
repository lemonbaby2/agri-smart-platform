"""向 Flask 后端灌入一批仿真遥测，验证「远程网关」通道的完整链路：
上报 → 入库 → /ble-field/status 聚合 → 前端轮询 → 曲线渲染。

注意：这批数据是本机自检用的假数据（source=self-test），
只用于验证 UI 与接口，不代表任何真实板子读数。
"""
import json
import math
import time
import urllib.request

BASE = "http://127.0.0.1:18080"
DEV = "GH-A1B2C3"


def post(path, payload):
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode("utf-8"))


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=10) as r:
        return json.loads(r.read().decode("utf-8"))


print("灌入 36 帧仿真遥测…")
for i in range(36):
    t = i / 35.0
    temp = int(24 + 4 * math.sin(t * 3.1) + (1 if i % 5 == 0 else 0))
    humi = int(52 - 10 * math.sin(t * 2.4))
    lux = int(60 + 90 * abs(math.sin(t * 2.0)) + (i % 7))
    mode = 1
    led = 1 if lux < 100 else 0
    pump = 1 if humi < 45 else 0
    raw = "S,%d,%d,%d,%d,%d,0,%d,0,0,100,40,20,50" % (lux, temp, humi, mode, led, pump)
    post("/ble-field/telemetry", {
        "deviceId": DEV,
        "deviceName": "1号大棚 · 番茄区",
        "plotCode": "A1",
        "lux": lux, "temperature": temp, "humidity": humi, "mode": mode,
        "led": led, "fan": 0, "pump": pump, "jdq": 0, "beep": 0,
        "thLux": 100, "thTempUp": 40, "thTempLo": 20, "thHumi": 50,
        "raw": raw, "source": "self-test", "transport": "wifi",
    })
    time.sleep(0.02)

d = get("/ble-field/status?deviceId=" + DEV)["data"]
print("status:", json.dumps({k: d[k] for k in ("linked", "deviceId", "online", "pendingCmds")},
                            ensure_ascii=False))
print("latest:", json.dumps(d["latest"], ensure_ascii=False)[:160])

h = get("/ble-field/history?deviceId=%s&limit=100" % DEV)["data"]
print("history 条数:", len(h))

# 顺便验证一次命令入队 + 网关取走
r = post("/ble-field/command", {"deviceId": DEV, "cmd": "P1"})
print("命令入队:", json.dumps(r, ensure_ascii=False))
print("网关取走:", json.dumps(get("/ble-field/command?deviceId=" + DEV), ensure_ascii=False))
