#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 1.0.34 全部交付物上传到 Gitee Release（含分卷），支持断点续传。"""
import argparse
import json
import re
import subprocess
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RELEASE_ID = 1425411
OWNER_REPO = "li-zipeng123/agri-smart-platform"
BASE = "https://gitee.com/api/v5/repos/" + OWNER_REPO


def token():
    url = subprocess.check_output(["git", "remote", "get-url", "gitee"], cwd=ROOT, text=True).strip()
    return re.search(r"https://[^:]+:([^@]+)@", url).group(1)


def existing_assets(tok):
    url = "%s/releases/%d?access_token=%s" % (BASE, RELEASE_ID, tok)
    with urllib.request.urlopen(url, timeout=60) as r:
        data = json.load(r)
    return {a["name"]: a for a in data.get("assets", [])}


def upload(path: Path, name: str, tok: str):
    # Gitee asset 上传：multipart/form-data，字段名 file，access_token 走 query
    boundary = "----AgriUpload7f3a"
    # Gitee 附件端点是 /attach_files（不是 GitHub 风格的 /assets）
    url = "%s/releases/%d/attach_files?access_token=%s" % (BASE, RELEASE_ID, tok)
    header = (
        "--%s\r\nContent-Disposition: form-data; name=\"file\"; filename=\"%s\"\r\n"
        "Content-Type: application/octet-stream\r\n\r\n" % (boundary, name)
    ).encode("utf-8")
    tail = ("\r\n--%s--\r\n" % boundary).encode("utf-8")
    data = header + path.read_bytes() + tail
    req = urllib.request.Request(
        url, data=data,
        headers={"Content-Type": "multipart/form-data; boundary=%s" % boundary},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=900) as r:
        return json.load(r)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", help="只上传指定文件名")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    tok = token()
    files = []
    small = [
        ROOT / "installer" / "split_1.0.34" / "README-合并说明.txt",
        ROOT / "installer" / "mobile" / "app-release.apk",
        ROOT / "installer" / "mobile" / "qr-install-page.png",
        ROOT / "installer" / "mobile" / "qr-apk-direct.png",
        ROOT / "docs" / "蓝牙大棚_技术融合全景分析.md",
    ]
    files += [p for p in small if p.exists()]
    files += sorted((ROOT / "installer" / "split_1.0.34").glob("*.part-*"))

    if args.only:
        files = [p for p in files if p.name in args.only]
    if args.dry_run:
        for p in files:
            print("%9.1f MB  %s" % (p.stat().st_size / 1048576, p.name))
        return

    have = existing_assets(tok)
    print("已有附件:", len(have))
    for p in files:
        if p.name in have:
            print("SKIP  %s" % p.name)
            continue
        print("UPLOAD %9.2f MB  %s" % (p.stat().st_size / 1048576, p.name), flush=True)
        for attempt in range(3):
            try:
                res = upload(p, p.name, tok)
                print("  OK id=%s" % res.get("id"), flush=True)
                break
            except Exception as e:
                print("  retry %d: %s" % (attempt + 1, str(e)[:120]), flush=True)
                if attempt == 2:
                    raise


if __name__ == "__main__":
    main()
