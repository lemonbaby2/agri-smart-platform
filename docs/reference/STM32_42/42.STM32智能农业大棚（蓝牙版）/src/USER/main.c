#include "stm32f10x.h"
#include "led.h"
#include "beep.h"
#include "usart.h"
#include "usart2.h"
#include "delay.h"
#include "jdq.h"
#include "ds18b20.h"
#include "LDR.h"
#include "TS.h"
#include "oled.h"
#include "key.h"
#include "Modules.h"
#include "TIM2.h"
#include "TIM3.h"
#include "adcx.h"
#include "flash.h"
#include "fan.h"
#include "bump.h"

/****************异方辰电子工作室******************
											STM32
											
 * 项目			:	STM32智能农业大棚（蓝牙版）                  
 * 版本			: V2.0
 * 日期			: 2025.7.13
 * MCU			:	STM32F103C8T6
 * 接口			:	见代码		
 * IP账号		:	异方辰电子/辰哥单片机设计（同BILIBILI|抖音|快手|小红书|CSDN|公众号|视频号等）
 * 作者			:	辰哥 
 * 工作室		: 异方辰电子工作室
 * 授权IP	 	:	辰哥单片机设计、异方辰电子、YFC电子、异方辰系列 
 * 官方网站	:	www.yfcdz.cn	

**********************BEGIN***********************/

#define KEY_Long1	11

#define KEY_1	1
#define KEY_2	2
#define KEY_3	3
#define KEY_4	4

#define FLASH_START_ADDR	0x0801f000	//写入的起始地址

//传感器变量声明

u16 lux;//光照值变量
u16 soil_temp;//土壤温度变量
u16 soil_Humi;//土壤湿度变量
uint16_t time_num = 0;								//10ms计时


SensorModules sensorData;								//声明传感器数据结构体变量
SensorThresholdValue Sensorthreshold;		//声明传感器阈值结构体变量
DriveModules driveData;									//声明驱动器状态结构体变量

uint8_t mode = 1;	//系统模式  1自动  2手动  3设置

//系统静态变量
//static uint8_t count_a = 1;  //自动模式按键数
 uint8_t count_m = 1;  //手动模式按键数
static uint8_t count_s = 1;	 //设置模式按键数
//static uint8_t LED_Flag = 0;
//static uint8_t Fan_Flag = 0;
//static uint8_t Bump_Flag = 0;
//static uint8_t Beep_Flag = 0;
//static uint8_t Jdq_Flag = 0;

extern uint8_t usart2_buf[256];				//串口2接收数组
char display_buf[16];					        //显示数组

/**
  * @brief  显示菜单内容
  * @param  无
  * @retval 无
  */
enum 
{
	AUTO_MODE = 1,
	MANUAL_MODE,
	SETTINGS_MODE
	
}MODE_PAGES;

/**
  * @brief  显示菜单1的固定内容
  * @param  无
  * @retval 无
  */
void OLED_autoPage1(void)		//自动模式菜单第一页
{

	//显示“光照强度：  Lux”
	OLED_ShowChinese(0,0,3,16,1); //光
	OLED_ShowChinese(16,0,4,16,1);//照
	OLED_ShowChinese(32,0,5,16,1);//强
	OLED_ShowChinese(48,0,2,16,1);//度
	OLED_ShowChar(64,0,':',16,1);
	
	//显示“土壤温度：  ℃
	OLED_ShowChinese(0,16,6,16,1); //土
	OLED_ShowChinese(16,16,7,16,1);//壤
	OLED_ShowChinese(32,16,0,16,1);//温
	OLED_ShowChinese(48,16,2,16,1);//度
	OLED_ShowChar(64,16,':',16,1);
	
	//显示“土壤湿度： %”
	OLED_ShowChinese(0,32,6,16,1); 	//土
	OLED_ShowChinese(16,32,7,16,1);	//壤
	OLED_ShowChinese(32,32,1,16,1);	//湿
	OLED_ShowChinese(48,32,2,16,1);	//度
	OLED_ShowChar(64,32,':',16,1);
	
	OLED_Refresh();
	
}

