#ifndef	__MODULES_H_
#define __MODULES_H_

#include "stm32f10x.h"                  // Device header
#include "LDR.h"
#include "TS.h"
#include "ds18b20.h"
#include "adcx.h"

typedef struct
{
	uint16_t lux;
	uint8_t soil_temp;
	uint8_t soil_Humi;
	
}SensorModules;

typedef struct
{
	uint8_t luxValue;	
	uint8_t soil_tempValue_upper;
	uint8_t soil_tempValue_lower;
	uint8_t soil_HumiValue;
	
}SensorThresholdValue;

typedef struct
{
	uint8_t LED_Flag;
	uint8_t Fan_Flag;
	uint8_t Bump_Flag;
	uint8_t Beep_Flag;
  uint8_t Jdq_Flag;
	
}DriveModules;
 	

extern SensorModules sensorData;			//声明传感器模块的结构体变量
extern SensorThresholdValue Sensorthreshold;	//声明传感器阈值结构体变量
extern DriveModules driveData;				//声明驱动器状态的结构体变量
void SensorScan(void);

#endif
