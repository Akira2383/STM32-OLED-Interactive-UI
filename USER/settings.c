#include "settings.h"
#include "oled.h"
#include "key.h"
#include "stm32f10x_flash.h"

#define SETTINGS_FLASH_ADDR   ((u32)0x0800FC00)
#define SETTINGS_MAGIC        ((u32)0x53455431)
#define DEFAULT_CONTRAST      ((u8)0xCF)

#define ITEM_CONTRAST 0
#define ITEM_INVERT   1
#define ITEM_BEST     2
#define ITEM_BACK     3
#define ITEM_COUNT    4

static u8  contrast;
static u8  invert;
static u16 high_score;

static u8  cursor;
static u8  editing;
static u8  edit_backup;


static u16 Settings_Checksum(u8 c, u8 inv, u16 score)
{
    return (u16)(((SETTINGS_MAGIC & 0xFFFF) ^ (SETTINGS_MAGIC >> 16)) +
                 c + inv + score);
}


static void Settings_Save(void)
{
    u16 checksum = Settings_Checksum(contrast, invert, high_score);
    u16 combined = (u16)contrast | ((u16)invert << 8);

    FLASH_Unlock();
    FLASH_ClearFlag(FLASH_FLAG_EOP | FLASH_FLAG_PGERR | FLASH_FLAG_WRPRTERR);
    FLASH_ErasePage(SETTINGS_FLASH_ADDR);
    FLASH_ProgramHalfWord(SETTINGS_FLASH_ADDR + 0, (u16)(SETTINGS_MAGIC & 0xFFFF));
    FLASH_ProgramHalfWord(SETTINGS_FLASH_ADDR + 2, (u16)(SETTINGS_MAGIC >> 16));
    FLASH_ProgramHalfWord(SETTINGS_FLASH_ADDR + 4, combined);
    FLASH_ProgramHalfWord(SETTINGS_FLASH_ADDR + 6, high_score);
    FLASH_ProgramHalfWord(SETTINGS_FLASH_ADDR + 8, checksum);
    FLASH_Lock();
}


void Settings_Init(void)
{
    const volatile u16 *p = (const volatile u16 *)SETTINGS_FLASH_ADDR;
    u32 magic = (u32)p[0] | ((u32)p[1] << 16);
    u8  c     = (u8)(p[2] & 0xFF);
    u8  inv   = (u8)(p[2] >> 8);
    u16 score = p[3];
    u16 sum   = p[4];

    if (magic == SETTINGS_MAGIC && sum == Settings_Checksum(c, inv, score))
    {
        contrast   = c;
        invert     = inv;
        high_score = score;
    }
    else
    {
        contrast   = DEFAULT_CONTRAST;
        invert     = 0;
        high_score = 0;
    }
}


void Settings_Apply(void)
{
    OLED_WR_Byte(0x81, OLED_CMD);
    OLED_WR_Byte(contrast, OLED_CMD);
    OLED_ColorTurn(invert ? 1 : 0);
}


void Settings_UpdateHighScore(u16 score)
{
    if (score > high_score)
    {
        high_score = score;
        Settings_Save();
    }
}


static void Settings_Draw(void)
{
    OLED_Clear_GRAM();
    OLED_ShowString(0, 0, (u8 *)"Settings", 12, 1);

    OLED_ShowString(0, 12, (u8 *)"Contrast:", 12, 1);
    OLED_ShowNum(60, 12, contrast, 3, 12, 1);

    OLED_ShowString(0, 24, (u8 *)"Invert:", 12, 1);
    OLED_ShowString(48, 24, (u8 *)(invert ? "ON" : "OFF"), 12, 1);

    OLED_ShowString(0, 36, (u8 *)"Best:", 12, 1);
    OLED_ShowNum(36, 36, high_score, 3, 12, 1);

    OLED_ShowString(0, 48, (u8 *)"Back", 12, 1);

    if (editing)
    {
        OLED_ShowString(84, 12, (u8 *)"EDIT", 12, 1);
    }
    else
    {
        OLED_ShowString(118, (u8)(12 + cursor * 12), (u8 *)"<", 12, 1);
    }
    OLED_Refresh();
}


void Settings_Enter(void)
{
    cursor = 0;
    editing = 0;
    Settings_Draw();
}


u8 Settings_Update(void)
{
    KeyEvent_t next_event = Key_GetEvent(&key_next);
    KeyEvent_t enter_event = Key_GetEvent(&key_enter);
    u8 changed = 0;

    if (next_event == KEY_EVENT_CLICK || next_event == KEY_EVENT_REPEAT)
    {
        if (editing)
        {
            contrast = (u8)(contrast + 8);
            Settings_Apply();
        }
        else
        {
            cursor++;
            if (cursor >= ITEM_COUNT) cursor = 0;
        }
        changed = 1;
    }

    if (enter_event == KEY_EVENT_CLICK)
    {
        if (editing)
        {
            editing = 0;
            Settings_Save();
        }
        else
        {
            switch (cursor)
            {
                case ITEM_CONTRAST:
                    editing = 1;
                    edit_backup = contrast;
                    break;

                case ITEM_INVERT:
                    invert ^= 1;
                    Settings_Apply();
                    Settings_Save();
                    break;

                case ITEM_BEST:
                    break;

                case ITEM_BACK:
                    return 1;
            }
        }
        changed = 1;
    }
    else if (enter_event == KEY_EVENT_LONG)
    {
        if (editing)
        {
            contrast = edit_backup;
            editing = 0;
            Settings_Apply();
            changed = 1;
        }
        else
        {
            return 1;
        }
    }

    if (changed)
    {
        Settings_Draw();
    }
    return 0;
}
