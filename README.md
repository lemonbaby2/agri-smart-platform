# 慧眼农诊 · 作物生长状态诊断平台

## GitHub 仓库说明

本仓库只保存**源码、文档、构建脚本**，保持轻量，clone 后可直接阅读与二次开发。

| 资源 | 获取方式 |
|---|---|
| Windows 安装包 / 安卓 APK / 完整源码包 | 本仓库 **Releases** 页面 |
| API 密钥、签名密钥、数据库文件 | 不入仓库，按下方说明自行配置 |

**安全须知（公开部署前必读）**

- 仓库不含 `agri-release.keystore`；构建签名 APK 前需自行生成密钥并配置 `android/app/build.gradle`。
- 仓库不含数据库与真实账号数据。文档中的 `admin` / `admin123` 仅是本地演示账号，**对外部署前必须修改默认密码**。
- 所有第三方 API Key 均通过环境变量注入（`QWEN_API_KEY`、`ARK_API_KEY`、`AMAP_WEB_KEY`、`JWT_SECRET` 等），不要把真实密钥写进源码或提交 `application-local.yml`。
- WorkBuddy 分享码是对外演示入口参数，不是私密凭证；如需私有化，设置 `CLOUD_ACCOUNT_ENABLED=false` 或覆盖 `CLOUD_ACCOUNT_SHARECODE`。

---

> **v1.0.38 同版交付（2026-12-09）**：Windows 安装包、网站、安卓 APK 全部构建自同一份 `frontend/src`，
> 后端同为云端账号中心 `https://brics-agent-prep.app.workbuddy.host`（电脑可不开机）。
> - 手机端：`installer/mobile/app-release.apk`（`versionCode=38` / `versionName=1.0.38`，含 BT04A 经典蓝牙 SPP 原生插件）
> - 扫码安装：`installer/mobile/qr-install-page.png` → 同 Wi-Fi 打开 `http://10.70.102.210:18081/`；服务脚本 `installer/mobile/serve_install.py`
> - 完整源码：`installer/AgriSmartPlatform-src-1.0.38-full.zip`（含 STM32 v2 固件、ESP32 网关、Android 工程与全部前后端源码）
> - App 与网页唯一必要差异：WebView 没有同源后端，故用 hash 路由 + 绝对 API 基址，并自动补 `sharecode`。
>
> **桌面版（推荐）**：安装 `installer/AgriSmartPlatform-Setup-1.0.10.exe`，双击桌面图标直接打开
> 「帮帮农智慧农业平台」窗口，像 QQ 一样使用，不需要浏览器。
> v1.0.10 默认装到 `D:\AgriSmartPlatform`，升级时自动关闭旧版 Qt/Python/Java/MariaDB 进程，
> 不再出现 `libssl-3.dll` 被占用导致安装中断。

> **手机 App（安卓，v1.0.3）**：`installer/BangBangAgro-App-1.0.3.apk`（9.5MB，已签名）
> 默认连云端账号中心，电脑可不开机；v1.0.1 修复分享码缺失导致的登录失败，
> v1.0.2 修复「抓拍分析」后决策中心不刷新、监控模式状态误报；v1.0.3 全网重建，内嵌最新页面与云端登录修复。
> 装到手机后可以连蓝牙传感器自动读温湿度、扫棚口信标一键打卡巡检。
> 为什么必须装 App：iPhone 的 Safari 至今不支持网页蓝牙（Web Bluetooth），只靠网页连不了设备。
> 技术栈 Capacitor 7 + `@capacitor-community/bluetooth-le`，Vue3 代码复用约 95%。
> 打包细节见 `docs/App打包与蓝牙说明.md`。

> **唯一对外分享地址（电脑 / 平板 / 手机通用，推荐只发这条）**：https://lemonbaby2.github.io/agri-entry/
> 2026-12-01 改版为**落地页**：页面直接给「进入平台」按钮 + 手机扫码二维码 + 完整链接复制，
> 不再依赖自动跳转，微信 / QQ / 短信里转发也不会丢参数。
>
> **云端完整直链（可发，必须整条复制）**：
> `https://brics-agent-prep.app.workbuddy.host/app/?sharecode=QQTKP5VRM6`
>
> 🚨 **「链接不完整，暂时无法访问」的根因与处理**（2026-12-01 已重新发布应用）：
> 1. WorkBuddy 网关只认**带 sharecode 的完整链接**。只发域名 `brics-agent-prep.app.workbuddy.host`
>    或漏掉 `?sharecode=QQTKP5VRM6`，网关在进入应用前就会返回 403「链接不完整」，应用端无法拦截或改写。
> 2. 已经按要求「下线应用 → 重新发布」，新链接与旧链接一致（sharecode 未变，`verified: true`），
>    发布后 `/`、`/app/`、`/statistic/dashboard`、`/guangdong/cities` 全部 200。
> 3. 因此对外的**唯一分享地址固定用上面的 GitHub 落地页**；如果要直发云端链接，必须整条复制，
>    千万别手工截断成域名。
> 4. 同一台设备首次通过完整链接访问后，网关会写一年期 cookie `__wb_rsc`，之后即使只输域名也能进。
> 内置账号 `admin` / `admin123`，也可以自己点「注册」新建账号（注册后直接用它登录）。
> 这一版跑在云上，本机关机也能访问。
> 本地完整版（Java + MariaDB + Qt 控制台）见 `installer/AgriSmartPlatform-Setup-1.0.10.exe`。
> 广东 21 市真实数据证据页：本地 `http://127.0.0.1:9090/guangdong-evidence.html`，云端 `/app/guangdong-evidence.html`。

