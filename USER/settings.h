#ifndef __SETTINGS_H
#define __SETTINGS_H
#include "stm32f10x.h"

void Settings_Init(void);
void Settings_Apply(void);
void Settings_UpdateHighScore(u16 score);

void Settings_Enter(void);
u8   Settings_Update(void);

#endif
