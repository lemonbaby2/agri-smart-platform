# 广州四区农田数字地图每日更新 v1.0.33

发布日期：2026-12-08

## 本轮数据
- 黄埔区 / 增城区 / 番禺区 / 南沙区共 **50 个镇街**代表点（黄埔 14 / 增城 13 / 番禺 14 / 南沙 9），4 张 360° 全景。
- Esri 真彩色卫星影像 + Open-Meteo 实测气象 + 搜狗实景照片 + 百度地名核验。
- SIFT+RANSAC 投影拼接验证 3 例：地面弱配准 8.53%（RMSE 2.63 px）、增城卫星 97.94%（0.26 px）、南沙卫星 83.33%（0.40 px）。
- 卫星实景：8 个样点，最近 Sentinel-2 L2A 过境 **2026-12-06**（S2A，云量 97.84%；分类采用 2026-11-29 无云影像），Esri z18/z19（0.27–0.55 m/px），NDVI/NDWI/NDBI 作物水体分类 + FSRCNN x4 超分。
- 近村实景拼接：OSM 定位校园 12 km 内地物，本轮三个 Overpass 镜像（overpass-api.de / kumi.systems / private.coffee）均返回 502 或空响应，仅取到 **2 处河道 z19（0.275 m/px）** 拼接图；farmland/orchard 锚点未更新，沿用既有产物。

## 平台更新
- 本地云端 SQLite 刷新 50 镇街 / 4 全景；前端重建并同步云端 webapp、安装版与公网入口静态资源。
- 双公网入口均可用：主站（sharecode=QQTKP5VRM6）与 Tailscale Funnel 第二入口，demo 账号可登录进入工作台。

## 安装包
- `AgriSmartPlatform-src-1.0.33.zip` 源码包（约 365.7 MB）
- `AgriSmartPlatform-Setup-1.0.33.exe` Inno Setup 安装包（约 693.3 MB，含中文语言包）

## 说明
- 仅用于教学与科研演示；卫星瓦片来源 Esri / Maxar / Earthstar Geographics / Sentinel-2 (ESA)，转发须保留署名。
- 本地 MariaDB 灌入因服务未启动跳过（软项，不影响云端数据）；云端 SQLite 已正常刷新。
