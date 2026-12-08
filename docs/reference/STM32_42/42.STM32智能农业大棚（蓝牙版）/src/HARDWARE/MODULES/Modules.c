# include "Modules.h"


/**
  * @brief  传感器数据扫描
  * @param  无
  * @retval 无
  */

void SensorScan(void)
{
	sensorData.soil_temp = DS18B20_Get_Temp();//读取ds18b20温度数值
	sensorData.lux = LDR_LuxData();//读取光敏电阻数值
	sensorData.soil_Humi = TS_GetData();//读取土壤湿度传感器数值
	
}


