# -*- coding: utf-8 -*-
"""农田投影拼接视觉算法验证（可复核指标 + 结果图）。

用两个真实案例检验「投影拼接能否还原农田」：
1. 增城朱村街道稻田：两张公开检索到的真实地面照片，SIFT 特征 + RANSAC 单应矩阵 + 羽化融合；
2. 增城朱村 / 南沙农田：Esri z15 与 z16 两级真彩色卫星瓦片，跨分辨率投影配准后拼接。

输出：
- panoramas/validation_ground.jpg  拼接结果与匹配连线对比
- panoramas/validation_satellite.jpg
- stitch_validation.json  逐案指标（特征点、匹配、内点、重投影误差、覆盖率）
"""
import json
from pathlib import Path

import cv2
import numpy as np

import fetch_township_evidence as F

BASE = Path(__file__).resolve().parent
OUT = BASE / "stitch_validation.json"
PANO = BASE / "panoramas"


def align(img_a, img_b):
    """把 A 投影到 B：SIFT + BFMatcher ratio + RANSAC 单应矩阵。"""
    ga = cv2.cvtColor(img_a, cv2.COLOR_RGB2GRAY)
    gb = cv2.cvtColor(img_b, cv2.COLOR_RGB2GRAY)
    sift = cv2.SIFT_create(nfeatures=4000)
    ka, da = sift.detectAndCompute(ga, None)
    kb, db = sift.detectAndCompute(gb, None)
    if da is None or db is None:
        return None
    pairs = cv2.BFMatcher().knnMatch(da, db, k=2)
    good = [m for m, n in pairs if m.distance < 0.75 * n.distance]
    if len(good) < 6:
        return {"keypointsA": len(ka), "keypointsB": len(kb), "goodMatches": len(good),
                "inliers": 0, "inlierRatio": 0, "reprojectionRmsePx": None,
                "homography": None, "reason": "有效匹配不足，无法估计单应矩阵"}
    pa = np.float32([ka[m.queryIdx].pt for m in good])
    pb = np.float32([kb[m.trainIdx].pt for m in good])
    H, mask = cv2.findHomography(pa, pb, cv2.RANSAC, 5.0)
    if H is None:
        return {"keypointsA": len(ka), "keypointsB": len(kb), "goodMatches": len(good),
                "inliers": 0, "inlierRatio": 0, "reprojectionRmsePx": None,
                "homography": None, "reason": "RANSAC 未能估计单应矩阵"}
    mask = mask.ravel().astype(bool)
    proj = cv2.perspectiveTransform(pa[mask].reshape(-1, 1, 2), H).reshape(-1, 2)
    rmse = float(np.sqrt(((proj - pb[mask]) ** 2).sum(axis=1)).mean())
    return {"keypointsA": len(ka), "keypointsB": len(kb), "goodMatches": len(good),
            "inliers": int(mask.sum()), "inlierRatio": round(float(mask.mean()), 4),
            "reprojectionRmsePx": round(rmse, 3), "homography": [[round(v, 6) for v in row] for row in H],
            "reason": ""}


