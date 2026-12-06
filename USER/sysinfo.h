#ifndef __SYSINFO_H
#define __SYSINFO_H
#include "stm32f10x.h"

void SysInfo_Init(void);
void SysInfo_Enter(void);
u8   SysInfo_Update(void);

#endif
