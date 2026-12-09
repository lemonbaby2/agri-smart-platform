# v1.0.42 发布说明

广州四区（黄埔/增城/番禺/南沙）农田数字地图每日自动更新。

- 50 个镇街 Esri 真彩色卫星影像 + Open-Meteo 实测气象 + 搜狗实景 + 百度地名核验；全景 4 处
- SIFT+RANSAC 投影拼接视觉验证：地面弱配准 8.53%，增城/南沙卫星内点率 97.94%/83.33%
- 卫星实景：Sentinel-2 L2A 最近过境 2026-12-09（S2B 云量 98.23%），8 样点 NDVI/NDWI/NDBI 作物水体分类 + FSRCNN x4 超分
- 近村实景拼接：校园 12 km 内 12 处 z19（0.275 m/px）farmland/orchard/河道/鱼塘拼图
- 前端、云端 SQLite、公网入口静态资源同步；安装包版本 1.0.42

产物：AgriSmartPlatform-Setup-1.0.42.exe（702.4 MB）、AgriSmartPlatform-src-1.0.42.zip（410.5 MB）。