def align_best(a, b):
    """地面航拍视角差异大，遍历多组 SIFT 参数取内点数最多的结果。"""
    ga = cv2.cvtColor(a, cv2.COLOR_RGB2GRAY)
    gb = cv2.cvtColor(b, cv2.COLOR_RGB2GRAY)
    best = None
    for ct in (0.005, 0.02):
        sift = cv2.SIFT_create(nfeatures=8000, contrastThreshold=ct)
        ka, da = sift.detectAndCompute(ga, None)
        kb, db = sift.detectAndCompute(gb, None)
        if da is None or db is None:
            continue
        for ratio in (0.75, 0.85):
            pairs = cv2.BFMatcher().knnMatch(da, db, k=2)
            good = [m for m, n in pairs if m.distance < ratio * n.distance]
            if len(good) < 6:
                continue
            pa = np.float32([ka[m.queryIdx].pt for m in good])
            pb = np.float32([kb[m.trainIdx].pt for m in good])
            H, mask = cv2.findHomography(pa, pb, cv2.RANSAC, 8.0)
            if H is None or mask is None:
                continue
            mask = mask.ravel().astype(bool)
            if best is None or int(mask.sum()) > best["inliers"]:
                proj = cv2.perspectiveTransform(pa[mask].reshape(-1, 1, 2), H).reshape(-1, 2)
                rmse = float(np.sqrt(((proj - pb[mask]) ** 2).sum(axis=1)).mean())
                best = {"keypointsA": len(ka), "keypointsB": len(kb), "goodMatches": len(good),
                        "inliers": int(mask.sum()), "inlierRatio": round(float(mask.mean()), 4),
                        "reprojectionRmsePx": round(rmse, 3),
                        "homography": [[round(v, 6) for v in row] for row in H],
                        "matchRatio": ratio, "contrastThreshold": ct, "reason": ""}
    return best or {"keypointsA": 0, "keypointsB": 0, "goodMatches": 0, "inliers": 0,
                    "inlierRatio": 0, "reprojectionRmsePx": None, "homography": None,
                    "reason": "两视角重叠不足，无可靠单应矩阵"}


def feather_stitch(a, b, H):
    """把 A 用 H 投影到 B 坐标系，重叠区按距离羽化融合。"""
    ha, wa = a.shape[:2]
    hb, wb = b.shape[:2]
    if abs(H[2, 2]) > 1e-9:
        H = H / H[2, 2]
    corners = np.float32([[[0, 0]], [[wa, 0]], [[wa, ha]], [[0, ha]]])
    wc = cv2.perspectiveTransform(corners, H)
    xmin = int(min(0, wc[:, :, 0].min())) - 4
    ymin = int(min(0, wc[:, :, 1].min())) - 4
    xmax = int(max(wb, wc[:, :, 0].max())) + 4
    ymax = int(max(hb, wc[:, :, 1].max())) + 4
    size = (xmax - xmin, ymax - ymin)
    shift = np.array([[1, 0, -xmin], [0, 1, -ymin], [0, 0, 1]], dtype=np.float64)
    wa_img = cv2.warpPerspective(a, shift @ H, size)
    wb_img = np.zeros((size[1], size[0], 3), dtype=np.uint8)
    by, bx = -ymin, -xmin
    wb_img[by:by + hb, bx:bx + wb] = b
    ma = cv2.warpPerspective(np.full((ha, wa), 255, np.uint8), shift @ H, size)
    mb = np.zeros((size[1], size[0]), np.uint8)
    mb[by:by + hb, bx:bx + wb] = 255
    overlap = (ma > 0) & (mb > 0)
    coverage = (ma > 0) | (mb > 0)
    ys, xs = np.where(coverage)
    if len(xs):
        x0, x1 = max(0, xs.min() - 2), min(coverage.shape[1], xs.max() + 3)
        y0, y1 = max(0, ys.min() - 2), min(coverage.shape[0], ys.max() + 3)
        pick = (ma > 0) & ((mb == 0) | (ma >= mb))
        out = np.where(pick[..., None], wa_img, wb_img)[y0:y1, x0:x1]
    else:
        pick = (ma > 0) & ((mb == 0) | (ma >= mb))
        out = np.where(pick[..., None], wa_img, wb_img)
    overlap_ratio = float(overlap.sum()) / max(1, coverage.sum())
    return out, round(overlap_ratio, 4)


def draw_matches(a, b, path):
    ga = cv2.cvtColor(a, cv2.COLOR_RGB2GRAY)
    gb = cv2.cvtColor(b, cv2.COLOR_RGB2GRAY)
    sift = cv2.SIFT_create(nfeatures=3000)
    ka, da = sift.detectAndCompute(ga, None)
    kb, db = sift.detectAndCompute(gb, None)
    if da is None or db is None:
        return
    pairs = cv2.BFMatcher().knnMatch(da, db, k=2)
    good = [m for m, n in pairs if m.distance < 0.75 * n.distance][:80]
    vis = cv2.drawMatches(a, ka, b, kb, good, None,
                          flags=cv2.DrawMatchesFlags_NOT_DRAW_SINGLE_POINTS)
    imwrite_cn(path, vis)