> **账号体系**：注册 / 登录 / 设置安全问题 / 忘记密码找回，本地版与云端版行为一致。
> 注册成功后如果弹「设置安全问题」，可以跳过，之后再登录不受影响。

> **账号跨设备统一（v1.0.1 起）**：云端站点是账号中心。手机／其它电脑注册的账号，桌面版直接能登录；
> 桌面版注册的账号也会同步到云端，手机上同样能用。一个用户名一套密码，走到哪都是同一个账号。
> 实现见 `backend/.../service/CloudAccountService.java`：本地登录查不到即回源云端，通过后在本机建影子账号
> （之后断网也能登录）；本地注册／改密同步推送云端。云端不可达时只记日志，不影响本机使用。
> 可用环境变量覆盖：`CLOUD_ACCOUNT_ENABLED` / `CLOUD_ACCOUNT_BASE` / `CLOUD_ACCOUNT_SHARECODE`。

> 垂直专注一件事：**一张作物照片进去，四层判断出来，最后落到"今天该做什么"。**

---

## 交付形态（v1.0.10）

| 形态 | 交付物 | 说明 |
|---|---|---|
| Windows 安装包 | `installer/AgriSmartPlatform-Setup-1.0.10.exe` | 约 504 MB，默认装 D 盘，内置全部运行时、广东 21 市实景证据包与导航页 |
| 安卓 App | `installer/BangBangAgro-App-1.0.3.apk` | 9.5 MB，签名版，可直接覆盖安装 |
| 免安装目录 | `dist_build/` | 与安装包内容一致，可直接运行 |
| Qt 桌面控制台 | 桌面「启动智慧农业平台」 | PySide6 原生窗口，三服务状态灯 + 一键启停 + 实时日志 |
| Web 工作台 | `http://localhost:9090` | 自动跳转 `/app/`，账号 `admin` / `admin123` |
| 公网演示 | https://lemonbaby2.github.io/agri-entry/ | 永久入口，云端在线不依赖本机；临时隧道仍可从安装目录生成 |

> **v1.0.6 新增（农友协作与在线看板）**
> - **农户在线看板**：左侧菜单「农户在线看板」，每 5 秒刷新，展示每个农户的好友数、实景农场数、心得数、在线状态和最近活跃时间；登录后可按昵称/用户名/农友 ID 搜索并直接加好友、看主页、私信。
> - **实时在线心跳**：登录后每 20 秒上报一次在线状态，离线 90 秒自动置灰；Qt 桌面客户端标题栏直接显示「在线 N / 农户 N」聚合数字，点数字即进入看板（只展示聚合数，不泄露个人信息）。
> - **农友圈**：注册即得 6 位农友 ID，UID 搜人、加好友、心得发布（9 图 + 话题 + 可见范围）、点赞评论、个人主页均可使用。
> - **农场实景孪生**：手机绕地块拍 8~12 张环拍，Three.js 球面分片生成 360° 可旋转场景，支持热点标注与分享码。
> - **内测修复**：修掉 `friendship` 表缺失、WebGL 纹理 CORS 黑屏、登录返回丢 UID、重复 WebSocket 连接误踢新会话、不存在用户可加好友、心得 XSS、分享链接 hash 路由错误共 7 个问题。

