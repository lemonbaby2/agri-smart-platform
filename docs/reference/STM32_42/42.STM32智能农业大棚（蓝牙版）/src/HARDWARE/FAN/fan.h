#ifndef __FAN_H
#define	__FAN_H
#include "stm32f10x.h"
#include "delay.h"
#include "sys.h"

/*****************辰哥单片机设计******************
											STM32
 * 文件			:	5V风扇模块h文件                   
 * 版本			: V1.0
 * 日期			: 2024.9.21
 * MCU			:	STM32F103C8T6
 * 接口			:	见代码											
 * IP账号		:	辰哥单片机设计（同BILIBILI|抖音|快手|小红书|CSDN|公众号|视频号等）
 * 作者			:	辰哥 
 * 工作室		: 异方辰电子工作室
 * 讲解视频	:	https://www.bilibili.com/video/BV1a1tCegErN/?share_source=copy_web
 * 官方网站	:	www.yfcdz.cn

**********************BEGIN***********************/

/***************根据自己需求更改****************/
// 风扇模块 GPIO宏定义

#define	FAN_CLK							RCC_APB2Periph_GPIOB

#define FAN_GPIO_PIN 				GPIO_Pin_1

#define FAN_GPIO_PROT 			GPIOB

#define FAN_ON 		GPIO_SetBits(FAN_GPIO_PROT,FAN_GPIO_PIN)
#define FAN_OFF 	GPIO_ResetBits(FAN_GPIO_PROT,FAN_GPIO_PIN)


/*********************END**********************/

void FAN_Init(void);

#endif



