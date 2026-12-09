# App 打包与蓝牙使用说明

> 目标：把网页版装进手机，变成能扫蓝牙传感器、能扫信标打卡的原生 App。

## 一、为什么必须打包成 App

| 环境 | 能否连蓝牙 |
|---|---|
| 安卓 Chrome | 能（Web Bluetooth） |
| 安卓微信内置浏览器 | 不能 |
| iPhone Safari / 微信 | **不能，Apple 至今不开放 Web Bluetooth** |

评审老师大多用 iPhone，所以「网页连蓝牙」这条路走不通，必须打包。

## 二、技术选型

| 方案 | 代码复用 | APK | iOS | 小程序 |
|---|---|---|---|---|
| Capacitor（本方案采用） | ~95% | 一条命令 | 需 Mac 或云构建 | 不支持 |
| uni-app | ~70% | 云打包 | 云打包免 Mac | 支持 |
| Flutter | ~10% | 支持 | 需 Mac | 不支持 |

选 Capacitor 的原因：现有 Vue3 + Vite 代码几乎不用改，插件生态成熟
（`@capacitor-community/bluetooth-le` 支持扫描、连接、GATT 读写、通知订阅）。

## 三、环境要求

| 组件 | 版本 | 本机位置 |
|---|---|---|
| Node.js | 20+（实测 22.22.2） | 系统 PATH |
| JDK | **21**（Capacitor 7 插件强制要求） | `D:\javajdk21\jdk-21.0.13.1+2` |
| Android SDK | platform-tools + platforms;android-35 + build-tools;35.0.0 | `D:\Android\Sdk` |
| Gradle | 8.11.1（wrapper 自动下载） | `~/.gradle` |

> JDK 17 不够：Capacitor 7 的所有插件 `sourceCompatibility = VERSION_21`，
> 用 17 编译会报 `Cannot find a Java installation ... languageVersion=21`。

## 四、打包命令

```bash
cd frontend

# 1. 构建 App 专用产物（输出到 dist-app，不含 3D 模型贴图）
npm run build:app

# 2. 同步到 Android 工程
npx cap sync android

# 3. 编译
cd android
export JAVA_HOME="D:/javajdk21/jdk-21.0.13.1+2"
export ANDROID_HOME="D:/Android/Sdk"
./gradlew assembleRelease --no-daemon
```

产物：

```
android/app/build/outputs/apk/release/app-release.apk   # 约 9.5 MB，已签名
android/app/build/outputs/apk/debug/app-debug.apk      # 调试版，约 103 MB
```

一键脚本（Windows）：

```bash
npm run app:apk     # build:app + cap sync + assembleDebug
```

## 五、关键配置说明

### 1. 两套构建产物不要混用

| 命令 | 输出目录 | 用途 | 是否含 3D 资源 |
|---|---|---|---|
| `npm run build` | `dist` | 网页版 / 安装包内嵌 | 含（models 38M + textures 19M） |
| `npm run build:app` | `dist-app` | 手机 App | 不含（7.1M） |

> `capacitor.config.ts` 的 `webDir` 必须等于 `dist-app`。曾错配成旧目录 `dist-spp`，
> 导致 APK 打进几周前的旧前端（网站/安装包已更新而 App 没变）；已于 2026-12-09 修正。

3D 数字孪生页面（FarmMap3D）在手机上打开会因缺资源而空白，
这是刻意取舍：手机跑 three.js 3D 农场的体验本来就差，去掉能省 95MB。

### 2. App 里的接口地址

WebView 的页面源是 `https://localhost`，没有同源后端，
所以接口基址必须是绝对地址，不能用安装包那套 `/`。

- 默认值写在 `.env.capacitor` 的 `VUE_APP_API_BASE_URL`，默认指向云端账号中心
  `https://brics-agent-prep.app.workbuddy.host`，本机可关机也能注册登录
- App 访问 `.host` 时，请求拦截器会自动补 `?sharecode=QQTKP5VRM6`，并把自定义
  `token` 头换成网关允许的 `Authorization: Bearer ...`；本地后端仍用 `token` 头
- 运行时可在 App 内「现场巡检 → 连接设置」里改，存 localStorage 的 `agri_api_base`
- 现场无外网时可填局域网地址，例如 `http://192.168.1.100:9090`，此时不会追加 sharecode

### 3. 路由必须用 hash

`.env.capacitor` 里 `VUE_APP_ROUTER_MODE=hash`。
WebView 没有 SPA 回退，history 模式下刷新或深链会 404。

### 4. 权限清单（AndroidManifest.xml）

```xml
<uses-permission android:name="android.permission.BLUETOOTH" android:maxSdkVersion="30" />
<uses-permission android:name="android.permission.BLUETOOTH_ADMIN" android:maxSdkVersion="30" />
<uses-permission android:name="android.permission.BLUETOOTH_SCAN" />
<uses-permission android:name="android.permission.BLUETOOTH_CONNECT" />
<uses-permission android:name="android.permission.ACCESS_FINE_LOCATION" />
<uses-permission android:name="android.permission.ACCESS_COARSE_LOCATION" />
<uses-feature android:name="android.hardware.bluetooth_le" android:required="false" />
```

