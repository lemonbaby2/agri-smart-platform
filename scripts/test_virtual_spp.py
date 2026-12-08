"""虚拟 BT04A 的 SPP 客户端内测：连上 → 收 GBK 帧 → 下发命令 → 验证状态变化。"""
import socket
import subprocess
import sys
import time

HOST, PORT = '127.0.0.1', 9101
SCRIPT = 'scripts/virtual_bt04a.py'


def main():
    print('1. 启动虚拟 BT04A（TCP-SPP 仿真）')
    sim = subprocess.Popen([sys.executable, SCRIPT, '--mode', 'tcp', '--port', str(PORT),
                            '--interval', '0.5', '--v2'],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1.5)
    c = None
    frames = []
    try:
        c = socket.create_connection((HOST, PORT), timeout=5)
        c.settimeout(3)
        print('   ✅ 客户端接入成功')

        print('2. 收 3 组帧（原厂 GBK 中文帧 + v2 的 S, 帧）')
        buf = b''
        deadline = time.time() + 8
        while len(frames) < 9 and time.time() < deadline:
            try:
                d = c.recv(4096)
                if not d:
                    break
                buf += d
            except socket.timeout:
                break
            while b'\n' in buf:
                line, buf = buf.split(b'\n', 1)
                if not line.strip():
                    continue
                try:
                    text = line.decode('gbk')
                except Exception:
                    text = line.decode('utf-8', 'ignore')
                frames.append(text.strip())
        for f in frames[:9]:
            print('   ←', f)
        gbk_ok = any('光照：' in f for f in frames)
        s_ok = any(f.startswith('S,') and len(f.split(',')) == 14 for f in frames)
        print('   原厂GBK中文帧:', 'PASS' if gbk_ok else 'FAIL')
        print('   v2 S帧(14字段):', 'PASS' if s_ok else 'FAIL')

        print('3. 下发命令 P1（开水泵），验证虚拟板回写状态')
        c.sendall(b'L1\n')
        c.sendall(b'P1\n')
        time.sleep(1.2)
        c.sendall(b'?\n')
        time.sleep(1.5)
        # 注意：虚拟设备每 0.5s 持续发帧，recv() 永远有数据 → 不能靠 socket.timeout 退出。
        # 必须自己用 deadline 限时，否则死循环。
        more = b''
        recv_deadline = time.time() + 4
        try:
            while time.time() < recv_deadline:
                d = c.recv(4096)
                if not d:
                    break
                more += d
        except socket.timeout:
            pass
        tail = [l.strip() for l in more.decode('gbk', 'ignore').split('\n') if l.strip()]
        for f in tail[-5:]:
            print('   ←', f)
        s_frames = [f for f in tail if f.startswith('S,')]
        changed = False
        if s_frames:
            vals = s_frames[-1].split(',')
            # FRAME_FIELDS 顺序: lux,soil_temp,soil_humi,mode,led,fan,pump,...
            # vals[5]=led, vals[6]=fan(初始即1), vals[7]=pump —— 必须用 [7] 才验得出 P1 生效
            changed = len(vals) > 7 and vals[5] == '1' and vals[7] == '1'
        print('   LED=1 且 PUMP=1 回写:', 'PASS' if changed else 'FAIL')
        print('4. 断开')
        ok = gbk_ok and s_ok and changed
        return 0 if ok else 1
    finally:
        if c:
            c.close()
        sim.terminate()
        try:
            sim.wait(timeout=3)
        except Exception:
            sim.kill()


if __name__ == '__main__':
    sys.exit(main())
