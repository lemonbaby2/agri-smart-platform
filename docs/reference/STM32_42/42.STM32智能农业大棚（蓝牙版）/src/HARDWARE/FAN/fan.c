#include "fan.h"

/*****************辰哥单片机设计******************
											STM32
 * 文件			:	5V风扇模块c文件                   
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

void FAN_Init(void)
{
	GPIO_InitTypeDef GPIO_InitStructure;
	RCC_APB2PeriphClockCmd(FAN_CLK, ENABLE ); //配置时钟
	
	GPIO_InitStructure.GPIO_Pin = FAN_GPIO_PIN;
	GPIO_InitStructure.GPIO_Speed = GPIO_Speed_50MHz;
	GPIO_InitStructure.GPIO_Mode = GPIO_Mode_Out_PP;
	GPIO_Init(FAN_GPIO_PROT,&GPIO_InitStructure);

	FAN_OFF;
}