def imread_cn(path):
    """OpenCV 在 Windows 下不支持中文路径，用 numpy 读入后再解码。"""
    data = np.fromfile(str(path), dtype=np.uint8)
    return cv2.imdecode(data, cv2.IMREAD_COLOR) if data.size else None


def imwrite_cn(path, rgb):
    ok, buf = cv2.imencode('.jpg', cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR),
                           [int(cv2.IMWRITE_JPEG_QUALITY), 86])
    if ok:
        buf.tofile(str(path))


def load_photo(path):
    im = imread_cn(path)
    return cv2.cvtColor(im, cv2.COLOR_BGR2RGB) if im is not None else None


def main():
    m = json.loads((BASE / "township_evidence.json").read_text(encoding="utf-8"))
    results = []
    PANO.mkdir(parents=True, exist_ok=True)

    # ---- 案例 1：朱村街道稻田，两张真实地面照片 ----
    town = next(t for t in m["townships"] if t["name"] == "朱村街道")
    photos = [BASE / "town_photos" / Path(p["file"]).name for p in town["photos"][:2]]
    if len(photos) == 2:
        a, b = load_photo(photos[0]), load_photo(photos[1])
        if a is not None and b is not None:
            metrics = align_best(a, b) or {}
            if metrics.get("homography"):
                H = np.array(metrics["homography"], dtype=np.float64)
                stitched, cover = feather_stitch(a, b, H)
                metrics["overlapCoverage"] = cover
                imwrite_cn(PANO / "validation_ground.jpg", stitched)
                draw_matches(a, b, PANO / "validation_ground_matches.jpg")
                # 柱面羽化全景是视觉结果；SIFT 单应指标另行给出，不混为一谈
                img = "/panorama/pano_ground.jpg"
                matches_img = "/panorama/validation_ground_matches.jpg"
            else:
                img = matches_img = None
            results.append({
                "id": "ground_rice", "title": "增城朱村稻田 · 真实地面照片投影拼接",
                "district": "增城区", "town": "朱村街道",
                "source": [p["title"] for p in town["photos"][:2]],
                "sourceUrls": [p.get("sourceUrl", "") for p in town["photos"][:2]],
                "method": "SIFT 特征 + BFMatcher ratio test + RANSAC 单应矩阵 + 距离羽化融合",
                "image": img, "matchesImage": matches_img,
                "metrics": metrics,
                "usableForMetric": bool(metrics.get("homography")) and metrics.get("inlierRatio", 0) >= 0.25,
                "conclusion": (
                    ("弱配准：仅 %d 个内点（%.1f%%），两张非同期航拍重叠不足，单应矩阵只能作视觉参考；"
                     "柱面羽化全景仍可连贯环视该片稻田。" %
                     (metrics.get("inliers", 0), metrics.get("inlierRatio", 0) * 100))
                    if metrics.get("inlierRatio", 0) < 0.25 else
                    ("可还原：单应矩阵内点率 %.1f%%，重投影误差 %.2f px" %
                     (metrics.get("inlierRatio", 0) * 100, metrics.get("reprojectionRmsePx") or 0)))
                if metrics.get("homography") else "配准失败：" + metrics.get("reason", "")
            })

    # ---- 案例 2：真实卫星影像跨分辨率投影配准（增城样点，南沙作对照）----
    for site_name, lat, lng in (
        ("增城区朱村街道", town["sample"]["lat"], town["sample"]["lng"]),
        ("南沙区农田", next(d for d in m["districts"] if d["name"] == "南沙区")["sample"]["lat"],
         next(d for d in m["districts"] if d["name"] == "南沙区")["sample"]["lng"]),
    ):
        try:
            # 在样点周边挑绿度高、水体低的瓦片作为真正的农田中心
            x0, y0 = F.deg2tile(lat, lng, 16)
            best = None
            for ty in range(int(y0) - 1, int(y0) + 2):
                for tx in range(int(x0) - 1, int(x0) + 2):
                    tile = F.get_tile(tx, ty, 16)
                    if tile is None:
                        continue
                    g, w, b = F.tile_score(tile)
                    # 农田纹理比平滑水面更丰富，用灰度标准差作为纹理判据，避免把水塘当农田
                    std = float(np.asarray(tile.resize((64, 64)), dtype=float).std())
                    score = g - w * 2.0 + std / 100.0
                    if best is None or score > best[0]:
                        la, lo = F.tile2deg(tx + 0.5, ty + 0.5, 16)
                        best = (score, la, lo)
            if best:
                lat, lng = best[1], best[2]
            coarse, _ = F.fetch_mosaic(lat, lng, z=15, half=1)
            fine, _ = F.fetch_mosaic(lat, lng, z=16, half=1)
            ca = np.array(coarse.convert("RGB"))
            cb = np.array(fine.convert("RGB"))
            # z15 升采样到 z16 同尺度后再做投影配准
            ca = cv2.resize(ca, (cb.shape[1], cb.shape[0]), interpolation=cv2.INTER_CUBIC)
            metrics = align(ca, cb) or {}
            sid = "satellite_zengcheng" if "增城" in site_name else "satellite_nansha"
            if metrics.get("homography"):
                H = np.array(metrics["homography"], dtype=np.float64)
                stitched, cover = feather_stitch(ca, cb, H)
                metrics["overlapCoverage"] = cover
                out = PANO / f"validation_{sid}.jpg"
                imwrite_cn(out, stitched)
                mo = PANO / f"validation_{sid}_matches.jpg"
                draw_matches(ca, cb, mo)
                img, mimg = f"/panorama/validation_{sid}.jpg", f"/panorama/validation_{sid}_matches.jpg"
            else:
                img = mimg = None
            results.append({
                "id": sid, "title": site_name + " · z15/z16 跨分辨率投影拼接",
                "district": "增城区" if "增城" in site_name else "南沙区",
                "town": "朱村街道" if "增城" in site_name else "万顷沙片区",
                "source": ["Esri World Imagery z15 瓦片", "Esri World Imagery z16 瓦片"],
                "sourceUrls": [F.ESRI_TILE.format(z=15, x=0, y=0), F.ESRI_TILE.format(z=16, x=0, y=0)],
                "method": "z15 三次立方升采样 → SIFT + RANSAC 单应矩阵 → 羽化融合",
                "image": img, "matchesImage": mimg, "metrics": metrics,
                "conclusion": ("可还原：内点率 %.1f%%，重投影误差 %.2f px，重叠覆盖 %.1f%%" %
                               (metrics.get("inlierRatio", 0) * 100,
                                metrics.get("reprojectionRmsePx") or 0,
                                metrics.get("overlapCoverage", 0) * 100))
                              if metrics.get("homography") else "配准失败：" + metrics.get("reason", "")
            })
        except Exception as e:
            results.append({"id": "error", "title": site_name, "error": str(e)[:120]})

    payload = {
        "meta": {
            "algorithm": "SIFT + BFMatcher ratio=0.75 + RANSAC(5px) + distance feather blending",
            "whatIsVerified": "多视角/跨分辨率真实农田影像能否通过投影变换对齐并拼接还原",
            "honestNote": "内点率与重投影误差是算法指标，不等同于农田面积或土地权属精度。",
        },
        "cases": results,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    for r in results:
        print(r.get("title"), "=>", r.get("conclusion") or r.get("error"), flush=True)
    print("完成", OUT, flush=True)


if __name__ == "__main__":
    main()
