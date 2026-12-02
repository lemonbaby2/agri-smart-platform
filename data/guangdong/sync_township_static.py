# -*- coding: utf-8 -*-
"""把乡镇级证据包同步到安装版、云端版与前端构建产物的静态目录。"""
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "data" / "guangdong"

TARGETS = [
    ROOT / "frontend" / "dist",
    ROOT / "cloud" / "webapp",
    ROOT / "backend" / "src" / "main" / "resources" / "static",
    ROOT / "backend" / "target" / "classes" / "static",
]


def main():
    manifest = BASE / "township_evidence.json"
    if not manifest.is_file():
        raise SystemExit("缺少 township_evidence.json，请先运行 fetch_township_evidence.py")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    for root in TARGETS:
        if not root.is_dir():
            continue
        for name, src in (("township", BASE / "town_images"),
                          ("township-photo", BASE / "town_photos"),
                          ("panorama", BASE / "panoramas")):
            dest = root / name
            # 增量覆盖：不做 rmtree，避免触发批量删除保护，也避免误删既有资源
            shutil.copytree(src, dest, dirs_exist_ok=True)
        shutil.copyfile(manifest, root / "township" / "township_evidence.json")
        val = BASE / "stitch_validation.json"
        if val.is_file():
            shutil.copyfile(val, root / "panorama" / "stitch_validation.json")
        # 安装版前端从 /guangdong 取清单，这里再放一份便于核对
        shutil.copyfile(manifest, root / "township-evidence.json")
        # 卫星实景（最近过境 + 超分增强）整包同步
        sat_src = ROOT / "backend" / "src" / "main" / "resources" / "static" / "satellite"
        if sat_src.is_dir() and (root / "satellite").resolve() != sat_src.resolve():
            shutil.copytree(sat_src, root / "satellite", dirs_exist_ok=True)
        print("synced", root)


if __name__ == "__main__":
    main()
