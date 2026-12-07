# main.c 改造清单（v1 → v2，5 处改动）

> 目标：**只加代码，不删原逻辑**。原厂中文上报帧、按键、OLED 全部保留，出问题可秒回退。
> 代码文件：`firmware/stm32_v2/ble_proto.c` 与 `.h` 已在本目录，直接拷进 Keil 工程即可。

---

## 第 1 处：把两个文件加入 Keil 工程

在 Keil 左侧 `Project` 树上：

1. 右键 `HARDWARE` 分组 → `Add Existing Files to Group 'HARDWARE'`
2. 选中 `ble_proto.c`（`.h` 不用加，Keil 会自动索引）
3. `Options for Target → C/C++ → Include Paths` 确认包含 `..\HARDWARE\BLE`（或你放文件的目录）

> 如果 Keil 打开 `ble_proto.c` 中文注释乱码：`Edit → Configuration → Encoding` 选 **UTF-8**，不要选 ANSI。
> Keil 5 默认就是 UTF-8，通常无需改。

---

## 第 2 处：头文件（`main.c` 第 1–19 行的 include 区）

在 `#include "bump.h"` 后面加一行：

```c
#include "ble_proto.h"
```

---

## 第 3 处：初始化（`main.c` 的 `main()` 里）

找到这一段（约第 641–645 行）：

```c
	USART1_Config();//串口1初始化
	USART2_Config();//串口2初始化
  TIM2_Init(72-1,1000-1);
//	TIM3_Int_Init(1000-1,72-1);		//定时1ms中断
	OLED_Clear();
```

改成：

```c
	USART1_Config();//串口1初始化
	USART2_Config();//串口2初始化
	BLE_Proto_Init();          // <<< 新增：v2 协议层初始化（必须放在 USART2 之后）
  TIM2_Init(72-1,1000-1);
//	TIM3_Int_Init(1000-1,72-1);		//定时1ms中断
	OLED_Clear();
```

> **顺序不能反**。`BLE_Proto_Init()` 要读 `usart2_cnt` 做起点对齐，必须等 `USART2_Config()` 把串口开起来。

---

## 第 4 处：主循环调用（`main.c` 的 `while (1)` 里）

找到 `while (1)` 开头这几行（约第 648–653 行）：

```c
  while (1)
  {
		SensorScan();	//获取传感器数据
		
	//	printf("温度：%d\r\n",sensorData.soil_temp);
```

在 `SensorScan();` 之后插入一行：

```c
  while (1)
  {
		SensorScan();	//获取传感器数据
		BLE_Proto_Poll();          // <<< 新增：解析网页/网关下发的命令
		
	//	printf("温度：%d\r\n",sensorData.soil_temp);
```

> **为什么放在 `SensorScan()` 之后**：状态帧里要带最新实测值，放在前面会晚一轮。

---

## 第 5 处（可选，但建议做）：补上 DS18B20 转换等待

原厂 `DS18B20_Start()` 发完 `0x44` 立刻返回，`Get_Temp()` 读到的是**上一轮**的温度（见 `docs/04` 第 2.4 节）。

若要温度实时准确，在 `HARDWARE/DS18B20/ds18b20.c` 的 `DS18B20_Get_Temp()` 里，`DS18B20_Write_Byte(0x44)` 之后补 750 ms 等待：

```c
void DS18B20_Start(void)
{
   DS18B20_RST();
   DS18B20_Check();
   DS18B20_Write_Byte(0xcc);
   DS18B20_Write_Byte(0x44);
}
```

**不要**直接在这里 `delay_ms(750)`——会拖慢整个主循环，OLED 刷新和按键都会卡。

正确改法（一次转换、下一轮再读，仍然非阻塞）：

1. `DS18B20_Get_Temp()` 里只读 `0xBE`（保留现状）；
2. 在 `main.c` 的 `Monitor_function()` 里，用 `time_num` 每 4 轮（约 1 秒）触发一次 `DS18B20_Start();`。

```c
void Monitor_function(void)
{
    /* 每约 4 轮主循环启动一次转换，温度更新周期 ≈ 1s，且不阻塞 */
    if (time_num % 4 == 0) DS18B20_Start();

    if (time_num % 10 == 0) {           /* 原厂上报节拍不动 */
        UsartPrintf(USART2,"光照：%dLux\r\n", sensorData.lux);
        UsartPrintf(USART2,"温度：%dC\r\n",  sensorData.soil_temp);
        UsartPrintf(USART2,"湿度：%d%\r\n",  sensorData.soil_Humi);
    }
}
```

> 这是**可选优化**。不改也能跑，只是温度滞后一轮（在 200 ms 级循环里几乎看不出差别）。不上板实测就说"修好了"是不负责任的。

---

## 烧录后自检（3 条命令）

USB-TTL 接 PA9/PA10，串口助手 115200，勾选「发送新行」，逐条发：

| 发送 | 期望返回 | 说明 |
|---|---|---|
| `?` | `S,123,25,48,1,0,0,0,0,0,100,40,20,50` | 状态帧，第 4 位 `1` = 自动模式 |
| `L1` | `OK,MODE,MANUAL` 然后 `OK,LED,1` | 自动模式下会先切手动，**补光灯应亮起** |
| `A` | `OK,MODE,AUTO` | 回自动，灯光状态交回光照阈值控制 |

若 `?` 无响应：

1. 先确认 **115200**（USART1 调试口）不是 9600；
2. 再看有没有烧进去——原厂 hex 也在包里（`OBJ/STM32_CGMCU.hex`），可以先回退验证硬件；
3. 命令必须带 `\n`，不带换行永远不判帧（这是设计，不是 bug）。

## 回退办法

删掉第 2–4 处那三行新增代码即可回到原厂行为，其它文件零改动。
