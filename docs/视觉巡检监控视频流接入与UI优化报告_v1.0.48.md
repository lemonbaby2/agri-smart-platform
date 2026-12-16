# 帮帮农 v1.0.48：视觉巡检监控设备流接入与 UI 优化报告

- 日期：2026-12-16
- 范围：网站前端 + Android APK（红米 K70 Ultra）
- 线上网站：https://agri-smart-platform.app.workbuddy.host/?sharecode=CUA2APPLNM

## 一、问题根因
「视觉巡检 → 监控设备」页此前只显示空状态「等待接入实时画面 / 请在下方配置 MJPEG 地址并启动」：
1. 页面 `FruitDetect.vue` 把 `camera_stream_url` 存在 localStorage 中，首次为空不会自动接入；
2. 没有自动探测 Jetson 网关的视频通道（Tailscale / 局域网 / Funnel / 云端 `/live` 代理）；
3. 直接使用 `<img>` 加载 MJPEG `/video`，公网/代理下长连接易被缓冲/超时，且 https 页面不能直连 http。

## 二、修复内容
### 1. 自动接入 Jetson 视频流（无需手填地址）
- 页面切到「监控设备」自动触发连接；新增 `STREAM_BASE_CANDIDATES` 按端自动探测 `/health`：
  - **App**：`http://100.104.214.32:18777`（Tailscale 直连）→ `http://192.168.1.103:18777`（局域网）→ `https://agri-jetson-123.tail83f79e.ts.net`（Tailscale Funnel）
  - **网站**：`https://agri-jetson-123.tail83f79e.ts.net`（Funnel，带 CORS `*`，实测 0.15–0.26s）→ `/live` 云端同源代理
- 使用 `/video_fast_frame` 480p 单帧快流轮询 + Blob URL 显示（App 50ms、网页 120ms），带宽小、无 Mixed Content、可直接 canvas 抓拍；
- 旧 localStorage 地址先做 `/health` 健康检查，失效自动清除并回退自动探测；轮询连续失败自动切换下一通道，24 次失败给出明确错误提示；
- 抓拍分析使用 `streamImg` 引用，抓拍后自动停止实时流并切换到上传分析流程；
- 离开「监控设备」自动停流，释放 Jetson 摄像头/FFmpeg 资源；
- 兼容手动配置：点击「视频源」可填自定义地址（自动把 `/video`、`/video_fast` 转成 `/video_fast_frame`；外部 MJPEG 地址走 `<img crossOrigin="anonymous">`）。

### 2. UI 优化
- **监控舞台**：深色圆角画面 + 顶部 HUD（`LIVE` 状态灯 + 当前通道标签，如「Jetson · Tailscale 直连」）；底部 HUD（设备 `/dev/video0 · 480p 快流` + 抓拍按钮）；
- **连接态**：替换原提示文案为「正在接入 Jetson 现场画面」+ 加载环 + 探测/锁定/取首帧进度提示；失败显示明确原因与「立即连接」按钮；
- **配置收纳**：原底部常驻输入框收进「视频源」折叠面板，界面更干净；「视频源 / 重连 / 停止」按钮按状态显示；
- **移动端**：
  - 三张 KPI 卡片改为横排紧凑布局（不再纵向占用半屏）；
  - 沙盒标题与状态徽章自适应换行，模式切换三分段按钮等宽胶囊样式；
  - 图像舞台最小高度收紧，控件区 padding 压缩，按钮更易点按。

### 3. 网站 sharecode 兼容
- `request.js` 改为动态读取 `?sharecode=` / `sessionStorage.agri_sharecode`，回退默认 `QQTKP5VRM6`（保证云端网关与 App 双兼容）；
- `index.html` 增加启动时捕获 sharecode 的内联脚本；重新构建并保留云端「智能中枢」dock；
- 清理云端与 APK 内旧哈希静态资源（APK 从 12.24 MB 回到 10.1 MB）。

## 三、构建与验证
| 项目 | 结果 |
|---|---|
| App 前端构建 `npm run build:app` | 成功，FruitDetect 产物含 `video_fast_frame`×5、Tailscale 地址×2、Funnel×1、`probeEndpointHealth`×2 |
| 网站前端构建 `npm run build` | 成功，线上已发布并验证入口 `index-MKk6iKp3.js`、`FruitDetect-lQsKEfeL.js` 含新逻辑 |
| APK 构建 | 成功：`BangBangAgro-App-1.0.48.apk`，versionName 1.0.48 / versionCode 17，10,107,741 字节 |
| APK SHA-256 | `e4d42aeb6994fb7efa0067fd3d0e1f89c72bab53f42b3bb86769a6b212dfe9ac` |
| APK 签名 | `CN=BangBangAgro...` 校验通过；APK 内含 index `index-BMhxHimk.js` 与 125 个静态资源 |
| Jetson 视频通道实测 | Tailscale `100.104.214.32:18777/video_fast_frame` 0.04–0.12s；Funnel `fast_frame` 0.15–0.26s；`video_fast` MJPEG 首字节 0.13s |
| 红米安装 | **未完成**：安装时 USB ADB 掉线（`adb devices` 为空；Tailscale 手机在线 `100.81.49.12`，5555 端口拒绝），待手机解锁并允许 USB 调试后执行 `adb install -r` |

## 四、遗留与下一步
1. 红米重新连接 USB 调试后安装 1.0.48 并启动验证监控画面/UI 截图；
2. 摄像头实际画面仍为黄褐虚焦，需现场检查影石 Insta360 Link 2C 镜头遮挡/对焦；
3. 演示账号登录停留 `#/login` 历史问题未在本次修复范围。