void SensorDataDisplay1(void)		//传感器数据显示第一页
{
	//显示光照强度数据
	OLED_ShowNum(90,0,sensorData.lux,3,16,1);
	//显示土壤温度数据
	OLED_ShowNum(90, 16, sensorData.soil_temp,2,16,1);	
	//显示土壤湿度数据
	OLED_ShowNum(90,32,sensorData.soil_Humi,2,16,1);

}


/**
  * @brief  显示手动模式设置界面1
  * @param  无
  * @retval 无
  */
void OLED_manualPage1(void)
{
	//显示“灯光：”
	OLED_ShowChinese(16,0,18,16,1);	
	OLED_ShowChinese(32,0,19,16,1);	
	OLED_ShowChar(64,0,':',16,1);

	//显示“风扇：”
	OLED_ShowChinese(16,16,20,16,1);	
	OLED_ShowChinese(32,16,21,16,1);	
	OLED_ShowChar(64,16,':',16,1);
	
	//显示“水泵：”
	OLED_ShowChinese(16,32,22,16,1);	
	OLED_ShowChinese(32,32,23,16,1);	
	OLED_ShowChar(64,32,':',16,1);
	
	//显示“加热：”
	OLED_ShowChinese(16,48,43,16,1);	
	OLED_ShowChinese(32,48,44,16,1);	
	OLED_ShowChar(64,48,':',16,1);
}


/**
  * @brief  显示手动模式设置参数界面1
  * @param  无
  * @retval 无
  */
void ManualSettingsDisplay1(void)
{
	if(driveData.LED_Flag)
	{
		OLED_ShowChinese(96,0,24,16,1); 	//开
	}
	else
	{
		OLED_ShowChinese(96,0,26,16,1); 	//关
	}
	
	if(driveData.Fan_Flag)
	{
		OLED_ShowChinese(96,16,24,16,1); 	//开
	}
	else
	{
		OLED_ShowChinese(96,16,26,16,1); 	//关
	}
	
	if(driveData.Bump_Flag)
	{
		OLED_ShowChinese(96,32,24,16,1); 	//开
	}
	else
	{
		OLED_ShowChinese(96,32,26,16,1); 	//关
	}
	
	if(driveData.Jdq_Flag)
	{
		OLED_ShowChinese(96,48,24,16,1); 	//开
	}
	else
	{
		OLED_ShowChinese(96,48,26,16,1); 	//关
	}
}



/**
  * @brief  显示系统阈值设置界面1
  * @param  无
  * @retval 无
  */
void OLED_settingsPage1(void)
{


	//显示“光照阈值”
	OLED_ShowChinese(16,0,3,16,1);	
	OLED_ShowChinese(32,0,4,16,1);	
	OLED_ShowChinese(48,0,16,16,1);	
	OLED_ShowChinese(64,0,17,16,1);	
	OLED_ShowChar(80,0,':',16,1);
	
	//显示“土温上限”
	OLED_ShowChinese(16,16,6,16,1);	
	OLED_ShowChinese(32,16,0,16,1);	
	OLED_ShowChinese(48,16,47,16,1);	
	OLED_ShowChinese(64,16,49,16,1);	
	OLED_ShowChar(80,16,':',16,1);
	
	//显示“土温下限”
	OLED_ShowChinese(16,32,6,16,1);	
	OLED_ShowChinese(32,32,0,16,1);	
	OLED_ShowChinese(48,32,48,16,1);	
	OLED_ShowChinese(64,32,49,16,1);	
	OLED_ShowChar(80,32,':',16,1);
	
	//显示“土湿阈值”
	OLED_ShowChinese(16,48,6,16,1);	
	OLED_ShowChinese(32,48,1,16,1);	
	OLED_ShowChinese(48,48,16,16,1);	
	OLED_ShowChinese(64,48,17,16,1);	
	OLED_ShowChar(80,48,':',16,1);
	
}

void SettingsThresholdDisplay1(void)
{
	//显示光照强度阈值数值
	OLED_ShowNum(90, 0, Sensorthreshold.luxValue, 3,16,1);
	//显示土壤温度阈值数值上限
	OLED_ShowNum(90, 16, Sensorthreshold.soil_tempValue_upper , 2,16,1);
	//显示土壤温度阈值数值下限
	OLED_ShowNum(90, 32, Sensorthreshold.soil_tempValue_lower , 2,16,1);
	//显示土壤湿度阈值数值
	OLED_ShowNum(90, 48, Sensorthreshold.soil_HumiValue, 2,16,1);
}


