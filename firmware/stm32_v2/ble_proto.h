#ifndef __BLE_PROTO_H
#define __BLE_PROTO_H

#include "stm32f10x.h"
#include "usart2.h"
#include "Modules.h"

/*****************小钛 · 帮帮农 大棚 v2 协议******************
 * 文件   : ble_proto.h
 * 作用   : 在原厂固件（只上报、不解析）基础上，补一层「可被网页控制」的下行命令解析
 * MCU    : STM32F103C8T6（原工程不变）
 * 串口   : USART2 @ 9600 8N1，PA2=TX / PA3=RX（与 BT04A / ESP32 共用）
 * 兼容性 : 上行完全保留原厂 v1 中文帧（光照：xxLux），老 APP 照旧能用；
 *          新增 S/E/OK 三种 ASCII 行帧给网页和网关用
 * 用法   : main.c 里 BLE_Proto_Init() 一次，while 循环里 BLE_Proto_Poll() 每轮调
 *
 * 与 main.c 的耦合点（都靠 extern 引用，不改原变量定义）：
 *   sensorData      传感器实测值    （Modules.c 里 SensorScan() 填）
 *   Sensorthreshold 阈值            （main.c 全局）
 *   driveData       执行器状态      （main.c 全局）
 *   mode            1=自动 2=手动 3=设置（main.c 全局）
 **********************END***********************/

/* 帧缓冲：一行最长 64 字节，超长丢弃（避免栈被灌爆） */
#define BLE_LINE_MAX        64
/* 静默判帧：连续这么久没有新字节就认为一行结束（单位 ms） */
#define BLE_LINE_IDLE_MS    30

void     BLE_Proto_Init(void);
void     BLE_Proto_Poll(void);
void     BLE_Proto_SendStatus(void);
uint8_t  BLE_Proto_Ready(void);      /* 1 = 有帧可用（供外部调试） */

#endif
