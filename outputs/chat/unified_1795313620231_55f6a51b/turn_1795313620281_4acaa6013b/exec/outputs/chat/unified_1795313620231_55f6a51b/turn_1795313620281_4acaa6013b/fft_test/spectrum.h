#ifndef __SPECTRUM_H
#define __SPECTRUM_H
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef signed char s8;
typedef signed short s16;
typedef signed int s32;
#define ADC_SAMPLE_COUNT 128
#define SPECTRUM_BAR_COUNT 16
void Spectrum_ComputeBars(const u8 samples[128], u8 bars[SPECTRUM_BAR_COUNT]);
#endif