/**
  * @brief  记录手动模式界面下按KEY2的次数
  * @param  无
  * @retval 返回次数
  */
uint8_t SetManual(void)  
{

	if(KeyNum == KEY_2)
	{
		KeyNum = 0;
		count_m++;
		if (count_m > 4)  		//一共可以控制的外设数量
		{
			count_m = 1;
		}
	}
	return count_m;
}

/**
  * @brief  记录阈值界面下按KEY2的次数
  * @param  无
  * @retval 返回次数
  */
uint8_t SetSelection(void)
{
	if(KeyNum == KEY_2)
	{
		KeyNum = 0;
		count_s++;
		if (count_s > 4)
		{
			count_s = 1;
		}
	}
	return count_s;
}


/**
  * @brief  显示手动模式界面的选择符号
  * @param  num 为显示的位置
  * @retval 无
  */
void OLED_manualOption(uint8_t num)
{
	switch(num)
	{
		case 1:	
			OLED_ShowChar(0, 0,'>',16,1);
			OLED_ShowChar(0,16,' ',16,1);
			OLED_ShowChar(0,32,' ',16,1);
			OLED_ShowChar(0,48,' ',16,1);
			break;
		case 2:	
			OLED_ShowChar(0, 0,' ',16,1);
			OLED_ShowChar(0,16,'>',16,1);
			OLED_ShowChar(0,32,' ',16,1);
			OLED_ShowChar(0,48,' ',16,1);
			break;
		case 3:	
			OLED_ShowChar(0, 0,' ',16,1);
			OLED_ShowChar(0,16,' ',16,1);
			OLED_ShowChar(0,32,'>',16,1);
			OLED_ShowChar(0,48,' ',16,1);
			break;
		case 4:	
			OLED_ShowChar(0, 0,' ',16,1);
			OLED_ShowChar(0,16,' ',16,1);
			OLED_ShowChar(0,32,' ',16,1);
			OLED_ShowChar(0,48,'>',16,1);
			break;
		case 5:	
			OLED_ShowChar(0, 0,'>',16,1);
			OLED_ShowChar(0,16,' ',16,1);
			OLED_ShowChar(0,32,' ',16,1);
			OLED_ShowChar(0,48,' ',16,1);
			break;
		default: break;
	}
}

/**
  * @brief  显示阈值界面的选择符号
  * @param  num 为显示的位置
  * @retval 无
  */
void OLED_settingsOption(uint8_t num)
{
	switch(num)
	{
		case 1:	
			OLED_ShowChar(0,0,'>',16,1);
			OLED_ShowChar(0,16,' ',16,1);
			OLED_ShowChar(0,32,' ',16,1);
		  OLED_ShowChar(0,48,' ',16,1);
			break;
		case 2:	
			OLED_ShowChar(0,0,' ',16,1);
			OLED_ShowChar(0,16,'>',16,1);
			OLED_ShowChar(0,32,' ',16,1);
		  OLED_ShowChar(0,48,' ',16,1);
			break;
		case 3:	
			OLED_ShowChar(0,0,' ',16,1);
			OLED_ShowChar(0,16,' ',16,1);
			OLED_ShowChar(0,32,'>',16,1);
		  OLED_ShowChar(0,48,' ',16,1);
			break;
		case 4:	
			OLED_ShowChar(0,0,' ',16,1);
			OLED_ShowChar(0,16,' ',16,1);
			OLED_ShowChar(0,32,' ',16,1);
		  OLED_ShowChar(0,48,'>',16,1);
			break;
		default: break;
	}
}

/**
  * @brief  自动模式控制函数
  * @param  无
  * @retval 无
  */
void AutoControl(void)
{
	if(sensorData.lux<Sensorthreshold.luxValue)
		driveData.LED_Flag = 1;
	else
		driveData.LED_Flag = 0;
	
	if(sensorData.soil_Humi<Sensorthreshold.soil_HumiValue)
	{
		driveData.Bump_Flag = 1;
		driveData.Beep_Flag = 1;
	}
	else
	{
		driveData.Bump_Flag = 0;
		driveData.Beep_Flag = 0;
	}
	
	if(sensorData.soil_temp>Sensorthreshold.soil_tempValue_upper)
		driveData.Fan_Flag = 1;
	else
		driveData.Fan_Flag = 0;
	
	if(sensorData.soil_temp<Sensorthreshold.soil_tempValue_lower)
		driveData.Jdq_Flag = 1;
	else
		driveData.Jdq_Flag = 0;
}

