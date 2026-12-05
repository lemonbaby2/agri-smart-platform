# 慧眼农诊智慧农业平台 v1.0.22

每日自动更新（2026-12-05 06:00:55–06:43:22，1 轮，success=true，42m27s）。

## 本轮数据
- 广州 11 区 + 黄埔/增城/番禺/南沙 50 个镇街代表点；黄埔 14、增城 13、番禺 14、南沙 9。
- 360° 全景 4 处；Esri 真彩色影像 + Open-Meteo 实测气象 + 搜狗实景 + 百度地名核验。
- SIFT+RANSAC 投影拼接：增城 z15/z16 内点率 97.94%、重投影误差 0.263 px；南沙 83.33%、0.398 px；地面照片因非同期航拍仅 8.53%（弱配准，仅作视觉参考）。
- 卫星实景 8 个样点；最近 Sentinel-2 L2A 过境 2026-11-29（S2B，云量 0.23）；NDVI/NDWI/NDBI 作物水体分类 + FSRCNN x4 超分。
- 近村实景拼接 12 处（farmland/orchard/river/water，z19 约 0.275 m/px），产物落 static/satellite/villages。

## 交付
- 源码包 AgriSmartPlatform-src-1.0.22.zip（363.7 MB）
- 安装程序 AgriSmartPlatform-Setup-1.0.22.exe（506.3 MB，ISCC 中文语言包编译）
- 主站：https://brics-agent-prep.app.workbuddy.host/?sharecode=QQTKP5VRM6
- 第二入口：https://pc-20251018bohh.tail83f79e.ts.net/app/

## 说明
- 本轮卫星实景（STAC 检索最近过境）执行超时、近村拼接 OSM Overpass 四镜像拒连，均为软项，沿用上一轮已落盘产物；本地 MariaDB 灌入软失败（服务未启动），云端 SQLite 已刷新 50 镇街 / 4 全景。
- Gitee 主仓库、GitHub 公网入口仓库均已推送成功。
