import os, shutil, subprocess

root = os.environ['DEEPTUTOR_WORKSPACE_ROOT']
out = "outputs/chat/unified_1795313620231_55f6a51b/turn_1795313620281_4acaa6013b/fft_test"
os.makedirs(out, exist_ok=True)

# stub headers so the real spectrum.c compiles on PC
open(os.path.join(out, "spectrum.h"), "w").write(
"""#ifndef __SPECTRUM_H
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
""")
open(os.path.join(out, "bsp_adc.h"), "w").write("#ifndef __BSP_ADC_H\n#define __BSP_ADC_H\n#endif\n")

shutil.copy(os.path.join(root, "USER", "spectrum.c"), os.path.join(out, "spectrum_copy.c"))

open(os.path.join(out, "test_main.c"), "w").write(r"""
#include <stdio.h>
#include <math.h>
#include "spectrum.h"

static u8 samples[128];
static u8 bars[16];

static void run(const char *title, double f1, double a1, double f2, double a2)
{
    int i;
    double fs = 1000.0;   /* TIM3 1ms -> 1kHz */
    for (i = 0; i < 128; i++)
    {
        double v = 128.0 + a1 * sin(2.0 * 3.14159265358979 * f1 * i / fs)
                         + a2 * sin(2.0 * 3.14159265358979 * f2 * i / fs);
        if (v < 0) v = 0;
        if (v > 255) v = 255;
        samples[i] = (u8)(v + 0.5);
    }
    Spectrum_ComputeBars(samples, bars);
    printf("%s\n  f=%5.1fHz -> expect bin %5.2f -> bar %4.1f | f=%5.1fHz -> bin %5.2f\n  bars: ",
           title, f1, f1 * 128.0 / fs, f1 * 128.0 / fs / 4.0, f2, f2 * 128.0 / fs);
    for (i = 0; i < 16; i++) printf("%3d", bars[i]);
    printf("\n\n");
}

int main(void)
{
    run("A: single tone 125 Hz (bin 16)", 125.0, 60.0, 0.0, 0.0);
    run("B: single tone 250 Hz (bin 32)", 250.0, 60.0, 0.0, 0.0);
    run("C: single tone 62 Hz  (bin 8)",   62.0, 60.0, 0.0, 0.0);
    run("D: two tones 125+375 Hz",        125.0, 50.0, 375.0, 50.0);
    run("E: single tone 400 Hz (bin 51)", 400.0, 60.0, 0.0, 0.0);
    return 0;
}
""")

cmd = ("cd %s && gcc -std=c89 -O2 -Wall test_main.c spectrum_copy.c -lm -o ffttest && ./ffttest" % out)
p = subprocess.run(["bash", "-lc", cmd], capture_output=True, text=True)
print(p.stdout)
print(p.stderr[-3000:])