"""不用 Maven，直接把新增的两个 Java 类编译并注入 Spring Boot fat jar。

背景：
    本机没有 mvn，公网镜像下载的 Maven 全是截断包（archive.apache.org 太慢、
    tuna 已下线旧版本）。但 fat jar 自带完整的 BOOT-INF/lib（133 个依赖），
    把它当作 classpath 就能 javac 编译，等价于 mvn compile，只是省掉了依赖解析。

做什么：
    1. 从 jar 解出 BOOT-INF/classes（已有业务类）和 BOOT-INF/lib（依赖）
    2. javac 编译 GreenhouseGatewayService / GreenhouseGatewayController
    3. 把新 .class 写回 jar 的 BOOT-INF/classes 下（其余条目原样保留）
    4. 校验 jar 完整性 + 关键 class 存在

用法：
    python javac_inject.py            # 编译并注入
    python javac_inject.py --dry-run  # 只编译，不注入
"""
import argparse
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JAR = ROOT / "dist_build" / "app" / "backend.jar"
WORK = Path(r"D:\ghbuild")

SRC_FILES = [
    ROOT / "backend" / "src" / "main" / "java" / "com" / "farmland" / "intel" / "service" / "GreenhouseGatewayService.java",
    ROOT / "backend" / "src" / "main" / "java" / "com" / "farmland" / "intel" / "controller" / "GreenhouseGatewayController.java",
]

WANT_CLASSES = [
    "BOOT-INF/classes/com/farmland/intel/service/GreenhouseGatewayService.class",
    "BOOT-INF/classes/com/farmland/intel/controller/GreenhouseGatewayController.class",
]


def find_javac():
    p = shutil.which("javac")
    if p:
        return p
    for c in Path(r"C:\Program Files\Java"), Path(r"C:\Program Files\Eclipse Adoptium"):
        if c.is_dir():
            for d in c.iterdir():
                cand = d / "bin" / "javac.exe"
                if cand.is_file():
                    return str(cand)
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    javac = find_javac()
    if not javac:
        raise SystemExit("找不到 javac，请确认已装 JDK（当前需要 17+）")
    print("javac:", javac)

    for f in SRC_FILES:
        if not f.is_file():
            raise SystemExit(f"源文件不存在：{f}")
    if not JAR.is_file():
        raise SystemExit(f"jar 不存在：{JAR}")

    if WORK.is_dir():
        shutil.rmtree(WORK, ignore_errors=True)
    (WORK / "boot").mkdir(parents=True, exist_ok=True)

    print("1. 从 jar 解出 classes 与 lib …")
    n_cls = n_lib = 0
    with zipfile.ZipFile(JAR) as z:
        for n in z.namelist():
            if n.startswith("BOOT-INF/classes/") and not n.endswith("/"):
                z.extract(n, WORK / "boot")
                n_cls += 1
            elif n.startswith("BOOT-INF/lib/") and n.endswith(".jar"):
                z.extract(n, WORK / "boot")
                n_lib += 1
    print(f"   classes={n_cls}  lib={n_lib}")

    classes_dir = WORK / "boot" / "BOOT-INF" / "classes"
    lib_dir = WORK / "boot" / "BOOT-INF" / "lib"
    out_dir = WORK / "out"
    out_dir.mkdir(parents=True, exist_ok=True)

    cp = os.pathsep.join([str(classes_dir), str(lib_dir / "*")])
    # -parameters 必须加：Spring 解析 @RequestParam / @RequestHeader 的参数名
    # 靠的是编译期保留 MethodParameters 属性。Maven 的 spring-boot-starter-parent
    # 默认开启，手写 javac 不加就会在运行时抛
    # "Name for argument of type [xx] not specified"。
    cmd = [javac, "-encoding", "UTF-8", "-parameters", "-nowarn",
           "-cp", cp, "-d", str(out_dir)] + [str(f) for f in SRC_FILES]
    print("2. 编译 …")
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.stdout.strip():
        print(p.stdout[-2500:])
    if p.returncode != 0:
        print(p.stderr[-4000:], file=sys.stderr)
        raise SystemExit(f"javac 失败（exit {p.returncode}）")

    produced = sorted(out_dir.rglob("*.class"))
    print(f"   生成 {len(produced)} 个 class：")
    for c in produced:
        print("   ", c.relative_to(out_dir).as_posix())

    if args.dry_run:
        print("dry-run，不注入 jar")
        return 0

    print("3. 注入 jar …")
    tmp = JAR.with_suffix(".jar.inj")
    # 必须跳过将被覆盖的旧 class：zip 允许同名条目并存，但 Java 只读第一个，
    # 不跳过就会出现「改了源码、跑起来还是旧逻辑」的诡异现象。
    new_arc = {"BOOT-INF/classes/" + c.relative_to(out_dir).as_posix() for c in produced}
    with zipfile.ZipFile(JAR) as zin, \
            zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as zout:
        for item in zin.infolist():
            if item.filename in new_arc:
                continue
            zout.writestr(item, zin.read(item.filename))
        for c in produced:
            arc = "BOOT-INF/classes/" + c.relative_to(out_dir).as_posix()
            zout.writestr(arc, c.read_bytes())
            print("   +", arc)

    with zipfile.ZipFile(tmp) as z:
        bad = z.testzip()
        if bad:
            raise SystemExit(f"jar 校验失败：{bad}")
        miss = [w for w in WANT_CLASSES if w not in z.namelist()]
        if miss:
            raise SystemExit(f"缺少关键 class：{miss}")
        print("   完整性 OK，关键 class 齐全")

    size = tmp.stat().st_size
    JAR.unlink()
    tmp.rename(JAR)
    print(f"4. 完成：{JAR}  ({size/1048576:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
