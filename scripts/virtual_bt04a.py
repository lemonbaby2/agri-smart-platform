"""虚拟 BT04A —— 在没有硬件的情况下内测 Win 网页 / APK 的蓝牙链路。

模拟真实 STM32 固件（USER/main.c:603-610）：
  USART2 @ 9600 8N1，每 1.5~3 秒发 3 行 GBK 中文帧
  光照：123Lux\\r\\n  温度：26C\\r\\n  湿度：55%\\r\\n
烧了 v2 固件后还会发 ASCII 的 S, 帧：
  S,123,26,55,1,1,0,0,0,0,100,40,20,50\\n

三种内测模式：
 1. tcp   —— 起 TCP Server（默认 127.0.0.1:9101），手机/网页经串口桥连入
 2. stdout—— 直接往 stdout 打帧，管道给其它程序
 3. http  —— 把帧 POST 到后端 /ble-field/telemetry，直接验证网关链路

用法：
  python scripts/virtual_bt04a.py --mode tcp --port 9101
  python scripts/virtual_bt04a.py --mode http --base http://127.0.0.1:9090
  python scripts/virtual_bt04a.py --mode stdout --frames 10
"""
import argparse
import json
import os
import random
import socket
import sys
import threading
import time
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'cloud'))

FRAME_FIELDS = ['lux', 'soil_temp', 'soil_humi', 'mode', 'led', 'fan', 'pump', 'jdq', 'beep',
                'th_lux', 'th_temp_up', 'th_temp_lo', 'th_humi']


def make_state(tick):
    """造一份有缓慢漂移的假状态，模拟大棚真实变化。"""
    return {
        'lux': 120 + int(60 * abs((tick % 40) / 40.0 - 0.5) * 2),
        'soil_temp': 24 + (tick % 7),
        'soil_humi': 48 + (tick % 11),
        'mode': 1,
        'led': tick % 2,
        'fan': 1 if (tick % 5) == 0 else 0,
        'pump': 0,
        'jdq': 0,
        'beep': 0,
        'th_lux': 100,
        'th_temp_up': 40,
        'th_temp_lo': 20,
        'th_humi': 50,
    }


def gb2312_frames(s):
    """原厂固件帧：GBK 编码 + \\r\\n 结尾。"""
    return [
        ('光照：%dLux\r\n' % s['lux']).encode('gbk'),
        ('温度：%dC\r\n' % s['soil_temp']).encode('gbk'),
        ('湿度：%d%%\r\n' % s['soil_humi']).encode('gbk'),
    ]


def s_frame(s):
    """v2 固件帧：ASCII + \\n 结尾。"""
    vals = [s[k] for k in FRAME_FIELDS]
    return ('S,' + ','.join(str(v) for v in vals) + '\n').encode('ascii')


def parse_command(raw):
    """模拟板端 v2 命令解析，返回被改写的字段。"""
    line = raw.decode('ascii', 'ignore').strip()
    if not line:
        return {}
    s = {}
    if line == 'A':
        s['mode'] = 1
    elif line == 'M':
        s['mode'] = 2
    elif line == 'R':
        s['mode'] = 3
    elif line == '?':
        return {'_query': True}
    elif len(line) == 2 and line[0] in 'LFPHB' and line[1] in '01':
        key = {'L': 'led', 'F': 'fan', 'P': 'pump', 'H': 'jdq', 'B': 'beep'}[line[0]]
        s[key] = int(line[1])
    elif line.startswith('T') and ',' in line:
        name, val = line[1:].split(',', 1)
        key = {'lux': 'th_lux', 'tup': 'th_temp_up', 'tlo': 'th_temp_lo', 'humi': 'th_humi'}.get(name)
        if key and val.isdigit():
            s[key] = int(val)
    return s


