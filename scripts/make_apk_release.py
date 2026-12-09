"""手机 APK 发布包：拷贝 APK + 生成扫码安装页 + 两个二维码。

用法：
  python scripts/make_apk_release.py                 # 自动探测局域网 IP
  python scripts/make_apk_release.py --host 10.70.102.210
  python scripts/make_apk_release.py --host 10.70.102.210 --port 18081

产物：
  installer/mobile/app-release.apk
  installer/mobile/index.html          扫码后打开的安装页
  installer/mobile/qr-install-page.png 二维码 → 安装页
  installer/mobile/qr-apk-direct.png   二维码 → APK 直链
  installer/mobile/serve_install.py    一键起 HTTP 服务
"""
import argparse
import ipaddress
import re
import shutil
import socket
from pathlib import Path

import qrcode

ROOT = Path(__file__).resolve().parent.parent
APK_SRC = ROOT / 'frontend/android/app/build/outputs/apk/release/app-release.apk'
OUT = ROOT / 'installer/mobile'


def detect_host():
    """优先取 10.x / 192.168.x 的实体网卡地址，跳过 WSL/VMware/Tailscale。"""
    candidates = []
    try:
        import subprocess
        txt = subprocess.check_output(['ipconfig'], text=True, encoding='gbk', errors='ignore')
        blocks = re.split(r'\n\s*\n', txt)
        for b in blocks:
            if re.search(r'WSL|VMware|Tailscale|虚拟|Loopback', b, re.I):
                continue
            for m in re.finditer(r'IPv4\s+地址[ .]*:?\s*([\d.]+)', b):
                candidates.append(m.group(1))
            for m in re.finditer(r'IPv4 Address[ .]*:?\s*([\d.]+)', b):
                candidates.append(m.group(1))
    except Exception:
        pass
    for ip in candidates:
        try:
            a = ipaddress.ip_address(ip)
        except ValueError:
            continue
        if a.is_private and not ip.startswith('169.254'):
            return ip
    # 兜底：UDP 连外部地址拿本机出口 IP（不真发包）
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('223.5.5.5', 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return '127.0.0.1'


def make_qr(url, path, caption):
    qr = qrcode.QRCode(version=None, error_correction=qrcode.constants.ERROR_CORRECT_H,
                       box_size=10, border=3)
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color='#0f766e', back_color='white')
    img.save(path)
    print('  QR:', path.name, '->', url, '(', caption, ')')


