#include "stm32f10x.h"
#include "delay.h"
#include "oled.h"
#include "ui.h"
#include "images.h"
#include "bsp_adc.h"
#include "key.h"
#include "timer.h"
#include "snake.h"
#include "brick.h"
#include "tree.h"
#include "spectrum.h"
#include "bsp_iwdg.h"
#include "settings.h"
#include "sysinfo.h"

static u16 adc_samples[ADC_SAMPLE_COUNT];
static u8 spectrum_bars[SPECTRUM_BAR_COUNT];

static void App_EnterMenu(u8 menu_cursor)
{
    Key_ClearEvents();
    OLED_Clear_GRAM();
    UI_Draw_Menu(menu_cursor);
}

int main(void)
{
    u8 current_state = STATE_BOOT;
    u8 menu_cursor = MENU_TERMINAL;
    u8 game_cursor = GAME_SNAKE;
    u32 waveform_timer = 0;
    u32 panel_timer = 0;
    u32 spectrum_timer = 0;

    delay_init();
    SysInfo_Init();
    OLED_Init();
    Settings_Init();
    Settings_Apply();
    ADC_Sampling_Init();
    Key_Init();
    Timer_Init();

    while (1)
    {
        IWDG_Feed();

        if (current_state == STATE_BOOT)
        {
            delay_ms(500);
            UI_DrawBMP_Fast(0, 0, 128, 64, logo_bmp, 1);
            delay_ms(1500);
            UI_DrawBMP_Fast(0, 0, 128, 64, logo_bmp, 0);
            delay_ms(500);

            current_state = STATE_MENU;
            menu_cursor = MENU_TERMINAL;
            App_EnterMenu(menu_cursor);
            IWDG_Init();
        }
        else if (current_state == STATE_MENU)
        {
            KeyEvent_t next_event = Key_GetEvent(&key_next);
            KeyEvent_t enter_event = Key_GetEvent(&key_enter);

            if (next_event == KEY_EVENT_CLICK || next_event == KEY_EVENT_REPEAT)
            {
                u8 old_cursor = menu_cursor;
                menu_cursor++;
                if (menu_cursor > MENU_BASE) menu_cursor = MENU_TERMINAL;
                UI_DrawMenuCursor(old_cursor, menu_cursor);
            }

            if (enter_event == KEY_EVENT_CLICK)
            {
                if (menu_cursor == MENU_BASE)
                {
                    current_state = STATE_SENSOR_PAGE;
                    waveform_timer = Timer_GetMs();
                    panel_timer = waveform_timer;
                    Key_ClearEvents();
                    UI_ClearAudioRegions();
                    OLED_Refresh();
                }
                else if (menu_cursor == MENU_TERMINAL)
                {
                    current_state = STATE_GAME_MENU;
                    game_cursor = GAME_SNAKE;
                    Key_ClearEvents();
                    UI_DrawGameMenu(game_cursor);
                }
                else if (menu_cursor == MENU_OPERATOR)
                {
                    current_state = STATE_OPERATOR_PAGE;
                    spectrum_timer = Timer_GetMs() - 100;
                    Key_ClearEvents();
                    OLED_Clear_GRAM();
                    OLED_ShowString(0, 0, (u8 *)"Operator", 12, 1);
                    OLED_ShowString(0, 16, (u8 *)"Spectrum", 12, 1);
                    OLED_Refresh();
                }
                else if (menu_cursor == MENU_SQUADS)
                {
                    current_state = STATE_SYSTEM_INFO;
                    Key_ClearEvents();
                    SysInfo_Enter();
                }
                else if (menu_cursor == MENU_STORE)
                {
                    current_state = STATE_SETTINGS;
                    Key_ClearEvents();
                    Settings_Enter();
                }
            }
        }
        else if (current_state == STATE_SENSOR_PAGE)
        {
            KeyEvent_t enter_event = Key_GetEvent(&key_enter);
            u32 now;
            u8 waveform_due;
            u8 panel_due;

            if (enter_event == KEY_EVENT_CLICK || enter_event == KEY_EVENT_LONG)
            {
                current_state = STATE_MENU;
                App_EnterMenu(menu_cursor);
                continue;
            }

            now = Timer_GetMs();
            waveform_due = (now - waveform_timer >= 30);
            panel_due = (now - panel_timer >= 100);

            if (ADC_IsBufferReady() && (waveform_due || panel_due))
            {
                ADC_CopySamples(adc_samples);
                if (waveform_due)
                {
                    UI_DrawWaveform(adc_samples);
                    waveform_timer = now;
                }
                if (panel_due)
                {
                    UI_DrawLightPanel(adc_samples);
                    panel_timer = now;
                }
                if (waveform_due && panel_due) OLED_RefreshPages(0, 7);
                else if (waveform_due) OLED_RefreshPages(0, 3);
                else OLED_RefreshPages(4, 7);
            }
        }
        else if (current_state == STATE_OPERATOR_PAGE)
        {
            KeyEvent_t enter_event = Key_GetEvent(&key_enter);
            u32 now;

            if (enter_event == KEY_EVENT_CLICK || enter_event == KEY_EVENT_LONG)
            {
                current_state = STATE_MENU;
                App_EnterMenu(menu_cursor);
                continue;
            }

            now = Timer_GetMs();
            if (ADC_IsBufferReady() && (now - spectrum_timer >= 100))
            {
                spectrum_timer = now;
                ADC_CopySamples(adc_samples);
                Spectrum_ComputeBars(adc_samples, spectrum_bars);
                UI_DrawSpectrum(spectrum_bars);
                OLED_RefreshPages(4, 7);
            }
        }
        else if (current_state == STATE_SETTINGS)
        {
            if (Settings_Update())
            {
                current_state = STATE_MENU;
                App_EnterMenu(menu_cursor);
            }
        }
        else if (current_state == STATE_SYSTEM_INFO)
        {
            if (SysInfo_Update())
            {
                current_state = STATE_MENU;
                App_EnterMenu(menu_cursor);
            }
        }
        else if (current_state == STATE_GAME_MENU)
        {
            KeyEvent_t next_event = Key_GetEvent(&key_next);
            KeyEvent_t enter_event = Key_GetEvent(&key_enter);

            if (next_event == KEY_EVENT_CLICK || next_event == KEY_EVENT_REPEAT)
            {
                game_cursor++;
                if (game_cursor >= GAME_COUNT) game_cursor = GAME_SNAKE;
                UI_DrawGameMenu(game_cursor);
            }

            if (enter_event == KEY_EVENT_CLICK)
            {
                if (game_cursor == GAME_SNAKE)
                {
                    Snake_Run();
                }
                else if (game_cursor == GAME_BRICK)
                {
                    Brick_Run();
                }
                else
                {
                    Tree_Run();
                }
                Key_ClearEvents();
                UI_DrawGameMenu(game_cursor);
            }
            else if (enter_event == KEY_EVENT_LONG)
            {
                current_state = STATE_MENU;
                App_EnterMenu(menu_cursor);
            }
        }
    }
}