> **v1.0.16 新增（2026-12-03：卫星实景 · 最近过境 + 农田级放大 + CNN 超分）**
> 1. **「最近的卫星」是真的查的**：`data/guangdong/fetch_live_satellite.py` 走 AWS Element84 STAC
>    （`earth-search`）检索 Sentinel-2 L2A，按时间倒序取该点最新一景。当前实测：
>    **2026-11-29 SENTINEL-2B，云量 0.23%**，重访周期 5 天、10 m 分辨率 —— 适合看长势/墒情，不适合看单株。
> 2. **放大到看得清田**：Esri World Imagery 瓦片按 6×6 网格拼接，z19 = **0.275 m/px**、覆盖 422 m；
>    郊区无 z19 时自动降级到 z18（0.55 m/px）并在文件名与元数据里如实标注，不再出现
>    「Map data not yet available」占位图冒充影像（`sat_tiles.is_placeholder` 识别浅灰占位瓦片）。
> 3. **深度视觉增强**：`enhance_satellite.py` 用 CNN 超分重建，不是插值放大。
>    全图 4× 走 FSRCNN（41 KB，0.09 s/块），精品 ROI 走 EDSR（38 MB，NTIRE2017 冠军结构）。
>    实测清晰度（Laplacian 方差）相对双三次放大 **×6.6 ~ ×9.9**，梯度能量 ×1.9 ~ ×2.7。
>    题外踩坑：OpenCV dnn 不认中文路径，模型先镜像到 `%TEMP%/agri_sr_models` 再加载；
>    `cv2.setNumThreads(0)` 是「禁用并行」而不是「自动」，EDSR 会从 8 s/块 退化到 44 s/块。
> 4. **实地样点（就近，全部逐点看图确认过）**：
>    | 样点 | 坐标 | 距校园 | 分辨率 | 类型 |
>    |---|---|---|---|---|
>    | 珠村蔬菜基地 | 23.1395, 113.4450 | 0.6 km | 0.275 m/px | 蔬菜畦垄 |
>    | 珠村苗圃·果树苗木 | 23.1390, 113.4468 | 0.8 km | 0.275 m/px | 成排果树苗木 |
>    | 朱村丝苗米水稻田 | 23.3032, 113.7013 | 32.2 km | 0.55 m/px | 晚稻收割后稻茬田 |
>    | 学校校园（参照） | 23.1420, 113.4400 | 0 | 0.55 m/px | 建设用地 |
>    > 说明：天河珠吉片区现以蔬菜与花卉苗木为主，**成片水稻田最近的是增城朱村丝苗米产区**（32 km），
>    > 12 月为晚稻收割后状态（黄褐稻茬、田埂清晰），不是插秧期水田，图上不会看到镜面反光。
> 5. **新页面**：侧边栏「卫星实景·最近过境」（`/app/satellite-live`）。
>    底图可切 Esri 高清 / Sentinel-2 无云合成（10 m）/ 高德卫星；
>    样点卡片点开有「原图 / CNN 超分 4× / 左右滑动对比」三种视图。
> 6. **进定时任务**：已插入 `daily_farm_pipeline.py`（软失败，不影响主流程），
>    每天 00:00 三轮 / 06:00 一轮跑完自动推 Gitee 与 GitHub Pages 入口。
> 7. 依赖变更：`opencv-python` → `opencv-contrib-python-headless 4.14`（需要 `cv2.dnn_superres`）。
> 8. **底图顺序按实测调整**：headless Chromium 下 Esri 瓦片会被 ORB 拦成灰底、高德对未授权 referer 返占位图，
>    因此默认用 Sentinel-2 无云合成做「看得见整片田」的背景，0.27 m 细节由**同源静态 ImageOverlay**（服务端抓好的拼图）
>    叠在图层上，完全不依赖外网；切到 Esri 时若连续 6 块瓦片失败会自动降级到下一个源。
>    缩放的 `maxNativeZoom` 与 `maxZoom` 已分开设置，Sentinel-2（10 m）也能放大到 z19，越放大越靠本地高清叠加补细节。
> 9. **页面加了「三联对比」**：原图 1× / 双三次 4× / CNN 超分 4× 三图并排，直接说明细节是推理出来的而不是插值。
> 10. **产物体积治理**：`sync_township_static.py` 只同步前端真正请求的三类图（原图、CNN 超分图、三联对比图），
>     双三次基线与 ROI 副本仅留本地做离线评估；同步时顺带清理历史残留，云端包从 36 MB 降到 11 MB。

> **v1.0.15 根治（2026-12-02：账号/好友迁入托管云数据库，重新发布不再丢账号）**
> 1. **病根**：账号原本存在 WorkBuddy 沙箱容器内的 SQLite，容器每次重新发布都会重建，
>    `sys_user` 被清空 —— 所以「注册完过一会儿就登不上」。任何存在容器里的方案都治不了根。
> 2. **迁移**：开通本应用的云服务（`applicationId=wbapp_u37I2e1T8DWaKlHaTzz11y`），
>    在托管 PostgreSQL 建 4 张表：`app_user`、`app_session`、`app_friend_request`、`app_friendship`。
> 3. **安全边界**：4 张表全部 `enable row level security` 且**不建任何策略** —— 客户端无法直接读写；
>    唯一入口是 `SECURITY DEFINER` 函数 `app_api()` / `app_social()`（`data/guangdong/sql/cloud_app_api.sql`）。
>    密码在浏览器用 PBKDF2-SHA256(120000) 派生后才出网，库里只存派生值与盐，且无任何读取路径能取回。
> 4. **前端桥接**：`frontend/src/utils/cloudBridge.js` 在 axios adapter 层接管
>    `/user/*`、`/friendship/*`、`/community/presence/*`，页面代码零改动；
>    本机安装版（localhost）仍走原后端，工厂断网不受影响。
> 5. **登录态**：token 存 `localStorage`（`agri_cloud_token`）+ 用户信息镜像 `user_persist`，
>    刷新/新标签页自动还原；路由守卫 `hasUsableToken()` 允许不透明云令牌（原先只认 JWT，
>    登录成功也会被判定「无 token」踢回登录页）。
> 6. **好友必须对方通过**：申请写 `app_friend_request`（pending），只有对方 `respond accept`
>    才写 `app_friendship` 双向两条；未通过前好友数为 0（已实测）。
> 7. **注册人数实时**：`app_api('stats')` 返回 `totalUsers / todayUsers / onlineUsers / friendPairs`，
>    农友圈 15s 轮询、在线农户 5s 轮询 + 心跳 20s。
> 8. **发布侧两个坑（已固化进 `sync_frontend_build.py`）**：`<script crossorigin>` 的模块请求不带网关凭证
>    会被「链接不完整」403 拦成白屏；静态资源需带 `?v=<时间戳>` 绕开已被缓存的 403。
> 9. **实测**：浏览器注册 → 云库落库（id=5）→ 登录进 `/app/home`；SQL 全链路
>    注册→登录→申请→对方收件箱→通过→互为好友→统计 `friendPairs=1`。
> 10. 初始账号：`admin / admin123`、`demo / demo123456`（可直接登录验证）。