/**
  * @brief  手动模式控制函数
  * @param  无
  * @retval 无
  */
void ManualControl(uint8_t num)
{
	switch(num)
	{
		case 1:	
			//显示外设开关
			if(KeyNum == KEY_3)
				driveData.LED_Flag = 1;
			if(KeyNum == KEY_4)
				driveData.LED_Flag = 0;
			break;
		case 2:	
			if(KeyNum == KEY_3)
				driveData.Fan_Flag = 1 ;
			if(KeyNum == KEY_4)
				driveData.Fan_Flag = 0;
			break;
		case 3:	
			if(KeyNum == KEY_3)
				driveData.Bump_Flag = 1;
			if(KeyNum == KEY_4)
				driveData.Bump_Flag = 0;
			break;
		case 4:	
			if(KeyNum == KEY_3)
				driveData.Jdq_Flag = 1;
			if(KeyNum == KEY_4)
				driveData.Jdq_Flag = 0;
			break;
	
		default: break;
	}

}

/**
  * @brief  控制函数
  * @param  无
  * @retval 无
  */
void Control_Manager(void)
{
	if(driveData.LED_Flag)
	{
		LED_On();
	}
	else
	{
		LED_Off();
	}

	
	if(driveData.Fan_Flag)
	{
		FAN_ON;
	}
	else
	{
		FAN_OFF;
	}
	
	if(driveData.Bump_Flag)
	{
		BUMP_ON;
	}
	else
	{
		BUMP_OFF;
	}
	
	if(driveData.Jdq_Flag)
	{
		JDQ_ON;
	}
	else
	{
		JDQ_OFF;
	}
	
	if(driveData.Beep_Flag)
	{
		BEEP_On();
	}
	else
	{
		BEEP_Off();
	}
}

/**
  * @brief  阈值设置函数
  * @param  无
  * @retval 无
  */
void ThresholdSettings(uint8_t num)
{
	switch (num)
	{	
		case 1:
			if (KeyNum == KEY_3)
			{
				KeyNum = 0;
				Sensorthreshold.luxValue += 10;
				if (Sensorthreshold.luxValue > 200)
				{
					Sensorthreshold.luxValue = 100;
				}
			}
			else if (KeyNum == KEY_4)
			{
				KeyNum = 0;
				Sensorthreshold.luxValue -= 10;
				if (Sensorthreshold.luxValue < 1)
				{
					Sensorthreshold.luxValue = 200;
				}				
			}	
			break;
		case 2:
			if (KeyNum == KEY_3)
			{
				KeyNum = 0;
				Sensorthreshold.soil_tempValue_upper += 1;
				if (Sensorthreshold.soil_tempValue_upper > 40)
				{
					Sensorthreshold.soil_tempValue_upper = 20;
				}
			}
			else if (KeyNum == KEY_4)
			{
				KeyNum = 0;
				Sensorthreshold.soil_tempValue_upper -= 1;
				if (Sensorthreshold.soil_tempValue_upper < 20)
				{
					Sensorthreshold.soil_tempValue_upper = 40;
				}				
			}
			break;
			
		case 3:
			if (KeyNum == KEY_3)
			{
				KeyNum = 0;
				Sensorthreshold.soil_tempValue_lower += 1;
				if (Sensorthreshold.soil_tempValue_lower > 30)
				{
					Sensorthreshold.soil_tempValue_lower = 10;
				}
			}
			else if (KeyNum == KEY_4)
			{
				KeyNum = 0;
				Sensorthreshold.soil_tempValue_lower -= 1;
				if (Sensorthreshold.soil_tempValue_lower < 10)
				{
					Sensorthreshold.soil_tempValue_lower = 30;
				}				
			}
			break;
		case 4:
			if (KeyNum == KEY_3)
			{
				KeyNum = 0;
				Sensorthreshold.soil_HumiValue+= 1;
				if (Sensorthreshold.soil_HumiValue > 70)
				{
					Sensorthreshold.soil_HumiValue = 20;
				}
			}
			else if (KeyNum == KEY_4)
			{
				KeyNum = 0;
				Sensorthreshold.soil_HumiValue -= 1;
				if (Sensorthreshold.soil_HumiValue < 20)
				{
					Sensorthreshold.soil_HumiValue = 70;
				}				
			}
			break;
		default: break;		
	}
}

