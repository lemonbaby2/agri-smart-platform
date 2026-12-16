# 视觉巡检监控视频流接入与 UI 优化报告 v1.0.50

日期：2026-12-16
适用版本：Android APK 1.0.50（versionCode 19）+ 云端网站 `https://agri-smart-platform.app.workbuddy.host/?sharecode=CUA2APPLNM`

## 1. 本轮完成事项

| 项目 | 结果 |
|---|---|
| 视觉巡检「监控设备」接入 Jetson 实时流（红米 App） | 通过 |
| Tailscale Funnel 设为第一候选 + 超时放宽至 6000ms | 通过 |
| AI 助手「禾序」移动端聊天窗全宽 + 遮罩 | 保持通过（351×618 @ x=12，fixed 遮罩） |
| 演示账号一键登录 | 通过（进入 `#/home`，`menus="[]"` 正常） |
| 28 个路由 375px 横向溢出巡检 | 全部通过（scrollWidth=375=innerWidth） |
| 云端网站 v1.0.50 发布 | 通过（入口 `index-CNkc4UIJ.js`） |
| 源码提交推送 Gitee / GitHub | 通过 |

## 2. 红米实机验证（Redmi K70 Ultra，Android 16）

- 设备序列号：`X8PFWWNVPJVG7D9L`，包名 `com.bangbangagro.app`，版本 `1.0.50 / versionCode 19`。
- APK：`BangBangAgro-App-1.0.50.apk`，大小 10,108,217 B，SHA-256 `3cf8c52be19814ce41ed7a1e51f3f1069dbc00f38e52981d3650654656e2b471`。
- 冷启动（force-stop → monkey）PID 3578，WebView CDP 验证：
  - 「一键体验演示账号」点击后跳转 `#/home`，`sessionStorage.menus="[]"`、`user` 285 字符。
  - 视觉巡检 `#/fruit-detect` → 监控设备：`img` 为 `blob:` 帧且 `naturalWidth=480`，HUD 显示 `LIVE / Jetson · Tailscale Funnel / /dev/video0 · 480p 快流 / 抓拍分析`。
  - AI 聊天窗：`.chat-window` 尺寸 351×618，左上 (12,143)；`.chat-mobile-backdrop` 为 `fixed` 遮罩。
- 截图：`_redmi_1050_fruit.jpg`、`_redmi_home.jpg`。

## 3. 每界面适配巡检（375px，28 个路由）

检测 `document.documentElement.scrollWidth` 与 `innerWidth`，并列出超出视口的可见元素：

- `/home` `/aether-monitor` `/live-field` `/fruit-detect` `/crop-diagnosis` `/field-inspection` `/farm-map-gaode` `/farmmap3d` `/community` `/online-farmers` `/alert-center` `/auto-patrol` `/unmanned-dashboard` `/guangdong-data` `/satellite-live` `/township-farm` `/reality-twin` `/person` `/chat` `/user` `/role` `/notice` `/dashbordnew` `/statistic` `/farmland` `/supply-center` `/market-center`：均为 `sw=375 iw=375`，无横向溢出。
- 唯一超出元素为收起的侧边栏 `.aside-container`（`left:-240`），属预期。
- 内部滚动：`/auto-patrol` 的 `el-table` 表格 800/284 横向滚动属组件正常行为；`/home` 卡片装饰元素被自身容器裁剪，不影响阅读。
- 顶部状态栏：`body.native-app` padding-top=43px，header top=43px，不与状态栏重叠（截图中左上角小图标为系统状态栏通知图标）。

## 4. 云端发布与资源说明

- 发布工具：`workbuddy_sites_deploy`，目录 `D:/workbuddy/2026-12-09-21-22-25/agri-build/cloud`，language=python，appId `wbapp_oATvcaW6YtePvxcZEPWeZM`。
- 线上入口：`https://agri-smart-platform.app.workbuddy.host/?sharecode=CUA2APPLNM`（302 → `/app/`），入口引用 `index-CNkc4UIJ.js`、`index-C9bKE7JZ.css`；`FruitDetect-Cw1ixRau.js`（46,703 B）包含 `https://agri-jetson-123.tail83f79e.ts.net` 与 `video_fast_frame`。
- `app.py` 新增 `/models|/textures|/panorama|/satellite|/township|/township-photo|/guangdong` 根路径静态映射（不覆盖 `/guangdong/cities`、`/township/evidence` 等更具体的 API 路由）。
- ⚠️ 已知限制：重资源目录（models 38M、textures 60M、satellite 34M、township 33M、township-photo 17M、panorama 7M）随包上传时触发 413（Request Entity Too Large），因此未包含在云端部署目录，已暂存至 `agri-build/cloud-heavy-assets/` 并保留在仓库 `gitee-repo/cloud/webapp/`。3D 数字孪生/全景页线上仍走前端降级显示。
- 摄像头画面偏灰/虚焦仍为现场硬件（镜头遮挡/对焦）问题，待现场核查。

## 5. 变更文件

- `agri-build/frontend/src/App.vue`：新增移动端聊天遮罩节点 `.chat-mobile-backdrop`
- `agri-build/frontend/src/assets/mobile-shell.css`：移动端聊天窗 fixed 全宽 + 遮罩 + 内部字号收紧
- `agri-build/frontend/src/assets/native-app-shell.css`：原生壳聊天窗高度、弹层宽度、全局溢出约束
- `agri-build/frontend/src/views/FruitDetect.vue`：Funnel 设为首候选、探测超时 6000ms、`video_fast_frame` 轮询
- `agri-build/frontend/android/app/build.gradle`：versionName 1.0.50 / versionCode 19
- `agri-build/cloud/app.py`：根路径重资源路由
- 产物：`BangBangAgro-App-1.0.50.apk`
