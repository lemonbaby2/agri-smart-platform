# -*- coding: utf-8 -*-
"""在线看板 + 内测修复项回归测试（本地 9090）。"""
import sys
import time
import requests

S = requests.Session()
S.trust_env = False
BASE = "http://127.0.0.1:9090"
ok = fail = 0


def check(name, cond, extra=""):
    global ok, fail
    if cond:
        ok += 1
        print("  PASS", name)
    else:
        fail += 1
        print("  FAIL", name, extra)


def login(username, password="123456"):
    r = S.post(BASE + "/user/login", json={"username": username, "password": password}, timeout=15).json()
    if r.get("code") != "200":
        raise RuntimeError("login failed: " + str(r)[:200])
    return r["data"]["token"]


def hdr(token):
    return {"token": token, "Authorization": "Bearer " + token}


def main():
    stamp = str(int(time.time()))
    a = "presA" + stamp
    b = "presB" + stamp
    for n in (a, b):
        r = S.post(BASE + "/user/register", json={"username": n, "password": "123456"}, timeout=15).json()
        check("注册 " + n, r.get("code") == "200", str(r)[:160])

    ta = login(a)
    tb = login(b)
    print("== 1. 公开聚合接口（Qt 标题栏，无需登录）")
    r = S.get(BASE + "/community/presence/public", timeout=15).json()
    check("公开接口返回 200", r.get("code") == "200", str(r)[:160])
    d = r.get("data") or {}
    check("含总农户/在线数", all(k in d for k in ("totalUsers", "onlineUsers", "friendPairs")), str(d)[:200])
    check("不泄露用户明细", "farmers" not in d, str(d)[:200])

    print("== 2. 心跳上报")
    r = S.post(BASE + "/community/presence/heartbeat",
               json={"page": "/app/community", "client": "web"}, headers=hdr(ta), timeout=15).json()
    check("A 心跳成功", r.get("code") == "200", str(r)[:160])
    r = S.get(BASE + "/community/presence/farmers", headers=hdr(ta), timeout=15).json()
    check("看板接口可用", r.get("code") == "200", str(r)[:160])
    rows = (r.get("data") or {}).get("farmers") or []
    me = next((x for x in rows if x.get("username") == a), None)
    check("A 出现在看板且在线", me and me.get("online") is True, str(me)[:200])
    check("看板不返回敏感字段", me and not any(k in me for k in ("password", "phone", "securityAnswer")), str(me)[:200])
    check("看板含好友数字段", me and "friendCount" in me, str(me)[:200])

    print("== 3. 加好友后好友数变化")
    uid_b = S.post(BASE + "/user/login", json={"username": b, "password": "123456"}, timeout=15).json()["data"].get("uid")
    me_info = S.get(BASE + "/friendship/search", params={"uid": uid_b}, headers=hdr(ta), timeout=15).json()
    bid = me_info["data"]["user"]["id"]
    r = S.post(BASE + "/friendship/request", json={"toUserId": bid}, headers=hdr(ta), timeout=15).json()
    check("A 向 B 发申请", r.get("code") == "200", str(r)[:160])
    reqs = S.get(BASE + "/friendship/requests", headers=hdr(tb), timeout=15).json()["data"] or []
    if reqs:
        S.post(BASE + "/friendship/requests/%s/accept" % reqs[0]["requestId"], headers=hdr(tb), timeout=15)
    r = S.get(BASE + "/community/presence/farmers", headers=hdr(ta), timeout=15).json()
    me = next((x for x in (r.get("data") or {}).get("farmers") or [] if x.get("username") == a), None)
    check("A 好友数 >= 1", me and me.get("friendCount", 0) >= 1, str(me)[:200])

    print("== 4. 内测修复：不存在的用户不能加好友/发申请")
    r = S.post(BASE + "/friendship/request", json={"toUserId": 99999999}, headers=hdr(ta), timeout=15).json()
    check("申请不存在的用户被拒绝", r.get("code") == "404", str(r)[:160])
    r = S.post(BASE + "/friendship/add", json={"friendId": 99999999}, headers=hdr(ta), timeout=15).json()
    check("加不存在的用户被拒绝", r.get("code") == "404", str(r)[:160])

    print("== 5. 搜索过滤")
    r = S.get(BASE + "/community/presence/farmers", params={"keyword": a}, headers=hdr(ta), timeout=15).json()
    rows = (r.get("data") or {}).get("farmers") or []
    check("关键词能过滤农户", any(x.get("username") == a for x in rows) and len(rows) <= 3, str(rows)[:200])

    print("\n结果：PASS=%d  FAIL=%d" % (ok, fail))
    sys.exit(0 if fail == 0 else 1)


if __name__ == "__main__":
    main()
