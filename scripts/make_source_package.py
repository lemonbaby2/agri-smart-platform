"""输出 Win 端全量源码包（含 Android 工程、固件、前端、后端、脚本、文档）。

排除运行时大二进制（exe/jar/apk/zip/node_modules/build 产物），只留可复现源码。
用法: python scripts/make_source_package.py 1.0.33
"""
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'installer'
VERSION = sys.argv[1] if len(sys.argv) > 1 else '1.0.33'

SKIP_DIRS = {
    'node_modules', '.git', 'target', 'build', '.gradle', '.idea', '__pycache__',
    '.workbuddy', '.vite', 'logs', 'data', 'runtime', '_tools',
}
# 前缀只作用于目录名，不作用于文件名（否则 model.py 会被误杀）
SKIP_DIR_PREFIX = ('dist', 'release', 'debug', '.venv', 'venv', '_stale',
                   'split', 'gitee_split', 'model', 'models', 'backup',
                   'static-old', 'static-stale', 'textures')
SKIP_EXT = {'.exe', '.jar', '.apk', '.zip', '.pyc', '.log', '.class', '.so',
            '.dll', '.pdb', '.onnx', '.pb', '.pth', '.pt', '.whl', '.pyd',
            '.mp4', '.avi', '.db', '.sqlite', '.gz', '.7z', '.rar', '.bin',
            '.part-aa', '.part-ab', '.part-ac', '.part-ad', '.part-ae'}


def skip(path: Path):
    rel = path.relative_to(ROOT)
    parts = rel.parts
    if set(parts) & SKIP_DIRS:
        return True
    for d in parts[:-1]:
        if d.startswith(SKIP_DIR_PREFIX):
            return True
    # installer/ 子目录全是历史 exe / 分片(.part-aa) / 旧 zip，
    # 单个分片 94MB × 几十个，曾把源码包撑到 4.4GB。全部排除，
    # 只需保留根目录的 installer.iss 构建脚本。
    if parts and parts[0] == 'installer' and len(parts) > 1:
        return True
    if '.part-' in path.name:
        return True
    if path.suffix.lower() in SKIP_EXT:
        return True
    return False


def main():
    target = OUT / ('AgriSmartPlatform-src-%s.zip' % VERSION)
    n = 0
    total = 0
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for p in sorted(ROOT.rglob('*')):
            if not p.is_file() or skip(p):
                continue
            rel = p.relative_to(ROOT).as_posix()
            try:
                z.write(p, rel)
                n += 1
                total += p.stat().st_size
            except (PermissionError, OSError):
                pass
    print('源码包:', target)
    print('文件数:', n, ' 原始大小: %.1f MB' % (total / 1e6),
          ' 压缩后: %.1f MB' % (target.stat().st_size / 1e6))
    # 抽查关键文件
    with zipfile.ZipFile(target) as z:
        names = z.namelist()
        for key in ['frontend/src/views/GreenhouseLink.vue',
                    'frontend/android/app/src/main/java/com/bangbangagro/app/plugins/BtSppPlugin.java',
                    'backend/src/main/java/com/farmland/intel/controller/GreenhouseGatewayController.java',
                    'firmware/esp32_gateway/esp32_gateway.ino',
                    'scripts/verify_install.py']:
            print(('  OK  ' if key in names else '  MISS') + ' ' + key)


if __name__ == '__main__':
    main()
