"""农友圈 + 实景孪生 全链路验收脚本。

覆盖：注册 → 登录 → 上传环拍图 → 建 360 场景 → 发心得（关联场景）
     → UID 搜索 → 好友申请 → 同意 → 好友动态可见性 → 点赞 → 评论 → 分享码
运行：python verify_community.py
"""
import json
import os
import sys
import time

import requests

BASE = os.environ.get("AGRI_BASE", "http://127.0.0.1:9090")
S = requests.Session()
S.trust_env = False  # 绕过本机代理，直连后端

ok_count = 0
fail_count = 0


def check(name, cond, detail=""):
    global ok_count, fail_count
    if cond:
        ok_count += 1
        print(f"  [PASS] {name}")
    else:
        fail_count += 1
        print(f"  [FAIL] {name}  {detail}")


def register(username):
    r = S.post(f"{BASE}/user/register", json={"username": username, "password": "123456"}, timeout=15)
    return r.json()


def login(username, password="123456"):
    r = S.post(f"{BASE}/user/login", json={"username": username, "password": password}, timeout=15)
    d = r.json()
    if d.get("code") != "200":
        raise RuntimeError(f"登录失败 {username}: {d}")
    return d["data"]


def hdr(token):
    return {"token": token, "Authorization": f"Bearer {token}"}


def upload(token, path):
    with open(path, "rb") as f:
        r = S.post(f"{BASE}/file/upload", headers=hdr(token),
                   files={"file": (os.path.basename(path), f, "image/jpeg")}, timeout=60)
    d = r.json()
    if d.get("code") != "200":
        raise RuntimeError(f"上传失败: {d}")
    return d["data"]


