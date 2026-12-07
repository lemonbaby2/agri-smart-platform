#include "ble_proto.h"
#include <string.h>
#include <stdlib.h>

/*****************小钛 · 帮帮农 大棚 v2 协议******************
 * 文件   : ble_proto.c
 * 思路   : 原厂 usart2.c 只把字节塞进 usart2_buf 就完事（没人读），
 *          这里补一个「行缓冲 + 命令分发」，不动原中断、不动原上行帧。
 *
 * 上行帧（板 → 网页/网关），都是 ASCII 单行、\n 结尾：
 *   S,<lux>,<temp>,<humi>,<mode>,<led>,<fan>,<pump>,<jdq>,<beep>,<tlux>,<tup>,<tlo>,<thumi>
 *   OK,<字段>,<值>      命令应答
 *   E,<code>            错误（1=未知命令 2=参数越界 3=忙）
 *   I,AGRI-GH,<fw>,<mode> 设备信息
 * 同时保留原厂中文帧（由 main.c 的 Monitor_function 发出），老 APP 不受影响。
 *
 * 安全兜底：远程切到手动模式后，若 REMOTE_HOLD_MAX 轮内没再收到命令，
 *          自动切回 AUTO。防止水泵被网页一直开着把人淹了。
 **********************END***********************/

/* 原工程全局量（main.c / usart2.c 里已定义，这里只声明） */
extern uint8_t  usart2_buf[256];
extern uint16_t usart2_cnt;
extern SensorModules       sensorData;
extern SensorThresholdValue Sensorthreshold;
extern DriveModules        driveData;
extern uint8_t             mode;          /* 1=自动 2=手动 3=设置 */

#define FW_VERSION  "GH2.0"

/* ── 行缓冲（独立于中断缓冲，避免被 256 字节回绕冲掉） ── */
static char     s_line[BLE_LINE_MAX];
static uint8_t  s_len = 0;
static uint16_t s_rd  = 0;        /* 上次消费到 usart2_cnt 的位置 */
static uint8_t  s_frame_ready = 0;

/* ── 远程保持（防失控） ── */
#define REMOTE_HOLD_MAX  900      /* 约 3 分钟：主循环 ~200ms/轮 估算 */
static uint16_t s_remote_hold = 0;
static uint8_t  s_remote_mode = 0; /* 1 = 当前手动是网页切来的 */

void BLE_Proto_Init(void)
{
    s_len = 0;
    s_rd  = usart2_cnt;      /* 从当前写指针开始，不解析上电前的垃圾 */
    s_frame_ready = 0;
    s_remote_hold = 0;
    s_remote_mode = 0;
}

/* ─────────────────────────────────────────────
 * 状态帧：固定位置、固定顺序、无单位后缀
 * 前端按逗号下标取值，改动字段顺序等于改协议，必须同步改前端
 * ───────────────────────────────────────────── */
void BLE_Proto_SendStatus(void)
{
    UsartPrintf(USART2, (char *)"S,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d\n",
        sensorData.lux,
        sensorData.soil_temp,
        sensorData.soil_Humi,
        mode,
        driveData.LED_Flag,
        driveData.Fan_Flag,
        driveData.Bump_Flag,
        driveData.Jdq_Flag,
        driveData.Beep_Flag,
        Sensorthreshold.luxValue,
        Sensorthreshold.soil_tempValue_upper,
        Sensorthreshold.soil_tempValue_lower,
        Sensorthreshold.soil_HumiValue);
}

/* 1 = 有完整一行待解析 */
uint8_t BLE_Proto_Ready(void)
{
    return s_frame_ready;
}

/* ── 阈值写回时做范围钳位（原 main.c 按键设置时的上下限，保持一致） ── */
static uint8_t clamp_u8(long v, uint8_t lo, uint8_t hi)
{
    if (v < (long)lo) return lo;
    if (v > (long)hi) return hi;
    return (uint8_t)v;
}

/* 阈值名 → 指针 + 范围 */
static uint8_t *threshold_ptr(const char *name, uint8_t *lo, uint8_t *hi)
{
    if (strcmp(name, "lux")  == 0) { *lo = 1;   *hi = 200; return &Sensorthreshold.luxValue; }
    if (strcmp(name, "tup")  == 0) { *lo = 20;  *hi = 40;  return &Sensorthreshold.soil_tempValue_upper; }
    if (strcmp(name, "tlo")  == 0) { *lo = 10;  *hi = 30;  return &Sensorthreshold.soil_tempValue_lower; }
    if (strcmp(name, "humi") == 0) { *lo = 20;  *hi = 70;  return &Sensorthreshold.soil_HumiValue; }
    return 0;
}

/* 切到手动并标记「远程托管」 */
static void enter_remote_manual(void)
{
    mode = 2;                    /* MANUAL_MODE */
    s_remote_mode = 1;
    s_remote_hold = 0;
}

/* ─────────────────────────────────────────────
 * 命令分发
 * 返回值：1 = 已处理，0 = 未知
 * ───────────────────────────────────────────── */
