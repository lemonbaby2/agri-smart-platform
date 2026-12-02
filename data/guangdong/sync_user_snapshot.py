# -*- coding: utf-8 -*-
"""把云端注册账号快照同步回仓库，保证重新发布后用户账号不丢。

云端 WorkBuddy 沙箱每次发布都会重建 SQLite；sys_user 里用户自己注册的账号
如果只存在沙箱内，发布一次就清空。本脚本从线上只读接口导出账号（含 PBKDF2
哈希，不含明文密码），写入 cloud/data/user_snapshot.json 随仓库提交；
云端 app.py 启动时用 restore_users_from_snapshot() 自动恢复。

用法：
  python data/guangdong/sync_user_snapshot.py            # 从线上拉取
  python data/guangdong/sync_user_snapshot.py --local    # 从本地 SQLite 导出
"""
import argparse
import json
import sqlite3
import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "cloud" / "data" / "user_snapshot.json"
LOCAL_DB = ROOT / "cloud" / "data" / "agri.db"
CLOUD = "https://brics-agent-prep.app.workbuddy.host"
SHARECODE = "QQTKP5VRM6"
COLS = ("id", "username", "password", "nickname", "role", "avatar_url",
        "security_question", "security_answer", "create_time")


def fetch_cloud():
    s = requests.Session()
    s.trust_env = False  # 7890 坏代理，直连实测可达
    # token 放路径段：WorkBuddy 网关会吞掉 query 里的 sharecode，但保留路径段
    r = s.get(CLOUD + "/community/user-snapshot/" + SHARECODE, timeout=25)
    r.raise_for_status()
    data = r.json()
    if str(data.get("code")) != "200":
        raise RuntimeError(data.get("msg") or "导出失败")
    return data["data"]["users"]


def fetch_local():
    con = sqlite3.connect(LOCAL_DB)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            "SELECT " + ",".join(COLS) + " FROM sys_user ORDER BY id").fetchall()
        return [dict(r) for r in rows]
    finally:
        con.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--local", action="store_true", help="从本地 SQLite 导出而非线上")
    args = ap.parse_args()
    try:
        users = fetch_local() if args.local else fetch_cloud()
    except Exception as e:
        print("WARN 账号快照导出失败：" + repr(e), flush=True)
        return 1
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"version": 1, "users": users}, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    print("账号快照已写入", OUT, "账号数", len(users), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
