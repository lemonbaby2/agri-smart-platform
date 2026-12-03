## v1.0.16 · 卫星实景近村拼接 + 第二条公网入口

### 卫星实景
- 新增「近村实景拼接」12 处：4 处农田（含畦垄/大棚/菜地）、4 处果园（成行果树/苗圃）、2 处河道（乌涌下游水道、珠江航道，均为看图确认有明水）、2 处鱼塘水体，全部取自 Esri z19（0.275 m/px，351 m 幅宽）。
- Sentinel-2 L2A（AWS Element84 STAC）波段分析：NDVI/NDWI/NDBI 出作物-水体-裸土-建成区分类图与假彩色合成图，附最近过境日期与云量。
- 校园 30 km 圈同源瓦片中转 `/satellite/tile/{z}/{x}/{y}`：浏览器不再直连境外域名，避开 ORB/CORS 灰底；z<=17 落盘缓存、z18/z19 按需中转，最细 0.27 m/px。
- 修掉一处真实性坑：珠村/吉山一带 OSM 标注的「涌」多数已暗渠化，按线取点拍出来是绿化带，因此河道改用人工验图锚点。

### 双公网入口
- 主入口：WorkBuddy 发布域名（托管云数据库账号，重发不丢号）。
- 第二入口：Tailscale Funnel `https://pc-20251018bohh.tail83f79e.ts.net/app/`，自有后端 + 本机账号库，不依赖 workbuddy.host。
- 前端云桥改为按域名分流：`*.workbuddy.host` 走云库，其它域名（ts.net / localhost）走自有后端 `/user/*`。

### 每日 06:00 自动更新
- 流水线新增：近村实景拼接、安装包重建（版本号自增 + 源码 zip + Inno Setup exe，中文语言包随仓库）。

### 安装包
- `AgriSmartPlatform-Setup-1.0.16.exe`（506 MB）、`AgriSmartPlatform-src-1.0.16.zip`（359 MB）。
- Gitee 单附件上限 100 MB，故 Gitee 侧提供 7z/分卷切分件并附合并说明；完整单文件请走 GitHub Release。
