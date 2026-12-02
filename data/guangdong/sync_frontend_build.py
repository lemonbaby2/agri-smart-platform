# -*- coding: utf-8 -*-
"""重建前端并同步到云端 webapp（保留 webapp 独有的 .glb 模型与广东证据页）。

frontend/dist 被 .gitignore 忽略，cloud/webapp 随仓库走；所以先 npm run build，
再把 dist 内容覆盖复制到 webapp，保证云端页面与软件内页面是同一份前端。
"""
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"
DIST = FRONTEND / "dist"
WEBAPP = ROOT / "cloud" / "webapp"


def main():
    if not (FRONTEND / "node_modules").is_dir():
        print("WARN frontend/node_modules 缺失，跳过构建（数据同步不受影响）")
        return 0
    npm = shutil.which("npm") or "npm"
    p = subprocess.run([npm, "run", "build"], cwd=str(FRONTEND),
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=1800)
    out = (p.stdout or "").strip()
    if out:
        print(out[-3000:], flush=True)
    if p.returncode:
        print("WARN 前端构建失败：" + (p.stderr or out)[-1200:], flush=True)
        return 1
    if not DIST.is_dir():
        print("WARN 构建未产出 dist，跳过同步", flush=True)
        return 1
    WEBAPP.mkdir(parents=True, exist_ok=True)
    n_file = n_dir = 0
    for item in DIST.iterdir():
        dest = WEBAPP / item.name
        if item.is_dir():
            shutil.copytree(item, dest, dirs_exist_ok=True)
            n_dir += 1
        elif item.is_file():
            shutil.copy2(item, dest)
            n_file += 1
    print("前端已重建并同步到云端 webapp：%d 文件 / %d 目录" % (n_file, n_dir), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
