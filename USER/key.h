#ifndef __KEY_H
#define __KEY_H
#include "stm32f10x.h"


typedef enum {
    KEY_IDLE = 0,
    KEY_PRESS_DEBOUNCE,
    KEY_PRESSED,
    KEY_RELEASE_DEBOUNCE
} KeyState_t;


typedef enum {
    KEY_EVENT_NONE   = 0,
    KEY_EVENT_DOWN   = 1,
    KEY_EVENT_CLICK  = 2,
    KEY_EVENT_LONG   = 4,
    KEY_EVENT_REPEAT = 8
} KeyEvent_t;


typedef struct {
    KeyState_t state;
    volatile u8 event;
    u8 counter;
    u16 hold_ms;
    u8 flags;
    u16 press_count;
    u8 (*read_pin)(void);
} Key_t;


extern Key_t key_next;
extern Key_t key_enter;

void Key_Init(void);
void Key_ScanAll(void);
KeyEvent_t Key_GetEvent(Key_t *key);
void Key_ClearEvents(void);
u8 Key_IsPressed(const Key_t *key);

#endif
