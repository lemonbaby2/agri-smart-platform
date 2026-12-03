# -*- coding: utf-8 -*-
"""广州四区农田数据每日自动更新流水线（抓取 → 验证 → 入库 → 同步 → 推 Gitee）。

聚焦：黄埔区 / 增城区 / 番禺区 / 南沙区（另保留广州 11 区与学校周边作对照）。

单轮步骤：
  1. fetch_township_evidence.py     Esri 真彩色影像 + Open-Meteo 气象 + 搜狗实景 + 百度地名核验
  2. validate_projection_stitch.py  SIFT/RANSAC 投影拼接验证（真实地面照片 + 跨分辨率卫星）
  3. seed_township_local.py         本地 MariaDB（软失败：未启动服务不阻断）
  4. seed_cloud_township.py         云端 SQLite（只覆盖自建表）
  5. sync_township_static.py        前端 dist / 安装版 / 云端 webapp 静态资源
  6. public-entry/sync_assets.py    公网入口（GitHub Pages）静态资源
  7. git commit + push              主仓库 → Gitee；公网入口 → GitHub（软失败）

用法：
  python data/guangdong/daily_farm_pipeline.py --rounds 1
  python data/guangdong/daily_farm_pipeline.py --rounds 3
  python data/guangdong/daily_farm_pipeline.py --skip-fetch     # 只重跑入库/同步/推送
"""
import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GD = ROOT / "data" / "guangdong"
LOGS = GD / "logs"
LOG = LOGS / "daily_pipeline.log"
STATUS = GD / "pipeline_status.json"
PY = sys.executable
CST = timezone(timedelta(hours=8))


def log(msg):
    line = "[" + datetime.now(CST).strftime("%Y-%m-%d %H:%M:%S") + "] " + str(msg)
    print(line, flush=True)
    try:
        LOGS.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
        if LOG.stat().st_size > 2_000_000:
            tail = LOG.read_text(encoding="utf-8", errors="replace")[-1_000_000:]
            LOG.write_text(tail, encoding="utf-8")
    except Exception:
        pass


def run(cmd, cwd=ROOT, timeout=7200):
    try:
        p = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        return False, "执行超时 %ss" % timeout
    except Exception as e:
        return False, repr(e)
    out = (p.stdout or "").strip()
    err = (p.stderr or "").strip()
    if out:
        log(out[-6000:])
    if p.returncode:
        return False, (err or out)[-2500:]
    return True, ""


def git_publish(repo, remote, branch, label, soft=False, direct=False):
    """direct=True 时清空代理走直连（GitHub 在本机 7890 坏代理下不可达，直连实测可达）。"""
    def git(*args):
        cmd = ["git", "-c", "http.proxy=", "-c", "https.proxy=", *args] if direct else ["git", *args]
        env = os.environ.copy()
        if direct:
            for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
                env.pop(k, None)
        return subprocess.run(cmd, cwd=str(repo), env=env, capture_output=True, text=True,
                              encoding="utf-8", errors="replace")

    p = git("status", "--porcelain")
    if p.returncode:
        return False, "git status 失败: " + (p.stderr or "")[:300]
    if not p.stdout.strip():
        log(label + "：无变更，跳过提交")
        return True, ""
    msg = "auto: 广州四区农田数据更新 " + datetime.now(CST).strftime("%Y-%m-%d %H:%M:%S")
    for args in (("add", "-A"), ("commit", "-m", msg), ("push", remote, branch)):
        p = git(*args)
        err = (p.stderr or p.stdout or "").strip()
        if p.returncode:
            detail = label + " " + args[0] + " 失败: " + err[:800]
            log(("WARN " if soft else "ERROR ") + detail)
            return soft, detail
        if err:
            log(err[-1200:])
    log(label + "：已提交并推送 " + remote + "/" + branch)
    return True, ""


def collect_summary():
    summary = {}
    try:
        m = json.loads((GD / "township_evidence.json").read_text(encoding="utf-8"))
        summary["fetchedAt"] = m.get("meta", {}).get("fetchedAt")
        summary["scope"] = m.get("meta", {}).get("scope")
        summary["townships"] = len(m.get("townships") or [])
        summary["panoramas"] = len(m.get("panoramas") or [])
        summary["byDistrict"] = {}
        for t in m.get("townships") or []:
            d = t.get("district")
            summary["byDistrict"][d] = summary["byDistrict"].get(d, 0) + 1
    except Exception as e:
        summary["error"] = repr(e)
    try:
        v = json.loads((GD / "stitch_validation.json").read_text(encoding="utf-8"))
        items = v.get("results") or v.get("cases") or []
        summary["stitchCases"] = len(items)
        summary["stitch"] = [
            {"id": x.get("id"), "inlierRatio": (x.get("metrics") or {}).get("inlierRatio"),
             "rmsePx": (x.get("metrics") or {}).get("reprojectionRmsePx")}
            for x in items
        ]
    except Exception:
        summary["stitchCases"] = 0
    return summary


