import os, sys, json
os.environ['SKIP_WARMUP'] = '1'
# cloud/app.py 不在包内，直接按目录加 sys.path，避免要求用户先 cd
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'cloud'))
import app as m

m.init_db()
c = m.app.test_client()

payload = {
    "deviceId": "GH-A1B2C3", "deviceName": "1号大棚-测试", "plotCode": "A1",
    "temperature": 25, "humidity": 48, "lux": 123, "mode": 1,
    "led": 1, "fan": 0, "pump": 0, "jdq": 0, "beep": 0,
    "thLux": 100, "thTempUp": 40, "thTempLo": 20, "thHumi": 50,
    "raw": "S,123,25,48,1,1,0,0,0,0,100,40,20,50",
    "source": "esp32-gateway", "transport": "wifi",
}

print("1. telemetry POST")
r = c.post("/ble-field/telemetry", json=payload)
print("  ", r.status_code, r.get_json())

print("2. devices")
r = c.get("/ble-field/devices")
print("  ", r.status_code, r.get_json())

print("3. status (auto pick)")
r = c.get("/ble-field/status")
j = r.get_json()
d = j.get("data") if isinstance(j, dict) and "data" in j else j
print("  ", r.status_code, json.dumps(d, ensure_ascii=False)[:300])

print("4. command POST L1")
r = c.post("/ble-field/command", json={"deviceId": "GH-A1B2C3", "cmd": "L1"})
print("  ", r.status_code, r.get_json())

print("5. command POST illegal")
r = c.post("/ble-field/command", json={"deviceId": "GH-A1B2C3", "cmd": "DEL *"})
print("  ", r.status_code, r.get_json())

print("6. command GET x2")
for i in (1, 2):
    r = c.get("/ble-field/command?deviceId=GH-A1B2C3")
    print("  ", i, r.status_code, r.get_json())

print("7. history")
r = c.get("/ble-field/history?deviceId=GH-A1B2C3&limit=5")
j = r.get_json()
d = j.get("data") if isinstance(j, dict) and "data" in j else j
print("  ", r.status_code, "count=", len(d) if isinstance(d, list) else d)

print("8. status with explicit device (pending 应回到 0)")
r = c.get("/ble-field/status?deviceId=GH-A1B2C3")
j = r.get_json()
d = j.get("data") if isinstance(j, dict) and "data" in j else j
print("  ", r.status_code, "pendingCmds=", d.get("pendingCmds"), "online=", d.get("online"))
