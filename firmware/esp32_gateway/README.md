# ESP32 大棚网关 · 使用说明

## 一句话
一块 ESP32 插在 STM32 的 USART2 上，**同时**开出两条通道：BLE（网页近场直连）和 WiFi（农场远程上行）。BT04A 可以拔掉。

## 为什么不能直接用 BT04A
BT04A 是**经典蓝牙 SPP**，浏览器的 Web Bluetooth 只认 BLE GATT，协议栈不互通。这不是代码能绕的，是规范限制（详见 `docs/04_蓝牙底层与大棚网关接入.md` 第 0 节）。

## 接线（必须交叉 + 共地）

| STM32 | 方向 | ESP32 |
|---|---|---|
| PA2（USART2_TX） | → | GPIO16（RX2） |
| PA3（USART2_RX） | ← | GPIO17（TX2） |
| GND | — | GND |
| 5V / 3V3 | — | VIN（独立供电更稳） |

- 两边都是 3.3 V 逻辑，**不要**加电平转换
- ESP32 峰值电流约 500 mA，别从 STM32 的 3.3V 取电，会掉压重启

## 烧录

1. Arduino IDE 装 ESP32 开发板包（Boards Manager 搜 `esp32`）；
2. 打开 `esp32_gateway.ino`，改三个常量：`WIFI_SSID`、`WIFI_PASS`、`API_BASE`；
3. 板子选 **ESP32 Dev Module**，波特率 921600，烧录；
4. 串口监视器 115200，应看到：

```
[BOOT] 帮帮农 大棚双通道网关
[UART] Serial2 9600 8N1, RX=16 TX=17
[WiFi] OK   IP=192.168.1.xx
[ID] GH-A1B2C3
[BLE] 广播名 AGRI-GH-A1B2C3
[STM32] S,123,25,48,1,0,0,0,0,0,100,40,20,50
```

看到 `[STM32] S,...` 就说明串口通了、STM32 固件是 v2。如果一直是乱码 → 波特率不对或没共地。

## 两条通道怎么用

| 场景 | 通道 | 网页操作 |
|---|---|---|
| 人在棚里，手机/笔记本贴着板子 | BLE | 「本地蓝牙直连」→ 搜 `AGRI-GH-xxxxxx` |
| 人在办公室/城里 | WiFi | 「远程网关」→ 自动列出 `API_BASE` 上报上来的设备 |

两条通道**互不干扰**，BLE 断线不影响 WiFi 上报，反之亦然。这也是为什么不用「手机当桥」那种方案——手机一锁屏就断。

## 换成连 BT04A（路径 B）

把文件顶部 `USE_CLASSIC_BT_TO_BT04A` 改成 `1`，并补 `BluetoothSerial`：

```cpp
#include <BluetoothSerial.h>
BluetoothSerial SerialBT;
// setup() 里：
SerialBT.begin("AGRI-GW", true);        // true = 主模式
SerialBT.connect("BT04A 的 MAC 或名字");
// 然后把所有 Serial2.xxx 换成 SerialBT.xxx
```

> 不推荐：ESP32 的经典蓝牙与 BLE 共用射频，同时开会掉包，且 SPP 配对失败后不会自动重连，农场无人值守会失联。优先路径 A。

## 常见问题

| 现象 | 原因 | 处理 |
|---|---|---|
| 网页搜不到 `AGRI-GH-` | 用的是 http 页面 | Web Bluetooth 必须 https 或 localhost |
| 连上就断 | 供电不足 | 独立 5V，加 100 µF 电容 |
| `[STM32]` 无输出 | PA2/PA3 接反 | 交叉：PA2→16，PA3←17 |
| 上报 200 但网页无数据 | `API_BASE` 端口错 | 本地是 `:18080`，云端是域名 |
| 网页发命令板子不动 | 烧的还是原厂固件 | 按 `firmware/stm32_v2/main_patch.md` 烧 v2 |
