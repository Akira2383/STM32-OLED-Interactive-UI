#include "delay.h"
#include "stm32f10x.h"

void delay_init(void)
{
    SysTick->CTRL = 0;
    SysTick->LOAD = 0;
    SysTick->VAL  = 0;
}

static void delay_ticks(u32 ticks)
{
    if (ticks == 0) return;
    if (ticks > 0xFFFFFFu) ticks = 0xFFFFFFu;

    SysTick->LOAD = ticks - 1;
    SysTick->VAL  = 0;
    SysTick->CTRL = SysTick_CTRL_CLKSOURCE_Msk | SysTick_CTRL_ENABLE_Msk;
    while ((SysTick->CTRL & SysTick_CTRL_COUNTFLAG_Msk) == 0)
    {
    }
    SysTick->CTRL = 0;
}

void delay_us(uint16_t time)
{
    delay_ticks((u32)time * (SystemCoreClock / 1000000u));
}

void delay_ms(uint16_t time)
{
    while (time--)
    {
        delay_ticks(SystemCoreClock / 1000u);
    }
}