def main():
    ts = int(time.time())
    ua, ub = f"verifyA{ts}", f"verifyB{ts}"
    print(f"== 1. 注册两个账号 {ua} / {ub}")
    ra, rb = register(ua), register(ub)
    check("A 注册成功且有 6 位农友ID", ra.get("code") == "200" and len(ra["data"].get("uid") or "") == 6, str(ra)[:120])
    check("B 注册成功", rb.get("code") == "200")
    uid_a, id_a = ra["data"]["uid"], ra["data"]["id"]
    uid_b = rb["data"]["uid"]

    print("== 2. 登录")
    la, lb = login(ua), login(ub)
    ta, tb = la["token"], lb["token"]
    check("A 登录返回 token", bool(ta))

    print("== 3. 上传环拍照片")
    samples = []
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "test_samples")
    for root, _, files in os.walk(d):
        for f in files:
            if f.lower().endswith((".jpg", ".jpeg", ".png")):
                samples.append(os.path.join(root, f))
        if len(samples) >= 2:
            break
    if len(samples) < 2:
        print("  跳过：找不到测试图片")
        return
    u1 = upload(ta, samples[0])
    u2 = upload(ta, samples[1])
    check("图片上传返回可访问 URL", u1.startswith("http"), u1[:80])

    print("== 4. 创建 360 场景")
    payload = {
        "title": f"验收用3号棚{ts}",
        "location": "广州增城基地东区",
        "crop": "番茄",
        "description": "开花坐果期，东侧有轻微灰霉",
        "isPublic": True,
        "photos": [
            {"url": u1, "caption": "东侧入口", "hotspotLabel": "灰霉初发", "hotspotNote": "东侧第3排叶缘有水渍状病斑", "angleDeg": 0},
            {"url": u2, "caption": "西侧水肥一体机", "hotspotLabel": "水肥机", "hotspotNote": "EC 2.1，pH 6.2", "angleDeg": 180},
        ],
    }
    r = S.post(f"{BASE}/community/scene/save", json=payload, headers=hdr(ta), timeout=20).json()
    check("场景保存成功", r.get("code") == "200", str(r)[:160])
    scene_id = (r.get("data") or {}).get("id")
    share_code = (r.get("data") or {}).get("shareCode")
    check("返回分享码", bool(share_code), str(share_code))

    r = S.get(f"{BASE}/community/scene/{scene_id}", headers=hdr(ta), timeout=15).json()
    check("场景详情含 2 张照片", r.get("code") == "200" and len((r.get("data") or {}).get("photos") or []) == 2)
    check("场景详情含热点标注", r.get("code") == "200" and
          any(p.get("hotspotLabel") == "灰霉初发" for p in (r.get("data") or {}).get("photos") or []))

    print("== 5. 发布心得并关联场景")
    post = {"content": f"今天巡棚发现东侧番茄叶缘有水渍状病斑，判断是灰霉初发，先控湿再用药。#番茄灰霉病 #设施蔬菜",
            "images": [u1, u2], "tags": "番茄灰霉病,设施蔬菜", "sceneId": scene_id, "visibility": 1}
    r = S.post(f"{BASE}/community/post/save", json=post, headers=hdr(ta), timeout=20).json()
    check("心得发布成功", r.get("code") == "200", str(r)[:160])
    post_id = (r.get("data") or {}).get("id")

    print("== 6. UID 搜索与加好友")
    r = S.get(f"{BASE}/friendship/search", params={"uid": uid_a}, headers=hdr(tb), timeout=15).json()
    check("B 能通过 UID 搜到 A", r.get("code") == "200" and (r.get("data") or {}).get("user", {}).get("uid") == uid_a, str(r)[:160])
    r = S.post(f"{BASE}/friendship/request", json={"toUserId": id_a}, headers=hdr(tb), timeout=15).json()
    check("B 发起好友申请", r.get("code") == "200", str(r)[:160])
    r = S.get(f"{BASE}/friendship/requests", headers=hdr(ta), timeout=15).json()
    reqs = r.get("data") or []
    check("A 收到好友申请", len(reqs) > 0, str(r)[:160])
    if reqs:
        rid = reqs[0].get("requestId") or reqs[0].get("id")
        r = S.post(f"{BASE}/friendship/requests/{rid}/accept", headers=hdr(ta), timeout=15).json()
        check("A 同意申请", r.get("code") == "200", str(r)[:160])
    r = S.get(f"{BASE}/friendship/list", headers=hdr(ta), timeout=15).json()
    names = [f.get("uid") for f in (r.get("data") or [])]
    check("好友列表出现 B 的 UID", uid_b in names, str(r)[:200])

    print("== 7. 可见性与互动")
    r = S.get(f"{BASE}/community/feed", params={"scope": "friends"}, headers=hdr(tb), timeout=15).json()
    check("B 的好友动态能看到 A 的心得", any(p.get("id") == post_id for p in (r.get("data") or [])), str(r)[:200])
    r = S.get(f"{BASE}/community/scene/share/{share_code}", headers=hdr(tb), timeout=15).json()
    check("分享码可直接打开场景", r.get("code") == "200", str(r)[:140])
    r = S.post(f"{BASE}/community/post/{post_id}/like", headers=hdr(tb), timeout=15).json()
    check("B 点赞成功", r.get("code") == "200" and (r.get("data") or {}).get("liked") is True, str(r)[:140])
    r = S.post(f"{BASE}/community/post/{post_id}/comment", json={"content": "我们棚里也遇到过，先降湿再打药确实有效"},
               headers=hdr(tb), timeout=15).json()
    check("B 评论成功", r.get("code") == "200", str(r)[:140])
    r = S.get(f"{BASE}/community/post/{post_id}/comments", headers=hdr(ta), timeout=15).json()
    check("A 能看到评论", len(r.get("data") or []) == 1, str(r)[:160])

    print("== 8. 越权与未登录")
    r = S.post(f"{BASE}/community/post/save", json=post, headers=hdr(tb), timeout=15).json()
    check("B 能正常发自己的心得", r.get("code") == "200")
    r = S.delete(f"{BASE}/community/scene/{scene_id}", headers=hdr(tb), timeout=15).json()
    check("B 删除 A 的场景被拒绝", r.get("code") in ("403", "500") or "无权" in str(r), str(r)[:140])
    r = S.get(f"{BASE}/community/feed", timeout=15)
    body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    check("未登录访问动态流被拒绝", body.get("code") in ("401", "403") or r.status_code in (401, 403), str(body)[:140])

    print("== 9. 统计")
    r = S.get(f"{BASE}/community/stats", headers=hdr(ta), timeout=15).json()
    st = r.get("data") or {}
    check("统计含场景/心得/好友数", all(k in st for k in ("postCount", "sceneCount", "myFriendCount")), str(st)[:200])

    print(f"\n结果：PASS={ok_count}  FAIL={fail_count}")
    sys.exit(0 if fail_count == 0 else 1)


if __name__ == "__main__":
    main()
