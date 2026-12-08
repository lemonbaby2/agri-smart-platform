# 智慧农业数字平台 v1.0.38 发布说明

发布日期：2026-12-09（广州四区农田每日自动更新 · 1 轮）

## 本轮数据
- 广州四区 50 个镇街农田证据（黄埔区 14 / 增城区 13 / 番禺区 14 / 南沙区 9），4 张 360° 全景
- 投影拼接视觉验证 3 例：地面弱配准内点率 8.53%（重投影误差 2.63 px，仅参考）；增城卫星 97.94%（0.26 px）；南沙卫星 83.33%（0.40 px）
- 卫星实景 8 个样点，最近 Sentinel-2 L2A 过境 2026-12-06（S2A，云量 97.84%，作物分类沿用 11-29 无云影像）
- 近村实景拼接 12 处（farmland / orchard / river / water，z19 0.275 m/px），落盘 static/satellite/villages
- 云端 SQLite 刷新 50 镇街 / 4 全景；本地 MariaDB 灌入因服务未启动跳过（软项）

## 交付物
- 源码包：AgriSmartPlatform-src-1.0.38.zip
- 安装程序：AgriSmartPlatform-Setup-1.0.38.exe（InnoSetup 中文语言包编译）

## 公网入口
- 主站：https://brics-agent-prep.app.workbuddy.host/?sharecode=QQTKP5VRM6
- 备用入口：https://pc-20251018bohh.tail83f79e.ts.net/app/
- 两入口「一键体验演示账号」登录及工作台接口均验证 200