> **v1.0.14 修复（2026-12-02：登录「接口未授权」误报）**
> 1. **报错根因**：登录接口本身返回 `{"code":"401","msg":"用户名或密码错误"}`，但前端全局响应拦截器
>    `frontend/src/utils/request.js` 把所有 401 一律当成「登录态过期」，强行弹 `接口未授权(401)`
>    并清登录态，掩盖了后端真实原因。用户看到的「端口未权」即此文案。
> 2. **修复**：认证类接口（`/user/login`、`/user/register`）的业务 401 直接透传后端 msg，
>    不触发全局清登录态；登录页补充可操作提示（找回密码入口）。
> 3. **实测**：错误密码 → 弹「用户名或密码错误，请确认后重试」；正确账号 → 正常进工作台。
> 4. **账号持久化提醒**：WorkBuddy 沙箱每次重新发布会重建 SQLite，容器内注册的账号会丢失；
>    已加入 `cloud/data/user_snapshot.json` 快照自愈机制（`restore_users_from_snapshot`），
>    需配合发布流程把线上账号回写快照后提交仓库。

> **v1.0.13 新增（2026-12-02：广州四区农田数据自动更新）**
> 1. **重点四区**：乡镇下钻从 27 个扩到 50 个镇街，新增番禺区 14 个、南沙区 9 个镇街，
>    与黄埔 14、增城 13 共同构成黄埔/增城/番禺/南沙四区农田主轴；新增南沙水乡航拍 360° 球幕。
> 2. **一键流水线**：`data/guangdong/daily_farm_pipeline.py` 串起抓取 → 投影拼接验证 →
>    本地 MariaDB → 云端 SQLite → 前端/安装版/公网入口静态资源 → Gitee/GitHub 自动提交推送。
> 3. **定时任务**：每天 00:00 连跑 3 轮、06:00 跑 1 轮；每日状态写入
>    `data/guangdong/pipeline_status.json`，逐轮日志写入 `data/guangdong/logs/daily_pipeline.log`。
> 4. **云端自刷新**：云端接口按清单文件 mtime 增量重载，不再只在空库时灌数，
>    数据更新后网页端自动拿到新值。

> **v1.0.12 新增（2026-12-01：乡镇级农田 + 360° 实景）**
> 1. **乡镇下钻**：新增导航「乡镇农田实景」，覆盖广州 11 区，重点下钻黄埔区 14 个镇街、
>    增城区 13 个镇街。每个镇街给出影像绿度自动定位的农田样点、实测气象、地名核验结果与实拍照片，
>    面积/产量等无官方出处的字段一律留空。
> 2. **真实照片溯源**：照片来自搜狗图片开放检索，逐条保留标题与来源页；地名经百度地图联想核验；
>    气象来自 Open-Meteo（CC-BY 4.0）；卫星影像来自 Esri World Imagery（保留署名）；
>    区界与区中心来自 DataV.GeoAtlas。
> 3. **360° 实景**：`data/guangdong/panoramas/` 下生成 2 个卫星瓦片极坐标拼接的航拍球幕
>    （增城稻田、黄埔果园水塘）+ 1 个真实地面照片羽化拼接的 360 环视，页面内可拖动/触屏环视、缩放、自动旋转。
> 4. **学校周边**：以天河珠吉路一带为中心做 8 km 影像绿度扫描，给出最近绿地/农田候选斑块距离与实拍，
>    明确标注为影像判读而非土地确权。
> 5. **可达性声明**：Google Maps / Wikimedia / OSM Overpass 在当前网络下不可达，未取数、未伪装、未编造。
> 6. **数据库同步**：`cloud/data/agri.db` 新增 `township_farm`、`farm_panorama`、`township_meta`
>    三表并启动自愈灌数；本地 MariaDB 同步写入同名自建表，不触碰用户/业务表。
> 7. **公网入口同步改版**：`https://lemonbaby2.github.io/agri-entry/` 由跳转页升级为与软件同款绿色导航 +
>    侧栏的公开看板，静态携带 21 市与 27 镇街影像、实测气象、3 个 360 全景与 3 组拼接验证指标，
>    任何设备打开即可先看到全部地图数据，再点「进入平台」登录使用完整功能。

> **v1.0.11 新增（2026-12-01：电脑手机都能打开 + 全站手机端适配）**
> 1. **入口修复**：按要求下线并重新发布应用，发布校验 `verified: true`；对外统一用 GitHub 落地页
>    （进入按钮 + 二维码 + 一键复制完整链接），从源头杜绝「链接不完整」。
> 2. **手机端全站适配**：新增 `frontend/src/assets/mobile-shell.css`，顶栏加可点汉堡菜单、
>    标题单行省略、栅格强制单列、表格横向滚动、弹窗/抽屉不溢出；3D 数字孪生页三栏改竖排
>    （3D 画布在上、点位列表与详情在下），并用 `ResizeObserver` 跟随容器尺寸重算相机，消除手机黑屏。
> 3. **云端补齐只读接口**：`/statistic/dashboard`、`/statistic/dashboard/summary`、`/statistic`、
>    `/agri-report/daily`、`/aether/weather/now`、`/aether/device/status`。首页农情日报、
>    3D 页 21 个地块、监测大屏不再「暂无数据」，数据源仍是广东 21 市实测（Esri + Open-Meteo）。
> 4. **一键体验**：登录页新增「一键体验演示账号」，账号 `demo / demo123456`，启动自愈创建，
>    评审或参观者无需注册即可看到完整数据。
> 5. **数据不丢**：`cloud/data/agri.db` 纳入版本库（原先被 `*.db` 忽略，每次重新发布账号全清空）。
> 6. **验收**：桌面 1500×950 与 iPhone 390×844 双端各 21 页逐页截图，控制台错误 0，
>    横向溢出 0；手机端无 WebSocket 报错（云端不发起 WS 连接）。