def run_tcp(port, interval, v2, frames, device_id):
    clients = []
    lock = threading.Lock()
    state = make_state(0)
    pending = []

    def accept_loop(srv):
        while True:
            try:
                c, addr = srv.accept()
                c.settimeout(0.4)
                print('  [虚拟BT04A] 客户端接入 %s:%d' % addr, flush=True)
                with lock:
                    clients.append(c)
                threading.Thread(target=read_loop, args=(c,), daemon=True).start()
            except OSError:
                break

    def read_loop(c):
        buf = b''
        while True:
            try:
                d = c.recv(1024)
                if not d:
                    break
                buf += d
                while b'\n' in buf:
                    line, buf = buf.split(b'\n', 1)
                    cmd = parse_command(line + b'\n')
                    print('  [虚拟BT04A] ← %s  -> %s' % (line.decode('ascii', 'ignore'), cmd), flush=True)
                    if cmd:
                        with lock:
                            state.update(cmd)
                            pending.append(cmd)
            except socket.timeout:
                continue
            except OSError:
                break
        with lock:
            if c in clients:
                clients.remove(c)

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(('127.0.0.1', port))
    srv.listen(8)
    print('  [虚拟BT04A] TCP 监听 127.0.0.1:%d（BT04A SPP 仿真）' % port, flush=True)
    threading.Thread(target=accept_loop, args=(srv,), daemon=True).start()

    tick = 0
    try:
        while frames == 0 or tick < frames:
            tick += 1
            with lock:
                st = dict(state)
            payload = b''.join(gb2312_frames(st))
            if v2:
                payload += s_frame(st)
            with lock:
                dead = []
                for c in clients:
                    try:
                        c.sendall(payload)
                    except OSError:
                        dead.append(c)
                for c in dead:
                    clients.remove(c)
            print('  [虚拟BT04A] → 帧 #%d  lux=%d temp=%d humi=%d  %d 客户端'
                  % (tick, st['lux'], st['soil_temp'], st['soil_humi'], len(clients)), flush=True)
            time.sleep(interval + random.uniform(-0.15, 0.15))
    except KeyboardInterrupt:
        pass
    finally:
        srv.close()
        print('  [虚拟BT04A] 已停止', flush=True)


def run_stdout(interval, v2, frames):
    tick = 0
    while frames == 0 or tick < frames:
        tick += 1
        st = make_state(tick)
        for line in gb2312_frames(st):
            sys.stdout.buffer.write(line)
            sys.stdout.buffer.flush()
        if v2:
            sys.stdout.buffer.write(s_frame(st))
            sys.stdout.buffer.flush()
        time.sleep(interval)


def run_http(base, interval, v2, frames, device_id):
    import requests
    s = requests.Session()
    s.trust_env = False
    tick = 0
    ok = fail = 0
    while frames == 0 or tick < frames:
        tick += 1
        st = make_state(tick)
        payload = {
            'deviceId': device_id,
            'deviceName': '虚拟BT04A-内测',
            'plotCode': 'VIRT',
            'temperature': st['soil_temp'],
            'humidity': st['soil_humi'],
            'lux': st['lux'],
            'mode': st['mode'],
            'led': st['led'], 'fan': st['fan'], 'pump': st['pump'],
            'jdq': st['jdq'], 'beep': st['beep'],
            'thLux': st['th_lux'], 'thTempUp': st['th_temp_up'],
            'thTempLo': st['th_temp_lo'], 'thHumi': st['th_humi'],
            'raw': s_frame(st).decode('ascii').strip() if v2 else
                   ('光照：%dLux 温度：%dC 湿度：%d%%' % (st['lux'], st['soil_temp'], st['soil_humi'])),
            'source': 'virtual-bt04a', 'transport': 'spp-sim',
        }
        try:
            r = s.post(base.rstrip('/') + '/ble-field/telemetry', json=payload, timeout=5)
            if r.status_code == 200:
                ok += 1
            else:
                fail += 1
            print('  [虚拟BT04A] → #%d HTTP %d  lux=%d temp=%d humi=%d'
                  % (tick, r.status_code, st['lux'], st['soil_temp'], st['soil_humi']), flush=True)
        except Exception as e:
            fail += 1
            print('  [虚拟BT04A] → #%d 失败 %s' % (tick, repr(e)[:80]), flush=True)
        time.sleep(interval)
    print('  [虚拟BT04A] 上报完成：成功 %d / 失败 %d' % (ok, fail), flush=True)
    return fail


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--mode', choices=['tcp', 'stdout', 'http'], default='tcp')
    ap.add_argument('--port', type=int, default=9101, help='tcp 模式监听端口')
    ap.add_argument('--base', default='http://127.0.0.1:9090', help='http 模式后端地址')
    ap.add_argument('--device-id', default='GH-VIRTUAL-BT04A')
    ap.add_argument('--interval', type=float, default=2.0, help='帧间隔秒，原厂是 1.5~3')
    ap.add_argument('--v2', action='store_true', help='额外发 v2 的 S, 帧')
    ap.add_argument('--frames', type=int, default=0, help='发多少帧后退出，0=无限')
    a = ap.parse_args()

    print('=' * 60)
    print(' 虚拟 BT04A · STM32 大棚蓝牙仿真器')
    print(' 模式=%s  帧间隔=%.1fs  v2帧=%s  原厂GBK中文帧=ON'
          % (a.mode, a.interval, 'ON' if a.v2 else 'OFF'))
    print('=' * 60)

    if a.mode == 'tcp':
        run_tcp(a.port, a.interval, a.v2, a.frames, a.device_id)
    elif a.mode == 'stdout':
        run_stdout(a.interval, a.v2, a.frames)
    else:
        return run_http(a.base, a.interval, a.v2, a.frames, a.device_id)
    return 0


if __name__ == '__main__':
    sys.exit(main() or 0)
