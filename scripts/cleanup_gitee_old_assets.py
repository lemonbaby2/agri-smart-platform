#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""删除 Gitee 上过期 Release 的分卷附件，腾出 1GB 配额。

安全约束：
- 只删 v1.0.16 / v1.0.20 且文件名含 .part 的分卷，绝不碰 README/源码自动归档。
- 删除前逐项打印，需显式 --confirm 才真正执行。
"""
import argparse
import json
import re
import subprocess
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = "https://gitee.com/api/v5/repos/li-zipeng123/agri-smart-platform"
TARGET_RELEASES = {1401214: "v1.0.16", 1404113: "v1.0.20"}


def token():
    url = subprocess.check_output(["git", "remote", "get-url", "gitee"], cwd=ROOT, text=True).strip()
    return re.search(r"https://[^:]+:([^@]+)@", url).group(1)


def api(path, tok, method="GET"):
    req = urllib.request.Request(BASE + path + "?access_token=" + tok, method=method)
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read()
        return json.loads(raw) if raw else {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--confirm", action="store_true")
    args = ap.parse_args()
    tok = token()
    for rid, tag in TARGET_RELEASES.items():
        assets = api("/releases/%d/attach_files" % rid, tok)
        parts = [a for a in assets if ".part" in a["name"]]
        print("%s: %d 个分卷待删" % (tag, len(parts)))
        for a in parts:
            print("  id=%s  %s" % (a["id"], a["name"]))
            if args.confirm:
                api("/releases/%d/attach_files/%s" % (rid, a["id"]), tok, method="DELETE")
                print("    DELETED")
    if not args.confirm:
        print("\n[dry-run] 加 --confirm 才真正删除")


if __name__ == "__main__":
    main()