> **v1.0.10 新增（导航内直接看 21 市真实数据 + 网站数据库同步）**
> - **左侧导航新增「广东农田实景」**：点开即 21 市卡片墙，每市一张卫星实景图 + 实测气温/湿度/风速/降水 + 土壤含水量进度条，支持按温度/土壤排序、按地名或行政区划码搜索、点卡片看大图与完整溯源。
> - **云端站点数据库同步**：`cloud/data/agri.db` 新增 `field_evidence` / `farm_scene` / `farm_scene_photo` / `agri_post` 四张表，由 `data/guangdong/seed_cloud_guangdong.py` 从同一份 `field_evidence.json` 灌入 21 市数据，网站与软件看到的是同一批数字。
> - **云端开放只读接口**：`/guangdong/cities`、`/guangdong/summary`、`/community/scene/list`、`/community/feed`、`/community/stats`，网站「农友圈」「农场实景孪生」不再是空页。
> - **修掉图片字段格式 bug**：农友圈 `images` 统一为逗号分隔字符串并返回 `imageList`，解决本机农友圈 20 条心得图片 400 的问题。
> - **验收**：本机与云端各 21 个页面零 console error，`verify_all_pages.py` 21 页全部有内容。

> **v1.0.9 新增（广东 21 市农田实景证据包）**
> - **21 市卫星实景**：每市中心周边约 0.2°×0.2° 的 Esri World Imagery 导出图，随安装包内置，来源与署名可追溯。
> - **3D/实景孪生非空**：21 个 `farm_scene` + 21 张 `farm_scene_photo` + 21 条带来源的农友圈心得，打开「实景孪生」即可逐市查看。
> - **独立证据页**：`http://127.0.0.1:9090/guangdong-evidence.html`（云端 `/app/guangdong-evidence.html`），21 张卡片展示卫星图、Open-Meteo 实测气象、作物参考与许可来源。
> - **数据口径诚实**：当前网络无法复核广东统计年鉴 21 市官方面积，系统明确不写伪面积；卫星图不冒充地面手持照片，作物标签标注为产业布局参考。
> - **全量验收**：20 个导航页全部有内容、零 console error；证据页 21 张卡片、21 张图片全部加载成功。

> **v1.0.8 新增（安装器与运行时完整性修复）**
> - **修复升级安装中断**：安装前按安装目录精确关闭旧版 `pythonw.exe` / `QtWebEngineProcess.exe` / `java.exe` / `mysqld.exe`，解决截图中的 `libssl-3.dll` 拒绝访问（错误代码 5）；不误杀无关程序。
> - **默认安装到 D 盘**：有 D 盘且剩余 ≥2GB 时默认 `D:\AgriSmartPlatform`，否则回退系统盘；不再沿用旧版 C 盘路径，旧数据不删除。
> - **修复启动闪退**：补齐嵌入式 Python 的 `python312.zip` 标准库（`encodings` 等），并隔离外部 `PYTHONPATH/PYTHONHOME`，避免 WorkBuddy/IDE/Anaconda 环境变量污染。
> - **公网入口校准**：永久入口与云端入口实测 HTTP 200；失效的 Tailscale 固定域名从入口页、README 与使用说明中移除。
> - **本机验收**：D 盘安装完成并启动，`/health`、`/api/health`、`/app/`、`/app/login` 全部 HTTP 200。

> **v1.0.7 新增（广东真实数据接入与全链路打通）**
> - **3D 数字孪生黑屏修复**：恢复 9 张缺失的 Three.js 贴图（grass/soil/rain/snow/smoke），灌入广东 21 市真实地块，打开即见 21 块农田与作物模型。
> - **广东省真实公开数据**：接入 Open-Meteo（CC-BY 4.0）21 地市实测气温/湿度/降水/土壤含水量/日照，DataV.GeoAtlas 21 市行政边界；复现脚本 `data/guangdong/fetch_guangdong_data.py` + `seed_guangdong.py`。
> - **GIS 农场地图零 Key 降级方案**：未配置高德 JS Key 时，自动用公开行政边界 SVG 渲染广东 21 市地块分布，点击联动详情；配置 Key 后自动切回高德卫星底图。
> - **全链路验收**：`verify_all_pages.py` 20 个导航页逐页截图 + 控制台错误统计，全部有内容、零报错。
> - **内测修复**：补建缺失的 `online_sale` 表（产销协同中心 500）、土壤体积含水量归一化（原全误报「缺水」）、MultiPolygon 解析 NaN、降级地图空指针。

安装包内置、目标机无需预装任何环境：

| 组件 | 内置方案 | 体积 |
|---|---|---|
| Java | jlink 裁剪 JRE 17（24 模块 + 中英文 locale） | 46 MB |
| Python | 3.12.8 embeddable + 钉版依赖（flask/waitress/numpy/opencv/onnxruntime/PySide6） | 295 MB |
| 数据库 | 便携 MariaDB 11.4.14（裁剪 50 个工具，仅留 mysqld/mysql/mysqladmin） | 63 MB |
| 数据库文件 | 预置 `smart-agriculture` 库 37 张表，开箱即用 | 147 MB |
| 视觉推理 | ONNX Runtime CPU（替代 5.2 GB 的 PyTorch） | 54 MB 权重 |
| 公网隧道 | cloudflared 2026.8.2 | 53 MB |

