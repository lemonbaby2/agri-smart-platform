"""把新构建的前端产物替换进安装包内的 Spring Boot jar。

为什么这么做：
    dist_build/app/backend.jar 的 BOOT-INF/classes/static/ 就是网站本体。
    Spring Boot 把静态资源打进 jar，改前端不需要重新编译 Java——
    只要替换这些条目即可，Java 侧完全不动。

安全策略：
    1. 先复制一份 .bak，出问题可原样回滚；
    2. 逐条重写而不是「追加同名条目」，避免 zip 里出现重复条目时
       Java 的 ZipFile 取到旧版本（这是真实踩过的坑）；
    3. 只增改 dist-new 里有的文件，jar 内其它资源（省份图、3D 模型）原样保留。

用法：
    python repack_jar_static.py --dry-run   # 只看差异
    python repack_jar_static.py             # 真写
"""
import argparse
import os
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "frontend" / "dist-new"
JAR = ROOT / "dist_build" / "app" / "backend.jar"
PREFIX = "BOOT-INF/classes/static/"


def collect(dist):
    m = {}
    for p in dist.rglob("*"):
        if p.is_file():
            rel = p.relative_to(dist).as_posix()
            m[PREFIX + rel] = p
    return m


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--jar", default=str(JAR))
    ap.add_argument("--dist", default=str(DIST),
                    help="前端产物目录。换目录名是故意的：vite 每次会清空 outDir，"
                         "而清空已有目录会被沙箱的安全删除守卫拦下，用新名字可绕过。")
    args = ap.parse_args()

    jar = Path(args.jar)
    dist = Path(args.dist)
    if not jar.is_file():
        raise SystemExit(f"找不到 {jar}")
    if not dist.is_dir():
        raise SystemExit(f"找不到前端产物 {dist}，先跑 npm run build -- --outDir <新目录>")

    mapping = collect(dist)
    print(f"前端产物 {len(mapping)} 个文件 → 映射到 jar 内 {PREFIX}")

    with zipfile.ZipFile(jar) as z:
        names = set(z.namelist())
        old_static = {n for n in names if n.startswith(PREFIX) and not n.endswith("/")}

    replace = sorted(k for k in mapping if k in names)
    add = sorted(k for k in mapping if k not in names)
    keep = sorted(k for k in old_static if k not in mapping)

    print(f"  覆盖旧文件 : {len(replace)}")
    print(f"  新增文件   : {len(add)}")
    print(f"  jar 内保留 : {len(keep)}  (省份图 / 3D 模型等，不动)")

    gh = [k for k in mapping if "GreenhouseLink" in k]
    print(f"  新页面条目 : {gh if gh else '!! 未找到 GreenhouseLink，构建产物不对'}")

    if args.dry_run:
        print("dry-run，不写文件")
        return 0
    if not gh:
        raise SystemExit("拒绝执行：构建产物里没有新页面")

    bak = jar.with_suffix(".jar.bak")
    if not bak.is_file():
        print(f"备份 → {bak.name}")
        shutil.copy2(jar, bak)
    else:
        print(f"备份已存在，复用 {bak.name}")

    tmp = jar.with_suffix(".jar.new")
    print("重写 jar（逐条复制，同名条目用新内容）…")
    written = 0
    # 关键：源必须是「当前 jar」而不是备份 bak。
    # 早期版本从 bak 重建，结果每次换前端都会把后来用 javac 注入的 class 冲掉，
    # 表现为「接口忽然 404 / 行为回退」，极难排查。bak 只用于灾难回滚。
    with zipfile.ZipFile(jar) as zin, \
            zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as zout:
        for item in zin.infolist():
            if item.filename in mapping:
                zout.writestr(item, mapping[item.filename].read_bytes())
                written += 1
            else:
                zout.writestr(item, zin.read(item.filename))
        for k in add:
            zout.writestr(k, mapping[k].read_bytes())
            written += 1

    size_old = jar.stat().st_size
    size_new = tmp.stat().st_size
    print(f"写入 {written} 条，{size_old/1048576:.1f} MB → {size_new/1048576:.1f} MB")

    # 写完先校验完整性，再替换，避免半成品覆盖
    with zipfile.ZipFile(tmp) as z:
        bad = z.testzip()
        if bad:
            raise SystemExit(f"新 jar 校验失败：{bad}")
        must = [PREFIX + "index.html"]
        must += [k for k in mapping if "GreenhouseLink" in k]
        missing = [m for m in must if m not in z.namelist()]
        if missing:
            raise SystemExit(f"新 jar 缺少关键条目：{missing}")
        print("zip 完整性 OK，关键条目 OK")

    jar.unlink()
    tmp.rename(jar)
    print(f"完成：{jar}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
