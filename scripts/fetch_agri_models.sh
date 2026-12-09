#!/usr/bin/env bash
# 下载并部署本版本新增的农业检测模型到 vision/model_onnx/
# 模型文件较大（合计 ~143MB），按仓库约定不入 git，运行时执行本脚本获取。
set -e
DEST="$(cd "$(dirname "$0")/.." && pwd)/vision/model_onnx"
mkdir -p "$DEST"

fetch() {
  local url="$1" out="$2" expect="$3"
  if [ -f "$DEST/$out" ] && [ "$(stat -c %s "$DEST/$out" 2>/dev/null || echo 0)" -ge "$expect" ]; then
    echo "[skip] $out 已存在"
    return
  fi
  echo "[get ] $out"
  curl -sSL --max-time 600 -H "Accept: application/vnd.github.raw" \
    -o "$DEST/$out" "$url"
  local sz; sz=$(stat -c %s "$DEST/$out" 2>/dev/null || echo 0)
  if [ "$sz" -lt "$expect" ]; then
    echo "[FAIL] $out 大小异常 ($sz < $expect)" >&2
    return 1
  fi
  echo "[ ok ] $out ($sz bytes)"
}

# StrawDet-YOLO 12 类：病害 / 虫害 / 缺钙 / 缺铁 / 缺钾磷
# 来源 github.com/Ethan-ai637/Strawberry_12-dataset (AGPL-3.0)
fetch "https://api.github.com/repos/Ethan-ai637/Strawberry_12-dataset/contents/weights/StrawDet-YOLO.onnx" \
      "StrawDet-YOLO.onnx" 18000000

# 甘蔗虫害检测（原始 .pt 需导出，见下方说明）
# 番茄 10 类（原始 .pt 需导出，见下方说明）
echo
echo "说明：sugarcane_yolov8.onnx 与 tomato10_best.onnx 由对应仓库的 .pt 导出而来。"
echo "在已安装 ultralytics 的机器上执行："
echo "  python scripts/export_extra_models.py"
echo "或用安装包/源码包内已附带权重的发行版。"
