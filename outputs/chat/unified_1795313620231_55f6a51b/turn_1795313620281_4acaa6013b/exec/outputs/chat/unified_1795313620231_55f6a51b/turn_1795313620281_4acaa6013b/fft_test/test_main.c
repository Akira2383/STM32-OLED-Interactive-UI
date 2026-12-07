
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