static uint8_t dispatch(char *line)
{
    uint8_t n = (uint8_t)strlen(line);

    /* 去掉行尾 \r \n 和空白（网页 send 可能带 \r\n） */
    while (n > 0 && (line[n-1] == '\r' || line[n-1] == '\n' || line[n-1] == ' '))
        line[--n] = 0;
    if (n == 0) return 1;

    /* ── 状态查询 ── */
    if (line[0] == '?') { BLE_Proto_SendStatus(); return 1; }

    /* ── 设备信息 ── */
    if (line[0] == 'I') {
        UsartPrintf(USART2, (char *)"I,AGRI-GH,%s,%d\n", FW_VERSION, mode);
        return 1;
    }

    /* ── 模式切换 ── */
    if (line[0] == 'A') { mode = 1; s_remote_mode = 0; s_remote_hold = 0;
                          UsartPrintf(USART2, (char *)"OK,MODE,AUTO\n");   return 1; }
    if (line[0] == 'M') { enter_remote_manual();
                          UsartPrintf(USART2, (char *)"OK,MODE,MANUAL\n"); return 1; }

    /* ── 软复位 ── */
    if (line[0] == 'R') { NVIC_SystemReset(); return 1; }

    /* ── 阈值：T<名>,<值> ── */
    if (line[0] == 'T') {
        char     nm[8];
        char    *comma = strchr(line, ',');
        uint8_t  lo = 0, hi = 0;
        uint8_t *slot;
        long     val;
        uint8_t  i = 0;

        if (!comma) { UsartPrintf(USART2, (char *)"E,2\n"); return 1; }

        /* 取逗号前的名字（去掉开头 T） */
        {
            char *p = line + 1;
            while (p < comma && i < sizeof(nm) - 1) nm[i++] = *p++;
        }
        nm[i] = 0;

        slot = threshold_ptr(nm, &lo, &hi);
        if (!slot) { UsartPrintf(USART2, (char *)"E,1\n"); return 1; }

        val = atol(comma + 1);
        *slot = clamp_u8(val, lo, hi);
        UsartPrintf(USART2, (char *)"OK,TH,%s,%d\n", nm, *slot);
        return 1;
    }

    /* ── 执行器：X0 / X1（X ∈ L F P H B） ── */
    {
        uint8_t on;
        if (n >= 2 && (line[1] == '0' || line[1] == '1')) {
            on = (line[1] == '1') ? 1 : 0;

            /* 自动模式下直接把 driveData 改了会被 AutoControl() 覆盖，
               所以先切手动，再写状态。这一点必须在网页上说清楚。 */
            if (mode != 2) enter_remote_manual();

            switch (line[0]) {
                case 'L': driveData.LED_Flag  = on; UsartPrintf(USART2, (char *)"OK,LED,%d\n",  on); return 1;
                case 'F': driveData.Fan_Flag  = on; UsartPrintf(USART2, (char *)"OK,FAN,%d\n",  on); return 1;
                case 'P': driveData.Bump_Flag = on; UsartPrintf(USART2, (char *)"OK,PUMP,%d\n", on); return 1;
                case 'H': driveData.Jdq_Flag  = on; UsartPrintf(USART2, (char *)"OK,JDQ,%d\n",  on); return 1;
                case 'B': driveData.Beep_Flag = on; UsartPrintf(USART2, (char *)"OK,BEEP,%d\n", on); return 1;
                default: break;
            }
        }
    }

    UsartPrintf(USART2, (char *)"E,1\n");
    return 0;
}

/* ─────────────────────────────────────────────
 * 主循环调用：把中断里的新字节搬进行缓冲，遇 \n 判帧
 * 不改 usart2.c 的中断，只做「影子消费者」
 * ───────────────────────────────────────────── */
void BLE_Proto_Poll(void)
{
    uint16_t cur = usart2_cnt;

    /* 中断写满会归零，出现 cur < s_rd 即视为回绕，直接重同步丢掉半行 */
    if (cur != s_rd) {
        if (cur > s_rd) {
            while (s_rd < cur) {
                char c = (char)usart2_buf[s_rd++];
                if (c == '\n') {
                    s_line[s_len] = 0;
                    s_frame_ready = 1;
                    dispatch(s_line);      /* 立即执行，不等下一轮 */
                    s_len = 0;
                    s_frame_ready = 0;
                } else if (c != '\r') {
                    if (s_len < BLE_LINE_MAX - 1) s_line[s_len++] = c;
                    else s_len = 0;        /* 超长丢弃，防爆栈 */
                }
            }
        } else {
            s_rd = cur;                    /* 回绕，放弃当前半行 */
            s_len = 0;
        }
    }

    /* 远程托管超时兜底：网页断了也要把大棚交回本地自动 */
    if (s_remote_mode) {
        if (++s_remote_hold > REMOTE_HOLD_MAX) {
            mode = 1;
            s_remote_mode = 0;
            s_remote_hold = 0;
            UsartPrintf(USART2, (char *)"OK,MODE,AUTO,TIMEOUT\n");
        }
    }
}
