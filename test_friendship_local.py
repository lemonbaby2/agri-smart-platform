# -*- coding: utf-8 -*-
"""本地端到端验证：注册两个号 → 加好友申请 → 对方同意 → 双向好友 + 统计。"""
import json
import time
import urllib.request

B = "http://127.0.0.1:18080"


def call(path, method="GET", data=None, token=None):
    url = B + path
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return json.loads(e.read().decode())


sfx = int(time.time()) % 100000
A, Bn = f"alice{sfx}", f"bob{sfx}"
PW = "test123456"

print("=" * 60)
print("1) 注册两个账号")
ra = call("/user/register", "POST", {"username": A, "password": PW, "confirmPassword": PW})
rb = call("/user/register", "POST", {"username": Bn, "password": PW, "confirmPassword": PW})
print("  A:", ra["code"], ra["data"]["username"], "id=", ra["data"]["id"])
print("  B:", rb["code"], rb["data"]["username"], "id=", rb["data"]["id"])
ta, tb = ra["data"]["token"], rb["data"]["token"]
ida, idb = ra["data"]["id"], rb["data"]["id"]

print("\n2) A 申请加 B 为好友")
r = call("/friendship/request", "POST", {"toUserId": idb, "message": "一起交流种植"}, ta)
print("  ->", r["code"], r["msg"], r.get("data"))
assert r.get("data", {}).get("relation") == "pending_out", "申请状态不对"

print("\n3) 此刻 B 的好友列表（应该还是空）")
r = call("/friendship/friends", token=tb)
print("  B 好友数:", len(r["data"]))
assert len(r["data"]) == 0, "未同意前不应成为好友"

print("\n4) B 查看收到的申请")
r = call("/friendship/requests", token=tb)
print("  待处理:", [(x["nickname"], x["message"]) for x in r["data"]])
assert len(r["data"]) == 1, "B 应该收到 1 条申请"
rid = r["data"][0]["requestId"]

print("\n5) B 同意")
r = call("/friendship/accept", "POST", {"requestId": rid}, tb)
print("  ->", r["code"], r["msg"])

print("\n6) 双方好友列表")
ra2 = call("/friendship/friends", token=ta)
rb2 = call("/friendship/friends", token=tb)
print("  A 的好友:", [x["nickname"] for x in ra2["data"]])
print("  B 的好友:", [x["nickname"] for x in rb2["data"]])
assert len(ra2["data"]) == 1 and len(rb2["data"]) == 1, "应双向成为好友"

print("\n7) 关系查询")
print("  A→B:", call(f"/friendship/relation?userId={idb}", token=ta)["data"]["relation"])
print("  B→A:", call(f"/friendship/relation?userId={ida}", token=tb)["data"]["relation"])

print("\n8) 注册人数统计")
s = call("/community/stats")["data"]
print("  ", s)
p = call("/community/presence/public")["data"]
print("   public:", {k: p[k] for k in ("totalUsers", "todayUsers", "onlineUsers", "friendPairs")})

print("\n9) 在线看板（前 4 人）")
f = call("/community/presence/farmers", token=ta)["data"]
for x in f[:4]:
    print(f"   {x['nickname']:<12} online={x['online']} friendCount={x['friendCount']} "
          f"relation={x['relation']}")

print("\n10) 拒绝路径：B 拒绝 admin 的申请（不存在的申请应报错）")
r = call("/friendship/accept", "POST", {"requestId": 99999}, tb)
print("  ->", r["code"], r["msg"])

print("\n11) 重复申请 / 加自己")
print("  A 再加 B:", call("/friendship/request", "POST", {"toUserId": idb}, ta)["msg"])
print("  A 加自已:", call("/friendship/request", "POST", {"toUserId": ida}, ta)["msg"])

print("\n" + "=" * 60)
print("✅ 全部断言通过")