**关键决策：把推理后端从 PyTorch 换成 ONNX Runtime。**
原实现依赖 torch，本机 torch 目录 5.2 GB（含 CUDA 库），打进安装包不现实。
导出为动态形状 ONNX 后，运行时只需 40 MB，且在 18 张 PlantDoc 真图上与
`.pt` 推理结果 **18/18 完全一致，Top1 置信度偏差 0.0000**（脚本 `vision/verify_onnx.py`）。

> 复刻 ultralytics 时踩到的坑：单图推理走 `rect=True`，输入是**按 stride 对齐的最小矩形**
> （如 960×540 的图实际喂 384×640），不是 640×640 正方形。第一版按正方形 letterbox
> 复刻，吻合率只有 97.1% 且玉米样本置信度漂移 0.22；改为最小矩形后归零。

### 同源部署的两个必修点

1. **前端挂 `/app/` 子路径**（`VUE_APP_SPA_BASE=/app/`）。后端有 `/inventory`、`/notice`、
   `/role`、`/sales` 等大量与页面路由同名的"类级根 GET"接口，前端若放根路径，
   用户刷新页面会被 API 抢走，返回一段 JSON 而不是页面。
2. **静态资源与 `/app/**` 必须从 JWT 拦截器白名单放行**，否则浏览器连 index.html
   都取不到，直接 401 白屏。

---

## 一、这个系统解决什么问题

现有农业视觉项目大多停在"图像分类准确率 96%"这一层——它能告诉你"这片叶子有病"，但不能告诉你：

- 病斑占了叶片多少？是初期还是要毁田？
- 叶色偏黄到底是病害还是缺氮？
- 今天棚里 26 ℃、湿度 92%，这个病接下来会不会扩散？
- 我现在到底该打什么药、多少倍、多久一次、采前多少天必须停？

**慧眼农诊把这些串成一条链：识别 → 定量 → 归因 → 决策。** 输出不是标签，是一份能直接照着做的防治方案。

---

## 二、垂直专注点在哪

| 通用"智慧农业平台" | 本系统 |
|---|---|
| 地块、设备、订单、溯源、大屏全都做 | **只做作物健康诊断这一件事** |
| 输出"病害：早疫病 92%" | 输出病害 + 病斑定量 + 严重度 + 病灶位置 |
| 单一图像分类 | 图像 + 叶色统计 + 环境传感器**三源交叉验证** |
| 结论交给农技员判断 | 直接给药剂、剂量、间隔、安全间隔期 |
| 模型固定四作物 | 缺素推断覆盖任意作物（基于叶色规律，不依赖训练） |

差异的实质：**别人在回答"这是什么"，本系统在回答"这意味着什么、该做什么"。**

---

## 三、架构

```
┌──────────────────────────────────────────────────────────┐
│  前端  Vue 3 + Element Plus                              │
│  作物诊断页：上传 → 结果 → 防治方案 → 历史回溯            │
└───────────────────────┬──────────────────────────────────┘
                        │ HTTP (9090)
┌───────────────────────▼──────────────────────────────────┐
│  主后端  Spring Boot 3.4.5 + MyBatis-Plus + MariaDB      │
│  来源：帮帮农 springboot 框架（JWT / 拦截器 / 统一返回）  │
│  · CropDiagnosisController  诊断编排 + 落库 + 统计        │
│  · diagnosis_record 表      每次诊断可回溯                │
└───────────────────────┬──────────────────────────────────┘
                        │ HTTP (5000)
┌───────────────────────▼──────────────────────────────────┐
│  视觉诊断服务  Flask + Ultralytics YOLO（CPU 推理）       │
│  · 4 作物 23 类病害检测（权重来自帮帮农 disease_weights） │
│  · 成熟度检测（ripeness_best.pt）                        │
│  · 叶色统计：HSV 分割 + 绿度指数 ExG                      │
│  · 缺素推断：叶色空间分布规则                             │
│  · 环境规则引擎：温湿度 → 病害风险区间                    │
└───────────────────────┬──────────────────────────────────┘
                        │
┌───────────────────────▼──────────────────────────────────┐
│  知识库  disease_kb.json                                  │
│  23 类病害 × 症状/病原/发病条件/48 条药剂方案/农事/预防   │
│  6 类缺素 + 4 条环境-病害关联规则                         │
└──────────────────────────────────────────────────────────┘
```

---

## 四、两个参考仓库各自用在哪

### 1. 帮帮农 bang-bang-agro（Gitee）

| 用途 | 说明 |
|---|---|
| ✅ **主后端框架** | 完整沿用 Spring Boot 3.4.5 + MyBatis-Plus + JWT + 统一 Result 封装 + 拦截器体系 |
| ✅ **前端框架** | Vue 3 + Element Plus + Three.js + ECharts，路由与侧边栏直接扩展 |
| ✅ **病害权重** | `TomatoDetection/disease_weights/` 下 4 个 `.pt`（玉米/水稻/草莓/番茄）原样复用 |
| ✅ **数据库表结构** | 36 张原有业务表（地块/设备/预警/知识库/Agent）全部保留可用 |
| 🟡 **Spring AI Agent** | 保留但未启用（需云端 key）；诊断链走确定性规则，不依赖大模型 |
| ❌ **OneNET / 高德 / 豆包** | 属外部云服务，本部署未配置，不影响诊断主链 |
| ❌ **原 TomatoDetection GUI** | 依赖 PyQt5，不适合服务端；已重写为 Flask 服务 |

### 2. AgML（GitHub，356★ Apache-2.0）

