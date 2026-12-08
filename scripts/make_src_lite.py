#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从完整源码包生成 Gitee 精简版：保留全部代码/文档，剔除大体积二进制资源。"""
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "installer" / "AgriSmartPlatform-src-1.0.34.zip"
DST = ROOT / "installer" / "AgriSmartPlatform-src-1.0.34-lite.zip"

# Gitee 附件配额仅 1GB，exe 已占 702MB。源码包只保留「代码 + 文档 + 配置」，
# 剔除全部图片/3D 模型/视频/卫星影像（完整版含全部资源，在 GitHub Release）。
DROP_DIRS = (
    "/docs/shots/", "/static/satellite/", "/public/", "/knowledge/",
)
DROP_EXT = (
    ".glb", ".gltf", ".mp4", ".webm", ".png", ".jpg", ".jpeg",
    ".gif", ".webp", ".bmp", ".ico", ".pdf", ".docx",
)
MAX_RESIZE = 0
IMG_EXT = ()

kept = dropped = 0
with zipfile.ZipFile(SRC) as zin, zipfile.ZipFile(DST, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
    for item in zin.infolist():
        name = item.filename
        low = name.lower()
        drop = any(d in low for d in DROP_DIRS) or low.endswith(DROP_EXT)
        if low.endswith(IMG_EXT) and item.file_size > MAX_RESIZE:
            drop = True
        if drop:
            dropped += 1
            continue
        zout.writestr(item, zin.read(name))
        kept += 1

print("kept=%d dropped=%d size=%.1f MB" % (kept, dropped, DST.stat().st_size / 1048576))
print(DST)