def write_status(started, rounds_done, results, ok):
    status = {
        "startedAt": started,
        "finishedAt": datetime.now(CST).isoformat(timespec="seconds"),
        "rounds": rounds_done,
        "success": ok,
        "summary": collect_summary(),
        "results": results,
    }
    STATUS.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    log("状态已写入 " + str(STATUS))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=1, help="连续执行的完整轮数")
    ap.add_argument("--skip-fetch", action="store_true", help="跳过抓取，仅重跑入库/同步/推送")
    args = ap.parse_args()
    rounds = max(1, args.rounds)

    started = datetime.now(CST).isoformat(timespec="seconds")
    log("=" * 68)
    log("流水线启动 rounds=%d skipFetch=%s" % (rounds, args.skip_fetch))
    all_results = []
    overall_ok = True
    done = 0

    for r in range(1, rounds + 1):
        r_started = datetime.now(CST).isoformat(timespec="seconds")
        log("---- 第 %d/%d 轮开始 ----" % (r, rounds))
        results = []
        steps = []
        if not args.skip_fetch:
            steps.append(("抓取四区农田证据", [PY, str(GD / "fetch_township_evidence.py")], False, 7200))
            steps.append(("投影拼接验证", [PY, str(GD / "validate_projection_stitch.py")], False, 3600))
            # 卫星实景：查最近 Sentinel-2 过境 + 抓 Esri 高清瓦片 + CNN 超分增强
            steps.append(("卫星实景·最近过境", [PY, str(GD / "fetch_live_satellite.py")], True, 1800))
            # 近村实景拼接：OSM 定位校园 12 km 内 farmland/orchard/water，逐块抓 z19 拼图
            steps.append(("近村实景拼接", [PY, str(GD / "stitch_nearby_villages.py")], True, 1800))
        steps += [
            ("灌入本地 MariaDB", [PY, str(GD / "seed_township_local.py")], True, 600),
            ("刷新云端 SQLite", [PY, str(GD / "seed_cloud_township.py")], False, 300),
            # 账号与好友已迁到托管云数据库（app_user / app_friend_request / app_friendship），
            # 不再依赖沙箱内的 SQLite，也就不需要再同步账号快照了。
            ("重建前端并同步云端 webapp", [PY, str(GD / "sync_frontend_build.py")], True, 1800),
            ("同步前端/安装版静态资源", [PY, str(GD / "sync_township_static.py")], False, 600),
            ("同步公网入口静态资源", [PY, str(ROOT / "public-entry" / "sync_assets.py")], False, 600),
            # 安装包：版本号自增 + 源码 zip（+ 有 ISCC 时编译 exe），产物落 installer/
            ("重建安装包", [PY, str(GD / "build_installer.py")], True, 3600),
        ]
        for name, cmd, soft, timeout in steps:
            t0 = time.time()
            ok, err = run(cmd, timeout=timeout)
            results.append({"step": name, "ok": ok, "soft": soft,
                            "seconds": round(time.time() - t0, 1), "error": err[:600]})
            log("%s %s (%.1fs)" % ("OK  " if ok else "FAIL", name, time.time() - t0))
            if not ok and not soft:
                break

        hard_ok = all(x["ok"] or x["soft"] for x in results)
        if hard_ok:
            ok1, err1 = git_publish(ROOT, "gitee", "main", "主仓库→Gitee", soft=False)
            ok2, err2 = git_publish(ROOT / "public-entry", "origin", "main", "公网入口→GitHub",
                                    soft=True, direct=True)
            results += [
                {"step": "推送 Gitee", "ok": ok1, "soft": False, "seconds": 0, "error": err1[:600]},
                {"step": "推送 GitHub Pages 入口", "ok": ok2, "soft": True, "seconds": 0, "error": err2[:600]},
            ]
            hard_ok = ok1
        else:
            results.append({"step": "推送 Gitee", "ok": False, "soft": False,
                            "seconds": 0, "error": "前置步骤失败，未推送"})

        done += 1
        round_ok = hard_ok
        overall_ok = overall_ok and round_ok
        all_results.append({"round": r, "startedAt": r_started, "ok": round_ok, "steps": results})
        write_status(started, done, all_results, overall_ok)
        log("---- 第 %d/%d 轮结束 success=%s ----" % (r, rounds, round_ok))

    log("流水线结束 success=%s rounds=%d" % (overall_ok, done))
    return 0 if overall_ok else 1


if __name__ == "__main__":
    sys.exit(main())
