#include "key.h"

#define KEY_DEBOUNCE_MS      20
#define KEY_LONG_MS         600
#define KEY_REPEAT_DELAY_MS 400
#define KEY_REPEAT_PERIOD_MS 120
#define KEY_COUNT             2

#define KEY_FLAG_LONG     0x01
#define KEY_FLAG_REPEAT   0x02
#define KEY_FLAG_SUPPRESS 0x04

Key_t key_next;
Key_t key_enter;
Key_t key_up;
Key_t key_left;
Key_t key_right;

static Key_t *const key_list[KEY_COUNT] = {
    &key_next, &key_enter
};


static u8 Read_PA1(void) { return GPIO_ReadInputDataBit(GPIOA, GPIO_Pin_1); }
static u8 Read_PA2(void) { return GPIO_ReadInputDataBit(GPIOA, GPIO_Pin_2); }


static void Key_Reset(Key_t *key, u8 (*read_pin)(void))
{
    key->state = KEY_IDLE;
    key->event = KEY_EVENT_NONE;
    key->counter = 0;
    key->hold_ms = 0;
    key->flags = 0;
    key->press_count = 0;
    key->read_pin = read_pin;
}


void Key_Init(void)
{
    GPIO_InitTypeDef GPIO_InitStructure;

    RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA, ENABLE);

    GPIO_InitStructure.GPIO_Pin = GPIO_Pin_1 | GPIO_Pin_2 | GPIO_Pin_3 |
                                  GPIO_Pin_5 | GPIO_Pin_6;
    GPIO_InitStructure.GPIO_Mode = GPIO_Mode_IPD;
    GPIO_Init(GPIOA, &GPIO_InitStructure);

    Key_Reset(&key_next,  Read_PA1);
    Key_Reset(&key_enter, Read_PA2);
}


/* Called from the 1 ms timer interrupt, so counters are milliseconds. */
static void Key_ScanOne(Key_t *key)
{
    u8 raw = key->read_pin();

    switch (key->state)
    {
        case KEY_IDLE:
            if (raw == 1) {
                key->state = KEY_PRESS_DEBOUNCE;
                key->counter = 0;
            }
            break;

        case KEY_PRESS_DEBOUNCE:
            if (raw == 1) {
                key->counter++;
                if (key->counter >= KEY_DEBOUNCE_MS) {
                    key->state = KEY_PRESSED;
                    key->hold_ms = 0;
                    key->flags &= KEY_FLAG_SUPPRESS;
                    key->press_count++;
                    if ((key->flags & KEY_FLAG_SUPPRESS) == 0) {
                        key->event |= KEY_EVENT_DOWN;
                    }
                }
            } else {
                key->state = KEY_IDLE;
                key->flags = 0;
            }
            break;

        case KEY_PRESSED:
            if (raw == 0) {
                key->state = KEY_RELEASE_DEBOUNCE;
                key->counter = 0;
            } else {
                key->hold_ms++;
                if ((key->flags & KEY_FLAG_SUPPRESS) == 0)
                {
                    if ((key->flags & KEY_FLAG_LONG) == 0 &&
                        key->hold_ms >= KEY_LONG_MS) {
                        key->flags |= KEY_FLAG_LONG;
                        key->event |= KEY_EVENT_LONG;
                    }
                    if (key->hold_ms >= KEY_REPEAT_DELAY_MS &&
                        ((key->hold_ms - KEY_REPEAT_DELAY_MS) % KEY_REPEAT_PERIOD_MS) == 0) {
                        key->flags |= KEY_FLAG_REPEAT;
                        key->event |= KEY_EVENT_REPEAT;
                    }
                }
            }
            break;

        case KEY_RELEASE_DEBOUNCE:
            if (raw == 0) {
                key->counter++;
                if (key->counter >= KEY_DEBOUNCE_MS) {
                    key->state = KEY_IDLE;
                    if ((key->flags & (KEY_FLAG_LONG | KEY_FLAG_REPEAT | KEY_FLAG_SUPPRESS)) == 0) {
                        key->event |= KEY_EVENT_CLICK;
                    }
                    key->flags = 0;
                }
            } else {
                key->state = KEY_PRESSED;
            }
            break;
    }
}


void Key_ScanAll(void)
{
    u8 i;

    for (i = 0; i < KEY_COUNT; i++)
    {
        Key_ScanOne(key_list[i]);
    }
}


KeyEvent_t Key_GetEvent(Key_t *key)
{
    KeyEvent_t e = KEY_EVENT_NONE;
    u32 primask = __get_PRIMASK();

    __disable_irq();
    if (key->event & KEY_EVENT_DOWN)
    {
        e = KEY_EVENT_DOWN;
        key->event &= (u8)~KEY_EVENT_DOWN;
    }
    else if (key->event & KEY_EVENT_CLICK)
    {
        e = KEY_EVENT_CLICK;
        key->event &= (u8)~KEY_EVENT_CLICK;
    }
    else if (key->event & KEY_EVENT_LONG)
    {
        e = KEY_EVENT_LONG;
        key->event &= (u8)~KEY_EVENT_LONG;
    }
    else if (key->event & KEY_EVENT_REPEAT)
    {
        e = KEY_EVENT_REPEAT;
        key->event &= (u8)~KEY_EVENT_REPEAT;
    }
    __set_PRIMASK(primask);

    return e;
}


void Key_ClearEvents(void)
{
    u8 i;
    u32 primask = __get_PRIMASK();

    __disable_irq();
    for (i = 0; i < KEY_COUNT; i++)
    {
        key_list[i]->event = KEY_EVENT_NONE;
        if (key_list[i]->state != KEY_IDLE)
        {
            key_list[i]->flags |= KEY_FLAG_SUPPRESS;
        }
    }
    __set_PRIMASK(primask);
}


u8 Key_IsPressed(const Key_t *key)
{
    return (u8)(key->state != KEY_IDLE);
}