| 用途 | 说明 |
|---|---|
| ✅ **数据集接入层** | 装在独立 venv（`.venv_agml`），用于拉取公开农业数据集 |
| ✅ **数据管道** | 为后续扩充作物类别提供统一的数据加载规范 |
| ⚠️ **未装进主环境** | AgML 会把 numpy 升到 2.x，会破坏 `dl` 环境里 torch/ultralytics 的兼容性，故隔离安装 |

### 3. PlantDoc（GitHub，473★ CC-BY-4.0）

- 13 种植物、27 个类别、2,598 张田间实拍
- 本部署用途：**交叉验证集**（18 张样本，验证模型在非训练分布上的真实表现）
- 后续用途：微调玉米灰斑病与疫病混淆问题

---

## 五、目录结构

```
agri-smart-platform/
├── backend/                    Spring Boot 主后端（源自帮帮农）
│   └── src/main/java/com/farmland/intel/
│       ├── controller/CropDiagnosisController.java   ← 新增
│       ├── entity/DiagnosisRecord.java               ← 新增
│       └── mapper/DiagnosisRecordMapper.java         ← 新增
├── frontend/                   Vue 3 前端（源自帮帮农）
│   └── src/views/CropDiagnosis.vue                   ← 新增
├── vision/                     视觉诊断服务
│   ├── diagnosis_service.py                          ← 新增
│   ├── model/                  5 个权重（4 作物 + 成熟度）
│   └── .venv_agml/             AgML 隔离环境
├── knowledge/
│   └── disease_kb.json         知识库
├── data/test_samples/          18 张 PlantDoc 验证样本
└── docs/                       启动日志与测试脚本
```

---

## 六、启动

三个进程，按顺序起：

```bash
# 1. 数据库（MariaDB 绿色版，端口 3306）
E:/现代信息/_tools/mariadb-11.4.14-winx64/bin/mysqld.exe \
  --defaults-file="E:/现代信息/_tools/mariadb_data/my.ini" --console

# 2. 视觉诊断服务（端口 5000）
cd E:/现代信息/agri-smart-platform/vision
/d/Anaconda/envs/dl/python.exe diagnosis_service.py

# 3. 主后端（端口 9090）
cd E:/现代信息/agri-smart-platform/backend
E:/现代信息/_tools/apache-maven-3.9.9/bin/mvn spring-boot:run

# 4. 前端（端口 8080）
cd E:/现代信息/agri-smart-platform/frontend
npm run serve
```

访问 `http://localhost:8080` → 侧边栏「作物诊断」。

---

## 七、接口

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/crop-diagnosis/analyze` | 上传图片 + 可选 crop_type/conf/temp/humidity，返回完整诊断并落库 |
| GET | `/crop-diagnosis/models` | 4 作物 23 类清单 |
| GET | `/crop-diagnosis/knowledge` | 完整知识库 |
| GET | `/crop-diagnosis/history` | 历史诊断记录 |
| GET | `/crop-diagnosis/stats` | 结论分布、病害排名、平均健康指数 |

视觉服务（5000）对外：

| 路径 | 说明 |
|---|---|
| `POST /api/diagnose` | 完整诊断 |
| `POST /api/detect/disease` | 仅病害（兼容帮帮农原接口） |
| `POST /api/detect/ripeness` | 仅成熟度 |
| `POST /api/detect/both` | 双检 |
| `GET /api/models` / `/api/kb` / `/api/health` | 元数据 |

---

## 八、四个核心算法

### 1. 叶色构成统计（不靠训练，任意作物可用）

HSV 空间切分三类叶片像素：
- 绿色 H∈[35,85] & S≥40 & V≥40
- 黄色 H∈[20,34] & S≥40 & V≥60
- 褐色 H∈[5,19] & S≥40 & V≥25

得到黄化率、褐变率、叶片占画面比，再算绿度指数 `ExG = (2G−R−B)/255`。

### 2. 病斑面积：框只定位，不充面积

**踩过的坑**：最初用 YOLO 检测框的矩形面积当病斑面积，玉米锈病算出"病斑占叶片 98%"——因为框里有大量健康组织。

修正后：统计**落在检测框内、且属于黄/褐变**的像素，再除以叶片像素。同一张图从 98% 降到 23%，才有意义。

### 3. 缺素推断：看空间分布，不看平均色

| 规律 | 判据 |
|---|---|
| 缺氮 | 下部老叶黄化率 > 上部 ×1.35 |
| 缺钾 | 叶缘褐变率 > 叶心 ×1.6 |
| 缺镁 | 黄化 ≥22% 但绿色仍 ≥45%（脉间黄化、叶脉保绿） |

**关键约束**：检出病害且病斑 ≥10% 时，病斑自身的黄化会污染缺素判据，此时缺素置信度打对折并显式标注"受病害干扰，仅供参考"。实测中番茄早疫病的缺镁置信度从 0.657 降到 0.328。

### 4. 环境交叉验证

温湿度落入区间即触发规则，例如 `humidity>85 & 15≤T≤28` → 真菌病害高发，提示重点查下部老叶与花器。这把"今天该防什么"从经验变成可计算。

---

## 九、实测结果

### 病害识别（PlantDoc 真实标注样本，18 张）

| 作物 | 命中 | 说明 |
|---|---|---|
| 番茄 | **8/9** | 早疫/晚疫/斑枯/花叶各 2 张全对；叶霉病 1 张误判晚疫 |
| 玉米 | **4/6** | 大斑病、锈病全对；**灰斑病 2 张均误判为大斑病** |
| 草莓 | — | 健康叶正确判为无检出 |
| **合计** | **13/16 = 81.2%** | 平均单张 100–300ms（CPU） |

**已知缺陷（不掩饰）**：玉米灰斑病与疫病形态高度相似（都是顺叶脉长条斑，区别在灰斑严格受叶脉限制、边缘整齐，大斑呈梭形）。这是模型能力边界，靠改规则修不了，需用 PlantDoc 的 `Corn Gray leaf spot` 数据微调。草莓模型 7 类中未收录"健康"类，故健康结论由叶色指标推断，已在返回中注明。

### 端到端

```
番茄早疫病 + 26℃/92%  →  131ms  →  早疫病 · 中度 · 病斑 23%
                                  5 条立即处置 + 2 条药剂（含安全间隔期）
                                  环境命中：真菌病害高发区间