- Android 12+ 用 `BLUETOOTH_SCAN` / `BLUETOOTH_CONNECT`
- Android 11 及以下扫描 BLE **强制要求定位权限**，少一个会「扫不到任何设备且不报错」
- `usesCleartextTraffic="true"` 必须开，否则填 `http://` 局域网地址会被拦

### 5. 中文路径问题

项目路径含「现代信息」，Android Gradle Plugin 默认拒绝，需要
`android/gradle.properties` 里的：

```properties
android.overridePathCheck=true
```

## 六、签名

- keystore：`frontend/android/agri-release.keystore`
- alias：`bangbangagro`
- 口令：`agri2026`（写在 `app/build.gradle` 的 signingConfigs 里）

> 这个 keystore 必须保存好。丢了就没法给已安装的用户推送升级包，
> 只能让用户卸载重装。

## 七、iOS 打包

```bash
npx cap add ios
npx cap sync ios
npx cap open ios     # 需要 macOS + Xcode
```

硬性门槛：

| 项目 | 要求 |
|---|---|
| 开发机 | 必须是 Mac（或用 Codemagic / EAS 云构建） |
| 开发者账号 | Apple Developer Program **$99/年** |
| 免费账号 | 证书 7 天过期、最多 3 台设备、不能上架 |
| Info.plist | 必须加 `NSBluetoothAlwaysUsageDescription` |

没有 Mac 时，推荐用 Codemagic 云构建：连 GitHub 仓库，图形界面选 Capacitor 模板即可出 ipa。

## 八、蓝牙在系统里的用途

### 1. 传感器读数（现场巡检 → 蓝牙传感器）

支持蓝牙标准环境感知服务（Environmental Sensing Service, 0x181A）：

| 特征值 | UUID | 换算 |
|---|---|---|
| 温度 | 0x2A6E | sint16 / 100，单位 ℃ |
| 湿度 | 0x2A6F | uint16 / 100，单位 %RH |
| 气压 | 0x2A6D | uint32 / 1000，单位 hPa |
| 电量 | 0x2A19 | uint8，单位 % |

非标模块（如 FFE0/FFE1 透传）读不到标准特征值，
页面会显示服务列表和原始字节，方便按厂商协议对表。

读数可一键「带入诊断页」，替代现在手工填写温湿度。

### 2. 巡检打卡（现场巡检 → 巡检打卡）

棚口贴 iBeacon 信标，App 扫描解析广播帧：

```
02 15 | UUID(16字节) | major(2,大端) | minor(2,大端) | txPower(1,有符号)
```

用 `uuid + major + minor` 去 `inspection_beacon` 表反查棚号，
RSSI 换算距离做「是否已到棚内」判断。

距离只是粗估：`d = 10^((txPower - rssi) / 20)`，
2.4G 受人体和作物遮挡影响极大，只能分「很近 / 中等 / 较远」三档。

## 九、后端接口

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/ble-field/reading` | 上报传感器读数 |
| GET | `/ble-field/reading/latest?plotCode=` | 最新读数 |
| GET | `/ble-field/readings?limit=` | 读数历史 |
| GET | `/ble-field/beacons` | 信标-棚号映射 |
| POST | `/ble-field/beacons` | 登记/更新信标 |
| POST | `/ble-field/checkin` | 巡检打卡 |
| GET | `/ble-field/checkins?limit=&mine=` | 打卡记录 |
| GET | `/ble-field/summary` | 今日概览 + 最新读数 + 信标表 |

三张表 `ble_reading` / `inspection_beacon` / `inspection_record`
由 `BleFieldService` 在应用启动时 `CREATE TABLE IF NOT EXISTS` 自动建好，
装完即用，不需要手动导 SQL。

## 十、常见问题

| 现象 | 原因 | 处理 |
|---|---|---|
| 扫不到任何设备 | Android 11 及以下缺定位权限 | 系统设置里给「位置信息」权限 |
| 扫不到设备且无报错 | 传感器被别的手机连着 | 断开另一台手机 |
| 连接报 GATT 133 | 安卓蓝牙栈状态异常 | 关掉蓝牙再打开，重试 |
| `Cannot find Java installation ... 21` | 用了 JDK 17 | 换 `D:\javajdk21\...` |
| `project path contains non-ASCII` | 路径含中文 | `android.overridePathCheck=true` |
| 装上后登录不了 | App 里后端地址不可达 | 「现场巡检 → 连接设置」改成可达地址 |
| 3D 页面空白 | App 版刻意不含 3D 资源 | 手机端看 2D 页面，3D 用电脑 |
| 打卡提示未识别棚号 | 信标未登记 | 在打卡页下方「把标签绑定到棚号」登记一次 |

## 十一、微信小程序（后续）

小程序和 App 是两条不同的壳，不能共用 Capacitor 产物。
建议只做「轻量现场端」三个页面：蓝牙读数、巡检打卡、拍照诊断上传，
不要把 18 个页面整体搬过去 —— 体积和审核都吃不消。

蓝牙用 `wx.openBluetoothAdapter` / `wx.startBluetoothDevicesDiscovery`，
能力覆盖扫描、连接、读写特征值，够用。
