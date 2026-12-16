# 帮帮农 App v1.0.47 过夜内测与交付报告

- 报告日期：2026-12-16
- 交付对象：红米 K70 Ultra（2407FRK8EC）实机过夜运行验证后的 Android APK
- 配套网站：https://agri-smart-platform.app.workbuddy.host/?sharecode=CUA2APPLNM

---

## 一、交付物清单

| 文件 | 说明 |
|---|---|
| `BangBangAgro-App-1.0.47.apk` | 正式签名 Release APK，11,371,312 字节 |
| `截图/红米K70Ultra_过夜运行界面_0905.png` | 过夜后 09:05 红米实机当前界面截图 |
| `安装与使用说明_v1.0.47.md` | 安装方式、权限、双通道访问说明 |
| `校验清单_SHA256.txt` | APK 校验值 |

---

## 二、APK 版本与签名

| 项 | 值 |
|---|---|
| 应用名 | 帮帮农（Bang Bang Agro） |
| 包名 | `com.bangbangagro.app` |
| versionName / versionCode | **1.0.47 / 16** |
| minSdk / targetSdk / compileSdk | 23 / 35 / 35 |
| 文件大小 | 11,371,312 字节（约 10.85 MB） |
| SHA-256 | `ab95ca30bdda52d86a0ae1817a965fe9b0718ae8bf15a9ba36c8a27d4c16b080` |
| MD5 | `c6cf701649b0f04733140195c8eccc7f` |
| 签名校验 | `apksigner verify` 通过 |
| 签名证书 | `CN=BangBangAgro, OU=Agriculture, O=BangBangAgro, L=Guangzhou, ST=Guangdong, C=CN` |
| 证书 SHA-256 | `54ee9b0e2a8e1eb52c2eb08597c7a5240612497ac0a8ae6d4a891788fa016264` |

### v1.0.47 变更
- **返回键不杀后台**：`MainActivity.onBackPressed()` 优先让 WebView 后退；已到首页时调用 `moveTaskToBack(true)` 把应用退到后台保活，再次点开回到上次界面（`launchMode="singleTask"`）。
- 与线上网站同步：现场监控·语音助手接入 `/live/*` 同源代理与 `video_fast_frame` 单帧轮询，修复页面无视频流。

---

## 三、红米实机过夜稳定性内测

测试设备：红米 K70 Ultra（型号 2407FRK8EC，Android 16，序列号 X8PFWWNVPJVG7D9L），系统 WebView `158.0.8127.92`。

| 指标 | 实测结果 |
|---|---|
| 安装/更新时间 | 2026-12-16 03:34:48 |
| 采集时间 | 2026-12-16 09:05 左右（连续运行 **5 小时 29 分 28 秒**） |
| 主进程 | PID `8431`，持续存活，ETIME `05:29:28`，RSS 约 232,228 KB |
| 前后台状态 | `topResumedActivity = com.bangbangagro.app/.MainActivity`，处于前台恢复态未掉线 |
| 崩溃（crash buffer） | **0 条** |
| 异常退出记录 | `exit-info` 仅有 03:34:48 安装更新导致的 `PACKAGE UPDATED` 及 WebView 隔离沙箱子进程回收，之后**无崩溃/ANR/异常退出** |
| 内存（dumpsys meminfo） | TOTAL PSS **156,486 KB（约 152.8 MB）**；TOTAL RSS 236,465 KB（约 230.9 MB）；TOTAL SWAP PSS 62,296 KB；Java Heap 17,532 KB |
| 电池 | 94%，状态充电完成/满电待机，温度 **29.2 °C**（292 / 10） |
| 屏幕显示 | 正常渲染登录页，无白屏/闪退/布局错乱（见截图） |

**结论**：v1.0.47 在红米 K70 Ultra 上完成约 5.5 小时过夜驻留验证，主进程与 Activity 状态稳定、零崩溃、内存无异常膨胀、温度正常，可作为当前阶段可交付 APK。

---

## 四、配套网站访问链路（含 Tailscale）验证

| 通道 | 地址 | 实测 |
|---|---|---|
| 公网网站 | `https://agri-smart-platform.app.workbuddy.host/?sharecode=CUA2APPLNM` | 页面 / API 正常；`/live/health` 200，摄像头在线；`/live/video_fast_frame` 200 `image/jpeg` |
| Tailscale 直连网关 | `http://100.104.214.32:18777/health` | 连续 5 次全部 200，耗时 0.037–2.479 s；返回 `camera.online:true`、ASR/TTS/VLM/diagnosis 均 true |
| Tailscale 直连视觉服务 | `http://100.104.214.32:5000/api/health` | 200，约 37 ms |
| Tailscale Funnel 网关 | `https://agri-jetson-123.tail83f79e.ts.net/health` | 200，约 89 ms |
| Tailscale Funnel 视觉 | `https://agri-jetson-123.tail83f79e.ts.net:8443/api/health` | 200，约 488 ms |

补充：红米手机已安装并在线于 Tailscale（节点 `redmi-k70-ultra`，`100.81.49.12`），可在 Tailscale 网络内直连 Jetson `100.104.214.32`；公网页面的 `/live/*` 同源代理亦走 Funnel 到达 Jetson，两种路径均已打通。

---

## 五、已知限制与现场提示

1. **摄像头画面虚焦**：线上抓帧成功（480×270/1280×720 JPEG），但画面为整片黄褐色虚焦，疑为镜头被遮挡、贴桌面或保护膜未撕，需现场检查 Insta360 Link 2C 朝向/对焦。
2. **演示账号一键体验登录**：已知会写入持久化信息但路由仍停留 `#/login`，该问题为历史遗留，尚未纳入 v1.0.47 修复范围。
3. APK 目前仅有 Android 构建，iOS 未提供。
4. 手机端如走 Tailscale 直连（`100.104.214.32:18777`），需保持 Tailscale 在线；公网使用请优先 `https://agri-smart-platform.app.workbuddy.host`。
