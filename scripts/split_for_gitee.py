#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 1.0.34 的大交付物切成 90MB 分卷，并写合并说明（Gitee 单附件 100MB 限制）。"""
from pathlib import Path
import hashlib

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "installer" / "split_1.0.34"
OUT.mkdir(parents=True, exist_ok=True)
CHUNK = 90 * 1024 * 1024

SOURCES = [
    ROOT / "installer" / "AgriSmartPlatform-Setup-1.0.34.exe",
    ROOT / "installer" / "AgriSmartPlatform-src-1.0.34.zip",
]

for src in SOURCES:
    count = 0
    sha = hashlib.sha256()
    with src.open("rb") as f:
        while True:
            block = f.read(CHUNK)
            if not block:
                break
            sha.update(block)
            part = OUT / (src.name + ".part-%02d" % count)
            part.write_bytes(block)
            count += 1
    print("%s -> %d parts" % (src.name, count))
    print("  sha256=%s" % sha.hexdigest())

note = """帮帮农智慧农业平台 1.0.34 交付物（Gitee Release）
=================================================
新增：Android 原生经典蓝牙 SPP 通道，直连 BT04A/HC-05。
修复：Web 端 BtSpp 插件误调用、开机自启失效、升级覆盖数据库。

【文件清单】
- AgriSmartPlatform-Setup-1.0.34.exe.part-*  Windows 安装包分卷（90MB/卷）
- AgriSmartPlatform-src-1.0.34.zip.part-*    全量源码包分卷（90MB/卷）
- app-release.apk                            安卓 APK（含原生 SPP，已签名）
- qr-install-page.png / qr-apk-direct.png    扫码安装二维码
- 蓝牙大棚_技术融合全景分析.md                技术融合分析文档

【合并】Windows CMD（在本目录执行）：
  copy /b AgriSmartPlatform-Setup-1.0.34.exe.part-* AgriSmartPlatform-Setup-1.0.34.exe
  copy /b AgriSmartPlatform-src-1.0.34.zip.part-* AgriSmartPlatform-src-1.0.34.zip

【合并】Linux / macOS：
  cat AgriSmartPlatform-Setup-1.0.34.exe.part-* > AgriSmartPlatform-Setup-1.0.34.exe
  cat AgriSmartPlatform-src-1.0.34.zip.part-* > AgriSmartPlatform-src-1.0.34.zip

【SHA256 校验】完整值见 installer/latest.json。合并后校验：
  certutil -hashfile 文件名 SHA256   (Windows)
  sha256sum 文件名                  (Linux)

完整安装包亦可在 GitHub Release 下载：
  https://github.com/lemonbaby2/agri-smart-platform/releases/tag/v1.0.34
"""
(OUT / "README-合并说明.txt").write_text(note, encoding="utf-8")
print("note written:", OUT / "README-合并说明.txt")
