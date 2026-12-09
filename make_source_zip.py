# -*- coding: utf-8 -*-
"""把工程源码打成可分发的 zip（排除构建产物与运行时）。"""
import os, zipfile
from pathlib import Path

ROOT = Path(r"E:\现代信息\agri-smart-platform")
# E 盘安装目录历史发布物较多且已写满，完整包输出到 D 盘交付目录
OUT = Path(r"D:\AgriSmartPlatform-delivery\AgriSmartPlatform-src-1.0.38-full.zip")
OUT.parent.mkdir(parents=True, exist_ok=True)

# 明确纳入的顶层项
INCLUDE_FILES = [
    "README.md", "BUILD.md", "installer.iss", "start_all.bat",
    "make_source_zip.py", "verify_community.py", "verify_presence.py",
    "shot_community.py", "make_plan_excel.py", "verify_all_pages.py",
    "verify_site.py", "verify_register.py", "verify_register_host.py",
    "verify_public.py", "verify_public_diag.py", "verify_host.py",
    "verify_mobile_entry.py", "verify_fruitdetect_fix.py",
    "public-entry/index.html",
    "backend/pom.xml",
    "frontend/package.json", "frontend/package-lock.json",
    "frontend/vite.config.js", "frontend/vue.config.js", "frontend/babel.config.js",
    "frontend/index.html", "frontend/.env.production", "frontend/.env.example",
    "frontend/capacitor.config.ts", "frontend/.env.capacitor",
    "vision/requirements.txt",
]
INCLUDE_DIRS = [
    ("backend/src/main/java", "backend/src/main/java"),
    ("backend/src/main/resources", "backend/src/main/resources"),
    ("frontend/src", "frontend/src"),
    ("frontend/public", "frontend/public"),
    ("frontend/public-app", "frontend/public-app"),
    ("frontend/android", "frontend/android"),
    ("knowledge", "knowledge"),
    ("data/test_samples", "data/test_samples"),
    ("data/guangdong", "data/guangdong"),
    ("docs", "docs"),
    ("dist_build/scripts", "deploy/scripts"),
    ("desktop", "desktop"),
    ("dist_build/app/desktop", "deploy/desktop"),
    ("dist_build/conf", "deploy/conf"),
    ("vision/model_onnx", "vision/model_onnx"),
    ("cloud", "cloud"),
    # 蓝牙硬件侧：STM32 v2 固件 + ESP32 网关（用户要求「全部源代码」必须含）
    ("firmware", "firmware"),
    # 手机端：最终 APK、扫码安装页、二维码、安装服务脚本
    ("installer/mobile", "installer/mobile"),
    # 构建/验收/发布脚本（APK 构建、虚拟蓝牙、Gitee 上传均在此）
    ("scripts", "scripts"),
]
VISION_PY = ["diagnosis_service.py", "onnx_engine.py", "export_onnx.py",
             "verify_onnx.py", "run_server.py", "train_corn_agml.py",
             "detect_tools.py", "api_server.py", "daily_weight_iteration.py"]

SKIP_DIR_NAMES = {"__pycache__", "node_modules", ".git", "target", "dist", ".venv",
                  ".gradle", ".idea"}
SKIP_SUFFIX = {".pyc", ".pyo", ".log", ".pid", ".err", ".map"}

# resources 里的 static 是前端构建产物，源码包不要；
# cloud/webapp 同理（由 frontend 构建产出），cloud/data 是运行时 SQLite
SKIP_REL = {"backend/src/main/resources/static",
            "cloud/webapp",
            "cloud/webapp-old-1130",
            "cloud/data",
            # App 构建产物与本地专用文件
            "frontend/dist-app",
            "frontend/dist-app-old-1130",
            "frontend/dist-old-1130",
            "frontend/android/app/build",
            "frontend/android/build",
            "frontend/android/capacitor-cordova-android-plugins/build",
            "frontend/android/local.properties",
            # 签名密钥不进源码包，单独保管（见 docs/App打包与蓝牙说明.md）
            "frontend/android/agri-release.keystore",
            "frontend/android/gradle-build.log",
            "frontend/android/gradle-build2.log",
            "frontend/android/gradle-release.log"}


def should_skip(rel_posix: str, name: str) -> bool:
    parts = rel_posix.split("/")
    if any(p in SKIP_DIR_NAMES for p in parts):
        return True
    for s in SKIP_REL:
        if rel_posix == s or rel_posix.startswith(s + "/"):
            return True
    if Path(name).suffix.lower() in SKIP_SUFFIX:
        return True
    return False


def add_file(zf: zipfile.ZipFile, src: Path, arc: str):
    zf.write(src, arc)


def main():
    n_file = 0
    raw = 0
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel in INCLUDE_FILES:
            p = ROOT / rel
            if p.exists():
                add_file(zf, p, f"agri-smart-platform/{rel}")
                n_file += 1
                raw += p.stat().st_size
        for rel in VISION_PY:
            p = ROOT / "vision" / rel
            if p.exists():
                add_file(zf, p, f"agri-smart-platform/vision/{rel}")
                n_file += 1
                raw += p.stat().st_size
        for src_rel, arc_rel in INCLUDE_DIRS:
            base = ROOT / src_rel
            if not base.exists():
                print(f"  [skip] 不存在 {src_rel}")
                continue
            for dirpath, dirnames, filenames in os.walk(base):
                dirnames[:] = [d for d in dirnames if d not in SKIP_DIR_NAMES]
                for fn in filenames:
                    full = Path(dirpath) / fn
                    rel_in_base = full.relative_to(base).as_posix()
                    arc = f"agri-smart-platform/{arc_rel}/{rel_in_base}"
                    check = f"{src_rel}/{rel_in_base}"
                    if should_skip(check, fn):
                        continue
                    add_file(zf, full, arc)
                    n_file += 1
                    raw += full.stat().st_size

        # 启停脚本（bat 在 dist_build 根，属部署脚本，纳入 deploy/）
        for fn in ["启动智慧农业平台.bat", "停止智慧农业平台.bat",
                   "命令行启动-备用.bat", "公网分享-临时链接.bat"]:
            p = ROOT / "dist_build" / fn
            if p.exists():
                add_file(zf, p, f"agri-smart-platform/deploy/{fn}")
                n_file += 1
                raw += p.stat().st_size
        p = ROOT / "dist_build" / "docs" / "使用说明.txt"
        if p.exists():
            add_file(zf, p, "agri-smart-platform/deploy/使用说明.txt")
            n_file += 1
            raw += p.stat().st_size

    size = OUT.stat().st_size
    print(f"打包完成: {OUT}")
    print(f"  文件数 {n_file}")
    print(f"  原始 {raw/1024/1024:.1f} MB -> 压缩 {size/1024/1024:.1f} MB")


if __name__ == "__main__":
    main()
