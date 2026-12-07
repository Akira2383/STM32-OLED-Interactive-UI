#include "sysinfo.h"
#include "stm32f10x_rcc.h"
#include "oled.h"
#include "key.h"
#include "timer.h"
#include "bsp_adc.h"

#define V25_MV        1430
#define AVG_SLOPE_X10 43

static const char *reset_cause = "?";

static u16 vref_raw;
static s32 vdd_mv;
static s16 temp_x10;
static u32 last_update;


void SysInfo_Init(void)
{
    if (RCC_GetFlagStatus(RCC_FLAG_PORRST) != RESET)
    {
        reset_cause = "POR";
    }
    else if (RCC_GetFlagStatus(RCC_FLAG_IWDGRST) != RESET)
    {
        reset_cause = "IWDG";
    }
    else if (RCC_GetFlagStatus(RCC_FLAG_WWDGRST) != RESET)
    {
        reset_cause = "WWDG";
    }
    else if (RCC_GetFlagStatus(RCC_FLAG_SFTRST) != RESET)
    {
        reset_cause = "SOFT";
    }
    else if (RCC_GetFlagStatus(RCC_FLAG_LPWRRST) != RESET)
    {
        reset_cause = "LPWR";
    }
    else if (RCC_GetFlagStatus(RCC_FLAG_PINRST) != RESET)
    {
        reset_cause = "PIN";
    }

    RCC_ClearFlag();
}


static void SysInfo_Sample(void)
{
    u16 t;
    u16 v;
    s32 vsense_mv;

    if (!ADC_ReadInternal(&t, &v))
    {
        return;
    }

    vref_raw = v;

    if (v == 0)
    {
        return;
    }

    vdd_mv = (1200 * 4095) / (s32)v;
    vsense_mv = ((s32)t * vdd_mv) / 4095;
    temp_x10 = (s16)(250 + ((V25_MV - vsense_mv) * 100) / AVG_SLOPE_X10);
}


static void SysInfo_Draw(void)
{
    u32 secs = Timer_GetMs() / 1000u;
    u32 hours = (secs / 3600u) % 100u;
    u32 minutes = (secs / 60u) % 60u;
    u32 seconds = secs % 60u;
    s16 t = temp_x10;

    OLED_Clear_GRAM();
    OLED_ShowString(0, 0, (u8 *)"SYSTEM INFO", 8, 1);

    OLED_ShowString(0, 8, (u8 *)"TEMP:", 8, 1);
    if (t < 0)
    {
        OLED_ShowString(30, 8, (u8 *)"-", 8, 1);
        t = (s16)-t;
    }
    OLED_ShowNum(36, 8, (u32)(t / 10), 2, 8, 1);
    OLED_ShowString(48, 8, (u8 *)".", 8, 1);
    OLED_ShowNum(54, 8, (u32)(t % 10), 1, 8, 1);
    OLED_ShowString(60, 8, (u8 *)"C", 8, 1);

    OLED_ShowString(0, 16, (u8 *)"VDD:", 8, 1);
    OLED_ShowNum(24, 16, (u32)(vdd_mv / 1000), 1, 8, 1);
    OLED_ShowString(30, 16, (u8 *)".", 8, 1);
    OLED_ShowNum(36, 16, (u32)((vdd_mv % 1000) / 10), 2, 8, 1);
    OLED_ShowString(48, 16, (u8 *)"V", 8, 1);

    OLED_ShowString(0, 24, (u8 *)"VREF:", 8, 1);
    OLED_ShowNum(30, 24, vref_raw, 4, 8, 1);

    OLED_ShowString(0, 32, (u8 *)"UP:", 8, 1);
    OLED_ShowNum(18, 32, hours, 2, 8, 1);
    OLED_ShowString(30, 32, (u8 *)":", 8, 1);
    OLED_ShowNum(36, 32, minutes, 2, 8, 1);
    OLED_ShowString(48, 32, (u8 *)":", 8, 1);
    OLED_ShowNum(54, 32, seconds, 2, 8, 1);

    OLED_ShowString(0, 40, (u8 *)"RST:", 8, 1);
    OLED_ShowString(24, 40, (u8 *)reset_cause, 8, 1);

    OLED_ShowString(0, 48, (u8 *)"N:", 8, 1);
    OLED_ShowNum(12, 48, key_next.press_count, 5, 8, 1);
    OLED_ShowString(48, 48, (u8 *)"E:", 8, 1);
    OLED_ShowNum(60, 48, key_enter.press_count, 5, 8, 1);

    OLED_ShowString(0, 56, (u8 *)"ENTER=EXIT", 8, 1);
    OLED_Refresh();
}


void SysInfo_Enter(void)
{
    last_update = Timer_GetMs() - 500u;
    SysInfo_Sample();
    SysInfo_Draw();
}


u8 SysInfo_Update(void)
{
    KeyEvent_t enter_event;
    u32 now;

    enter_event = Key_GetEvent(&key_enter);
    (void)Key_GetEvent(&key_next);

    if (enter_event == KEY_EVENT_CLICK || enter_event == KEY_EVENT_LONG)
    {
        return 1;
    }

    now = Timer_GetMs();
    if (now - last_update >= 500u)
    {
        last_update = now;
        SysInfo_Sample();
        SysInfo_Draw();
    }
    return 0;
}