def html(host, port, apk_name, version='1.0.38'):
    apk_url = 'http://%s:%d/%s' % (host, port, apk_name)
    page_url = 'http://%s:%d/' % (host, port)
    qr_page = 'data:image/png;base64,' + __import__('base64').b64encode(
        (OUT / 'qr-install-page.png').read_bytes()).decode()
    return '''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1">
<title>帮帮农智慧农业平台 · 手机端安装</title>
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;
 background:linear-gradient(160deg,#ecfdf5 0%%,#f8fafc 45%%,#eef2ff 100%%);min-height:100vh;
 color:#0f172a;padding:24px 18px 48px}
.wrap{max-width:620px;margin:0 auto}
.hero{background:linear-gradient(135deg,#0f766e,#115e59);color:#fff;border-radius:20px;
 padding:26px 24px;box-shadow:0 12px 32px rgba(15,118,110,.25)}
.hero h1{font-size:23px;letter-spacing:.5px}
.hero p{opacity:.85;font-size:13px;margin-top:8px;line-height:1.7}
.badge{display:inline-block;background:rgba(255,255,255,.18);border:1px solid rgba(255,255,255,.3);
 border-radius:999px;padding:3px 11px;font-size:12px;margin-top:12px}
.card{background:#fff;border-radius:18px;padding:22px;margin-top:16px;
 box-shadow:0 6px 22px rgba(15,23,42,.07)}
.card h2{font-size:16px;margin-bottom:14px;color:#0f766e}
.qr{display:block;width:218px;height:218px;margin:6px auto 14px;image-rendering:pixelated}
.btn{display:block;width:100%%;padding:15px;border-radius:12px;text-align:center;
 background:#0f766e;color:#fff;text-decoration:none;font-size:16px;font-weight:700;
 box-shadow:0 6px 16px rgba(15,118,110,.28)}
.btn:active{transform:translateY(1px)}
.url{font-size:11px;color:#64748b;word-break:break-all;text-align:center;margin-top:10px}
ol{padding-left:20px;font-size:14px;line-height:2;color:#334155}
li::marker{color:#0f766e;font-weight:700}
.warn{background:#fffbeb;border-left:4px solid #f59e0b;padding:11px 13px;
 border-radius:8px;font-size:13px;color:#92400e;line-height:1.7;margin-top:12px}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:10px}
.kv{background:#f1f5f9;border-radius:10px;padding:11px;font-size:12px;color:#475569}
.kv b{display:block;color:#0f172a;font-size:14px;margin-top:3px}
.foot{text-align:center;color:#94a3b8;font-size:12px;margin-top:22px}
</style></head><body><div class="wrap">
<div class="hero">
  <h1>🌱 帮帮农智慧农业平台</h1>
  <p>手机端 · 大棚蓝牙接入<br>经典蓝牙 BT04A 直连 + 远程网关双通道</p>
  <span class="badge">Android · v%(version)s · SPP 经典蓝牙版</span>
</div>

<div class="card">
  <h2>① 扫码安装</h2>
  <img class="qr" src="%(qr_page)s" alt="安装二维码">
  <a class="btn" href="%(apk_url)s">📥 点击下载 APK</a>
  <div class="url">%(apk_url)s</div>
  <div class="warn">手机需与电脑在同一局域网（Wi-Fi）。若扫码打不开，确认电脑防火墙放行 %(port)d 端口，或直接用手机浏览器输入上面的地址。</div>
</div>

<div class="card">
  <h2>② 安装步骤</h2>
  <ol>
    <li>扫码或点上方按钮下载 <b>app-release.apk</b></li>
    <li>打开 APK，系统提示「未知来源」时选 <b>仍要安装 / 允许</b></li>
    <li>安装完打开 App，登录（admin / admin123）</li>
    <li>进入「大棚蓝牙接入」→ 选 <b>BT04A 经典蓝牙</b> → 先在系统蓝牙设置里配对 HC-05 / BT04A，再在 App 内点「扫描已配对设备」</li>
    <li>手机需开启 <b>位置权限</b>（Android 12+ 扫蓝牙的硬性要求）与 <b>蓝牙权限</b></li>
  </ol>
</div>

<div class="card">
  <h2>③ 本版新增能力</h2>
  <div class="grid">
    <div class="kv">经典蓝牙 SPP<b>BT04A 直连</b></div>
    <div class="kv">RFCOMM UUID<b>00001101…34FB</b></div>
    <div class="kv">GBK 中文帧<b>原厂固件兼容</b></div>
    <div class="kv">v2 控制帧<b>可读可写</b></div>
  </div>
  <div class="warn">⚠️ 原厂固件只上报、不解析命令（只能看不能控）。要远程控制水泵/风扇，须烧录 <code>firmware/stm32_v2</code> 里的 v2 补丁固件。</div>
</div>

<div class="foot">帮帮农智慧农业平台 · 内测发布页 · %(version)s</div>
</div></body></html>
''' % {'version': version, 'apk_url': apk_url, 'page_url': page_url,
       'qr_page': qr_page, 'port': port}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--host', default=None)
    ap.add_argument('--port', type=int, default=18081)
    ap.add_argument('--version', default='1.0.38', help='安装页展示的版本号')
    a = ap.parse_args()
    host = a.host or detect_host()

    OUT.mkdir(parents=True, exist_ok=True)
    if not APK_SRC.exists():
        raise SystemExit('APK 不存在: %s' % APK_SRC)
    shutil.copy2(APK_SRC, OUT / 'app-release.apk')
    print('  APK:', OUT / 'app-release.apk', '%.1f MB' % ((OUT / 'app-release.apk').stat().st_size / 1e6))

    page_url = 'http://%s:%d/' % (host, a.port)
    apk_url = 'http://%s:%d/app-release.apk' % (host, a.port)
    make_qr(page_url, OUT / 'qr-install-page.png', '安装页')
    make_qr(apk_url, OUT / 'qr-apk-direct.png', 'APK 直链')
    (OUT / 'index.html').write_text(html(host, a.port, 'app-release.apk', a.version), encoding='utf-8')
    print('  安装页:', OUT / 'index.html')

    serve = OUT / 'serve_install.py'
    serve.write_text('''"""手机扫码安装用 HTTP 服务：python serve_install.py [port]"""
import http.server, os, sys
os.chdir(os.path.dirname(os.path.abspath(__file__)))
port = int(sys.argv[1]) if len(sys.argv) > 1 else %d
print('Serving on http://0.0.0.0:%%d' %% port)
http.server.ThreadingHTTPServer(('0.0.0.0', port), http.server.SimpleHTTPRequestHandler).serve_forever()
''' % a.port, encoding='utf-8')
    print('  启动命令: python "%s"' % serve)
    print('  扫码地址:', page_url)


if __name__ == '__main__':
    main()
