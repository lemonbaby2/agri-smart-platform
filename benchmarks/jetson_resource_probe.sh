#!/usr/bin/env bash
# Jetson 板子级资源采集（只读）。在 Jetson 上执行：
#   bash jetson_resource_probe.sh
# 输出同时打印到屏幕并写入 /tmp/jetson_resource_probe.txt
set -u
OUT=/tmp/jetson_resource_probe.txt
exec > >(tee "$OUT") 2>&1

echo "===== Jetson 资源采集 $(date '+%F %T') ====="
echo
echo "--- 1. 板卡 / 系统 ---"
hostname
uname -a
cat /etc/nv_tegra_release 2>/dev/null || true
[ -f /etc/os-release ] && grep -E '^(PRETTY_NAME|VERSION)=' /etc/os-release

echo
echo "--- 2. 内存 ---"
free -h
echo "[Swap]"
swapon --show 2>/dev/null || echo "(无 swap)"
echo "[MemInfo 关键项]"
grep -E '^(MemTotal|MemAvailable|Buffers|Cached|SwapTotal|SwapFree):' /proc/meminfo

echo
echo "--- 3. GPU / 温度 / 功耗 (Orin) ---"
if command -v tegrastats >/dev/null 2>&1; then
  echo "[tegrastats 单次采样]"
  timeout 3 tegrastats --interval 1000 2>&1 | head -4 || true
else
  echo "(tegrastats 不可用)"
fi
echo "[温度 sysfs]"
for t in /sys/devices/virtual/thermal/thermal_zone*/temp; do
  [ -f "$t" ] && echo "$(basename $(dirname $t)): $(( $(cat $t) / 1000 )) C"
done
echo "[GPU 频率]"
cat /sys/devices/gpu.0/devfreq/*/cur_freq 2>/dev/null || true

echo
echo "--- 4. 磁盘 ---"
df -h / /home/nvidia 2>/dev/null

echo
echo "--- 5. 关键服务进程 RSS (KB) ---"
ps -eo pid,rss,vsz,etime,cmd --sort=-rss | grep -E 'run_server|agri_live_gateway|vlm|asr|tts|piper|sensevoice|python3' | grep -v grep | head -30

echo
echo "--- 6. 视觉服务进程树 RSS 汇总 ---"
for key in run_server agri_live_gateway piper sensevoice vlm_server; do
  total=$(ps -eo rss,cmd | grep "$key" | grep -v grep | awk '{s+=$1} END {print s+0}')
  echo "$key RSS合计: ${total} KB ($(awk -v k="$total" 'BEGIN{printf "%.1f", k/1024}') MB)"
done

echo
echo "===== 采集完成 -> $OUT ====="
