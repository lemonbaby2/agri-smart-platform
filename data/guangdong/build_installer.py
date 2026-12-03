# -*- coding: utf-8 -*-
"""每日安装包重建：版本号自增 -> 源码 zip -> Inno Setup exe -> 清单.

用法：
    python build_installer.py                # zip + exe（找到 ISCC 时）
    python build_installer.py --skip-exe     # 只出源码 zip
    python build_installer.py --version 1.0.16   # 指定版本，不自动自增

说明：
- installer/ 整个目录在 .gitignore 里，二进制不进 git，避免仓库膨胀；
  这里只在本地生成产物并写 latest.json 清单，供分发与核对。
- 版本号自增只改 installer.iss 的 #define MyAppVersion 和 make_source_zip.py 的 OUT 文件名，
  不动其他构建配置。
"""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ISS = ROOT / "installer.iss"
SRC_ZIP = ROOT / "make_source_zip.py"
INSTALLER_DIR = ROOT / "installer"
MANIFEST = INSTALLER_DIR / "latest.json"
STAGING = ROOT / "dist_build"

ISCC_CANDIDATES = [
    # C:\InnoSetup 是本机最早那份带中文语言包的便携安装，优先用
    Path(r"C:\InnoSetup\ISCC.exe"),
    Path(r"C:\Users\Administrator\AppData\Local\Programs\Inno Setup 6\ISCC.exe"),
    Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
    Path(r"C:\Program Files\Inno Setup 6\ISCC.exe"),
]


def read_version():
    m = re.search(r'#define MyAppVersion "([\d.]+)"', ISS.read_text(encoding="utf-8-sig"))
    if not m:
        raise SystemExit("installer.iss 里没找到 MyAppVersion")
    return m.group(1)


def bump(ver):
    parts = ver.split(".")
    while len(parts) < 3:
        parts.append("0")
    parts[-1] = str(int(parts[-1]) + 1)
    return ".".join(parts)


def write_version(ver):
    txt = ISS.read_text(encoding="utf-8-sig")
    txt = re.sub(r'#define MyAppVersion "[\d.]+"', '#define MyAppVersion "%s"' % ver, txt, count=1)
    ISS.write_text(txt, encoding="utf-8-sig")

    src = SRC_ZIP.read_text(encoding="utf-8")
    src = re.sub(r'AgriSmartPlatform-src-[\d.]+\.zip',
                 'AgriSmartPlatform-src-%s.zip' % ver, src, count=1)
    SRC_ZIP.write_text(src, encoding="utf-8")


def sha256(p, chunk=1 << 20):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def run(cmd, cwd=ROOT, timeout=3600):
    print("+", " ".join(str(c) for c in cmd), flush=True)
    p = subprocess.run([str(c) for c in cmd], cwd=str(cwd), capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=timeout)
    out = ((p.stdout or "") + (p.stderr or "")).strip()
    if out:
        print(out[-3000:], flush=True)
    return p.returncode == 0, out


def find_iscc():
    for c in ISCC_CANDIDATES:
        if c.is_file():
            return c
    w = shutil.which("iscc") or shutil.which("ISCC")
    return Path(w) if w else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default="")
    ap.add_argument("--skip-exe", action="store_true")
    args = ap.parse_args()

    cur = read_version()
    ver = args.version or bump(cur)
    if ver != cur:
        write_version(ver)
    print("安装包版本：%s -> %s" % (cur, ver))

    INSTALLER_DIR.mkdir(exist_ok=True)
    ok, out = run([sys.executable, str(SRC_ZIP)])
    if not ok:
        print("ERROR 源码包生成失败")
        return 1
    zip_path = INSTALLER_DIR / ("AgriSmartPlatform-src-%s.zip" % ver)

    exe_path = None
    iscc = find_iscc()
    if args.skip_exe:
        print("跳过 exe 编译（--skip-exe）")
    elif not iscc:
        print("WARN 未找到 ISCC.exe，跳过 exe 编译（只出源码包）")
    elif not STAGING.is_dir():
        print("WARN 缺少 dist_build 暂存目录，跳过 exe 编译")
    else:
        ok, out = run([iscc, "installer.iss"], timeout=3600)
        cand = INSTALLER_DIR / ("AgriSmartPlatform-Setup-%s.exe" % ver)
        if ok and cand.is_file():
            exe_path = cand
        else:
            print("WARN exe 编译失败，保留源码包")

    files = []
    for p in (zip_path, exe_path):
        if p and p.is_file():
            files.append({"name": p.name, "bytes": p.stat().st_size,
                          "sha256": sha256(p), "path": str(p)})

    manifest = {
        "version": ver,
        "builtAt": time.strftime("%Y-%m-%d %H:%M:%S"),
        "files": files,
        "note": "installer/ 不进 git；此清单只在本机与分发渠道使用。",
    }
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print("清单：%s" % MANIFEST)
    for f in files:
        print("  %-44s %8.1f MB" % (f["name"], f["bytes"] / 1048576.0))
    return 0 if files else 1


if __name__ == "__main__":
    raise SystemExit(main())