/****
*******监测函数
*****/
void Monitor_function(void)
{
		if(time_num % 10 == 0)							//发送数据
		{
			UsartPrintf(USART2,"光照：%dLux\r\n",sensorData.lux);
			UsartPrintf(USART2,"温度：%dC\r\n",sensorData.soil_temp);
			UsartPrintf(USART2,"湿度：%d%\r\n",sensorData.soil_Humi);
    }
}


int main(void)
{ 
	
  SystemInit();//配置系统时钟为72M	
	delay_init(72);
	NVIC_PriorityGroupConfig(NVIC_PriorityGroup_2); //配置中断优先分组
	
	//传感器初始化
	DS18B20_Init();//ds18b20初始化
	LDR_Init();//光敏电阻初始化
	TS_Init();//土壤湿度传感器初始化
	
	//执行器初始化
	LED_Init();//大功率LED灯初始化
	FAN_Init();//风扇初始化
	BUMP_Init();//水泵初始化
	BEEP_Init();//蜂鸣器初始化
	JDQ_Init();//加热片初始化
	
	Key_Init();//按键初始化
	OLED_Init();//OLED初始化
	
	Sensorthreshold.luxValue = 100;
	Sensorthreshold.soil_tempValue_upper = 40;
	Sensorthreshold.soil_tempValue_lower = 20;
	Sensorthreshold.soil_HumiValue = 50;

	USART1_Config();//串口1初始化
	USART2_Config();//串口2初始化
  TIM2_Init(72-1,1000-1);
//	TIM3_Int_Init(1000-1,72-1);		//定时1ms中断
	OLED_Clear();
	
  while (1)
  {
		SensorScan();	//获取传感器数据
		
	//	printf("温度：%d\r\n",sensorData.soil_temp);
		//printf("湿度：%d\r\n",sensorData.soil_Humi);
		printf("光照：%d\r\n",sensorData.lux );
		
		time_num++;												//计时变量+1
		if(time_num >= 5000)
		{
			time_num = 0;
		}
		Monitor_function();
		
		switch(mode)
		{
			case AUTO_MODE:
				
					OLED_autoPage1();	//显示主页面1固定信息
					SensorDataDisplay1();	//显示传感器1数据
					AutoControl();
				
				/*按键1按下时切换模式*/
				if (KeyNum == KEY_1)   //系统模式mode  1自动  2手动  3设置
				{
					KeyNum = 0;
					mode = MANUAL_MODE;
					count_m = 1;
					OLED_Clear();
				}
				
				if (KeyNum == KEY_Long1)
				{
					KeyNum = 0;
					mode = SETTINGS_MODE;
					count_s = 1;
					OLED_Clear();
				}
				
				Control_Manager();
				
				break;
				
			case MANUAL_MODE:
				OLED_manualOption(SetManual());
				ManualControl(SetManual());
					OLED_manualPage1();
					ManualSettingsDisplay1();
				
				if (KeyNum == KEY_1)   //系统模式mode  0手动  1自动（默认）
				{
					KeyNum = 0;
					mode = AUTO_MODE;
					//count_a = 1;
					OLED_Clear();
				}
				Control_Manager();
				
				break;
				
			case SETTINGS_MODE:

				OLED_settingsOption(SetSelection());	//实现阈值设置页面的选择功能
				ThresholdSettings(SetSelection());	//实现阈值调节功能	
					
				if (SetSelection() <= 4)					
					OLED_settingsPage1();	//显示阈值设置界面1固定信息
					SettingsThresholdDisplay1();	//显示传感器阈值1数据	
					//判断是否退出阈值设置界面
					if (KeyNum == KEY_1)
					{
						KeyNum = 0;
						mode = AUTO_MODE;	//跳转到主界面
						//count_a = 1;
						OLED_Clear();	//清屏

							}
				break;
				default: break;
		}
		
		
		
  }
}
