# v1.0.36 / App 1.0.6 发布说明

> 本文件追加在 v1.0.38 文档提交之上，不改变既有发布结构。

## 本次新增

1. **三个 GitHub 开源农业检测模型已部署**（`vision/extra_models.py`）
   - `StrawDet-YOLO.onnx`（12 类：疫病/白粉/灰霉/炭疽/蛇眼病 + **虫害 pest** + **缺钙 Ca / 缺铁 Fe / 缺钾磷 K/P** + 成熟/未熟/花）
     来源：github.com/Ethan-ai637/Strawberry_12-dataset（AGPL-3.0）
   - `sugarcane_yolov8.onnx`（甘蔗 **虫害 insect**）来源：github.com/Nith2005/Sugarcane-Disease-Detection
   - `tomato10_best.onnx`（番茄 10 类，含红蜘蛛/病毒病/早晚期疫病）来源：github.com/Clzncy/cxy-tomato-yolo
   - 新接口：`GET /api/extra/models`、`POST /api/extra/detect`（可指定 model，或留空跑全部）
   - ONNX Runtime 正方形输入适配：`onnx_engine.OnnxModel(square=True)`，不改动原 4 作物模型行为

2. **现场网关 `agri-live`（:18777）**
   - `GET /health`：摄像头在线状态 + ASR/TTS/VLM/诊断服务健康
   - `GET /video`：MJPEG 视频流（真实 `/dev/video0`，无设备返回 503，**不伪造画面**）
   - `GET /snapshot`：单帧 JPEG
   - `POST /voice/chat`：上传音频 → SenseVoice ASR → 农业应答 → Piper TTS
   - `POST /voice/chat/text`：文本 → TTS
   - `GET /models`：已部署模型清单

3. **网站 / App 新页面「现场监控·语音助手」**（`frontend/src/views/LiveField.vue`）
   - 实时画面、设备状态、语音对话、扩展模型清单
   - 路由 `/live-field`，已加入侧边菜单

4. **安卓 UI 适配层**（`frontend/src/assets/native-app-shell.css`）
   - 仅在原生 WebView 生效（`body.native-app`）
   - 修状态栏安全区、卡片贴边、按钮最小点击高度、视频 16:9、弹窗不溢出

## 重要边界（如实说明）

- **影石 Insta360 Link 2C 当前未接在 Jetson 上**（`lsusb` 无 `2e1a`、`/dev/video*` 不存在）。
  视频链路软件部分已就绪并验证接口；摄像头必须插到 **USB-A / USB3 口**（Type-C 口不供 VBUS），插上即可出画面。
- **公网站点更新需本人操作**：WorkBuddy 托管应用需在控制台「下线应用 → 重新发布」。
  新的 `cloud/webapp` 产物已备好（44 个分块，含 LiveField）。
- 模型文件合计约 143 MB，按仓库"只存源码"约定不入 git；安装包与源码发行版内含权重。

## 实测结果

- 三个模型全部 `deployed=true`；全模型检测 A-01.jpg → `晚疫病 0.992`，2271 ms（Jetson CPU）
- 语音对话：文本 → Piper TTS 返回 399 KB 有效 WAV，回复为虫害处置建议
- 扬声器：`paplay` 退出码 0，USB sink `SUSPENDED → IDLE`
- APK：`versionCode 6 / versionName 1.0.6`，已签名，含 BtSpp 与 LiveField 分块
- Windows 安装包：1.0.36，782 MB，含 8 个 ONNX 权重
