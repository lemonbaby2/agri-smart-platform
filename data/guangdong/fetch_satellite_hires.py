# -*- coding: utf-8 -*-
"""
帮帮农 · 广东 21 地市卫星实景图高清重生成

问题：原图 640x480 覆盖 0.2°x0.2°(约 22km)，即 34 米/像素，农田完全糊成一团。
方案：改用 Esri export 2048x2048，分辨率提升到约 10.7 米/像素（3.2 倍）；原图备份到 _orig_640/。

用法：
    python fetch_satellite_hires.py            # 全部 21 个地市
    python fetch_satellite_hires.py 440100     # 只做指定 adcode

说明：Esri World Imagery 需保留署名（Esri, Maxar, Earthstar Geographics）。
"""
import json
import os
import shutil
import sys
import time
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.abspath(os.path.join(BASE, "..", "..", "backend", "src", "main", "resources", "static", "guangdong"))
EVID = os.path.join(STATIC, "field_evidence.json")
ORIG = os.path.join(STATIC, "_orig_640")

SIZE = 2048
URL = ("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/"
       "MapServer/export?bbox={b}&bboxSR=4326&imageSR=4326&size={s},{s}&format=jpg&f=image")


def fetch(bbox, out, retries=3):
    url = URL.format(b=bbox, s=SIZE)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    for i in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                data = r.read()
            if len(data) < 20000:
                raise RuntimeError("返回过小 %d 字节" % len(data))
            with open(out, "wb") as f:
                f.write(data)
            return len(data)
        except Exception as e:
            if i == retries - 1:
                raise
            time.sleep(2)
    return 0


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else None
    with open(EVID, encoding="utf-8") as f:
        doc = json.load(f)

    os.makedirs(ORIG, exist_ok=True)
    cities = doc.get("cities", [])
    done, skip, fail = 0, 0, []

    for c in cities:
        adcode = str(c.get("adcode", ""))
        if not adcode:
            continue
        if only and adcode != only:
            continue
        bbox = c.get("bbox")
        if not bbox:
            skip += 1
            continue
        name = c.get("name", adcode)
        target = os.path.join(STATIC, "%s.jpg" % adcode)

        # 备份原图（只备份一次）
        if os.path.exists(target) and not os.path.exists(os.path.join(ORIG, "%s.jpg" % adcode)):
            shutil.copy2(target, os.path.join(ORIG, "%s.jpg" % adcode))

        try:
            n = fetch(bbox, target)
            print("[OK]   %-8s %-6s %.1f MB" % (adcode, name, n / 1024 / 1024))
            c["imageBytes"] = n
            done += 1
        except Exception as e:
            print("[FAIL] %-8s %-6s %s" % (adcode, name, e))
            fail.append((adcode, name, str(e)))
        time.sleep(0.4)

    if done:
        doc.setdefault("meta", {})["imageryNote"] = (
            "Esri World Imagery export %dx%d，约 10.7 m/px（原 640x480 约 34 m/px）" % (SIZE, SIZE)
        )
        with open(EVID, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=2)
        print("\n已回写 field_evidence.json")

    print("\n完成 %d 个，跳过 %d 个，失败 %d 个" % (done, skip, len(fail)))
    for a, n, e in fail:
        print("  失败 %s %s: %s" % (a, n, e))


if __name__ == "__main__":
    main()