玉米锈病 + 31℃/45%    →  命中红蜘蛛暴发风险区间
草莓健康叶             →  判为健康，并注明"模型无健康类，此结论由叶色推断"
```

---

## 十、与智农宝的关系

智农宝《农业数据全书》（31 省 1980–2024 面板 + 广东 21 市）在本系统中的定位是**区域农业背景库**，不是主产品或展示层：

- 解释"这个作物在当地的价格与产业地位"
- 为"这批发往哪里"提供区域产销背景
- 其"数字不许编造、缺口径就声明缺失"的机制，延伸为本系统"无病斑不给病害结论、缺素受干扰必须标注"的同一条原则

---

## 十一、已知限制

1. **玉米灰斑病与疫病混淆**——需数据微调，暂靠人工复核提示兜底
2. **缺素推断是启发式**——基于叶色分布规律，不能替代土壤检测；已标注置信度与干扰提示
3. **单叶拍摄**——根系、株型不在诊断范围，系统不承诺未覆盖的能力
4. **药剂方案需本地校准**——剂量为常规推荐，实际须以当地农药登记标签与农技部门指导为准，页面已显式警示
5. **GPU 未启用**——本机 RTX 5060 Ti（sm_120）超出当前 PyTorch 支持范围（最高 sm_90），已强制 CPU 推理；换 cu128 版本可恢复 GPU

---

## 十二、许可与来源

| 组件 | 来源 | 许可 |
|---|---|---|
| Spring Boot 后端框架 | bang-bang-agro（Gitee） | 见原仓库 LICENSE |
| Vue 前端框架 | bang-bang-agro（Gitee） | 见原仓库 LICENSE |
| 病害权重（4 作物） | bang-bang-agro | 随原仓库 |
| AgML | Project-AgML/AgML | Apache-2.0 |
| PlantDoc 验证样本 | pratikkayal/PlantDoc-Dataset | CC-BY-4.0 |
| 知识库与诊断算法 | 本项目自建 | — |

---

## 系统定位与服务立场

面向农户、合作社与政府三类用户的职责边界、系统逻辑闭环、现有模块与可视化能力、
以及对接"十五五"规划的可核验口径，见 [`docs/系统定位_服务农民与政府.md`](docs/系统定位_服务农民与政府.md)。

---

## 相关仓库

| 仓库 | 用途 |
|---|---|
| [lemonbaby2/agri-smart-platform](https://github.com/lemonbaby2/agri-smart-platform) | GitHub 主仓库（源码 + Releases 下载） |
| [li-zipeng123/agri-smart-platform](https://gitee.com/li-zipeng123/agri-smart-platform) | Gitee 国内镜像（源码 + 安卓 APK 附件） |
| [lemonbaby2/agri-entry](https://github.com/lemonbaby2/agri-entry) | 手机/微信分享用的无参数永久跳转入口 |
| [lemonbaby2/challenge-cup-report](https://github.com/lemonbaby2/challenge-cup-report) | 挑战杯科技发明制作类作品报告与原创图表构建源码 |
| [lemonbaby2/zhinongbao-agri-data-book](https://github.com/lemonbaby2/zhinongbao-agri-data-book) | 智农宝数据手册与阅读器 |

### 安装包下载：GitHub 与 Gitee 的分工

Gitee 免费仓库**单附件上限 100 MB**。自 1.0.34 起，Windows 安装包与源码包按 **90 MB 分卷**上传 Gitee Release，两个平台都能拿到完整交付物。

| 交付物 | 大小 | GitHub Releases | Gitee 发行版 |
|---|---|---|---|
| `AgriSmartPlatform-Setup-1.0.34.exe` | 702 MB | ✅ 单文件 | ✅ 8 个分卷（`*.exe.part-00` … `part-07`） |
| `AgriSmartPlatform-src-1.0.34.zip` | 444 MB | ✅ 单文件 | ✅ Git 仓库已完整同步（1435 文件） |
| `AgriSmartPlatform-src-1.0.34-lite.zip` | 18 MB | — | ✅ 精简包（代码/文档/配置全保留，去大资源）单文件 |
| `app-release.apk` | 9.6 MB | ✅ | ✅ 单文件（含 BT04A 原生 SPP） |
| 扫码二维码 / 技术文档 | < 1 MB | ✅ | ✅ |

**Gitee 分卷合并**（在 Release 页面下载全部分卷到同一目录）：

```bat
  copy /b AgriSmartPlatform-Setup-1.0.34.exe.part-* AgriSmartPlatform-Setup-1.0.34.exe
```

合并后用 `certutil -hashfile <文件> SHA256` 校验，完整值见 `installer/latest.json`。详见 Release 附件的 `README-合并说明.txt`。**代码、文档、APK、安装包在 Gitee 上现已完整同步。**

