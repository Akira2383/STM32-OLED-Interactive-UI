#include "ui.h"
#include "oled.h"
#include "images.h"

extern u8 OLED_GRAM[144][8];

#define MENU_CURSOR_X 110

void UI_DrawBMP_Fast(u8 x, u8 y, u8 width, u8 height, const u8 *pic, u8 mode)
{
    u8 page;
    u8 col;
    u16 byte_index = 0;
    u8 start_page = (u8)(y / 8);

    if ((y & 0x07) != 0) return;
    if ((u16)x + width > 128) return;
    if ((u16)start_page + (u16)(height / 8) > 8) return;

    for (page = 0; page < (u8)(height / 8); page++)
    {
        for (col = 0; col < width; col++)
        {
            u8 temp = pic[byte_index++];
            OLED_GRAM[x + col][start_page + page] = mode ? temp : (u8)~temp;
        }
    }
    OLED_RefreshPages(start_page, (u8)(start_page + height / 8 - 1));
}


void UI_Draw_Menu(u8 cursor_pos)
{
    OLED_ShowString(0, 0,  (u8 *)"Terminal", 12, 1);
    OLED_ShowString(0, 12, (u8 *)"Squads", 12, 1);
    OLED_ShowString(0, 24, (u8 *)"Operator", 12, 1);
    OLED_ShowString(0, 36, (u8 *)"Store", 12, 1);
    OLED_ShowString(0, 48, (u8 *)"Base", 12, 1);

    OLED_ShowString(MENU_CURSOR_X, (u8)(cursor_pos * 12), (u8 *)"<", 12, 1);
    OLED_Refresh();
}


void UI_DrawGameMenu(u8 cursor_pos)
{
    OLED_Clear_GRAM();
    OLED_ShowString(0, 0,  (u8 *)"Games", 12, 1);
    OLED_ShowString(0, 14, (u8 *)"Snake", 12, 1);
    OLED_ShowString(0, 26, (u8 *)"Breakout", 12, 1);
    OLED_ShowString(0, 38, (u8 *)"Xmas Tree", 12, 1);
    OLED_ShowString(MENU_CURSOR_X, (u8)(14 + cursor_pos * 12), (u8 *)"<", 12, 1);
    OLED_ShowString(0, 56, (u8 *)"ENTER=OK LONG=BACK", 8, 1);
    OLED_Refresh();
}


void UI_DrawMenuCursor(u8 old_pos, u8 new_pos)
{
    u8 x, y;
    u8 first_page;
    u8 last_page;

    for (x = MENU_CURSOR_X; x < MENU_CURSOR_X + 8; x++)
    {
        for (y = (u8)(old_pos * 12); y < (u8)(old_pos * 12 + 12); y++)
        {
            OLED_DrawPoint(x, y, 0);
        }
    }
    OLED_ShowString(MENU_CURSOR_X, (u8)(new_pos * 12), (u8 *)"<", 12, 1);

    first_page = (u8)(old_pos * 12 / 8);
    if ((u8)(new_pos * 12 / 8) < first_page) first_page = (u8)(new_pos * 12 / 8);
    last_page = (u8)((old_pos * 12 + 11) / 8);
    if ((u8)((new_pos * 12 + 11) / 8) > last_page) last_page = (u8)((new_pos * 12 + 11) / 8);
    OLED_RefreshPages(first_page, last_page);
}

static void UI_ClearRegion(u8 y_start, u8 y_end)
{
    u16 x;
    u16 y;

static void UI_ClearRegion(u8 y_start, u8 y_end)
{
    /* 现有调用点的 y 范围都按 8 像素页对齐，直接按页清零 GRAM */
    OLED_ClearPages((u8)(y_start / 8), (u8)(y_end / 8));
}

void UI_ClearAudioRegions(void)
{
    UI_ClearRegion(0, 31);
    UI_ClearRegion(32, 63);
}

void UI_DrawWaveform(const u16 samples[ADC_SAMPLE_COUNT])
{
    u8 i;
    u16 min_val = 4095;
    u16 max_val = 0;
    u16 span;
    u8 previous_y;

    /* 先求本帧峰值，做自动增益：去直流 + 按峰值拉伸到 0~31 像素 */
    for (i = 0; i < ADC_SAMPLE_COUNT; i++)
    {
        if (samples[i] < min_val) min_val = samples[i];
        if (samples[i] > max_val) max_val = samples[i];
    }
    span = (u16)(max_val - min_val);
    if (span == 0) span = 1;      /* 信号完全平坦时避免除零 */

    UI_ClearRegion(0, 31);

    previous_y = (u8)(31 - (u32)(samples[0] - min_val) * 31 / span);
    OLED_DrawPoint(0, previous_y, 1);
    for (i = 1; i < ADC_SAMPLE_COUNT; i++)
    {
        u8 y = (u8)(31 - (u32)(samples[i] - min_val) * 31 / span);
        OLED_DrawLine((u8)(i - 1), previous_y, i, y, 1);
        previous_y = y;
    }
}

void UI_DrawSpectrum(const u8 bars[SPECTRUM_BAR_COUNT])
{
    u8 j;

    UI_ClearRegion(32, 63);
    for (j = 0; j < SPECTRUM_BAR_COUNT; j++)
    {
        u8 height = bars[j];
        u8 x;
        u8 y;

        if (height > 32) height = 32;
        for (x = (u8)(j * 8); x < (u8)(j * 8 + 8); x++)
        {
            for (y = (u8)(64 - height); y < 64; y++)
            {
                OLED_DrawPoint(x, y, 1);
            }
        }
    }
}

void UI_DrawLightPanel(const u16 *samples)
{
    u32 sum = 0;
    u16 mv;
    u16 avg;
    u8  fill;
    u8  x, y;
    u16 i;

    /* 128 点平均，抑制采样噪声 */
    for (i = 0; i < ADC_SAMPLE_COUNT; i++)
    {
        sum += samples[i];
    }
    avg = (u16)(sum / ADC_SAMPLE_COUNT);

    /* 12 位采样值换算为毫伏（满量程按 3.3V 估算） */
    mv = (u16)((u32)avg * 3300 / 4095);

    UI_ClearRegion(32, 63);

    /* 第一行：电压 + ADC 原始值 */
    OLED_ShowString(0,  33, (u8 *)"V:",  12, 1);
    OLED_ShowNum(12,  33, mv / 1000, 1, 12, 1);
    OLED_ShowString(18, 33, (u8 *)".",   12, 1);
    OLED_ShowNum(24,  33, mv % 1000, 3, 12, 1);
    OLED_ShowString(42, 33, (u8 *)"V",   12, 1);

    OLED_ShowString(72, 33, (u8 *)"ADC:", 12, 1);
    OLED_ShowNum(96,  33, avg, 4, 12, 1);

    /* 进度条外框 */
    OLED_DrawLine(0,   50, 127, 50, 1);
    OLED_DrawLine(0,   62, 127, 62, 1);
    OLED_DrawLine(0,   50, 0,   62, 1);
    OLED_DrawLine(127, 50, 127, 62, 1);

    /* 进度条填充 */
    fill = (u8)((u32)avg * 125 / 4095);
    for (x = 1; x <= fill; x++)
    {
        for (y = 51; y <= 61; y++)
        {
            OLED_DrawPoint(x, y, 1);
        }
    }
}
