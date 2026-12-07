#include "tree.h"
#include "stm32f10x.h"
#include "oled.h"
#include "key.h"
#include "timer.h"
#include "bsp_iwdg.h"
#include "settings.h"
#include "stdlib.h"

/*==================== 参数 ====================*/
#define FRAME_MS          30    /* 统一帧间隔 */
#define TREE_CX           64
#define TREE_TOP          13    /* 树冠最高行 */
#define TREE_BOTTOM       57    /* 树冠底边行 */

#define TRUNK_X0          60
#define TRUNK_X1          67
#define TRUNK_Y0          58
#define TRUNK_Y1          63

#define STAR_CX           64
#define STAR_CY           7
#define STAR_BOX_X0       58
#define STAR_BOX_X1       70
#define STAR_BOX_Y0       1
#define STAR_BOX_Y1       12

#define SNOW_COUNT        8     /* 不超过 10 个 */
#define LIGHT_COUNT       6

#define STAR_PERIOD_MS    480   /* 与呼吸周期 2600ms 不同步 */
#define STAR_ON_MS        300
#define BREATH_PERIOD_MS  2600
#define CONTRAST_MIN      0x60
#define CONTRAST_MAX      0xF0
#define CONTRAST_DEFAULT  0xCF

/*==================== 数据结构 ====================*/
typedef struct {
    u8 top;
    u8 bottom;
    u8 half_w;
} TreeLayer;

typedef struct {
    u8 x;
    u8 y;
    u8 speed;
    u8 size;
    u8 visible;
} Snow_t;

typedef struct {
    u8  x;
    u8  y;
    u8  on;
    u32 next_ms;
} Light_t;

/* 三层树冠自上而下重叠，避免各层衔接处出现深缺口 */
static const TreeLayer tree_layers[3] = {
    {13, 29, 13},
    {23, 43, 22},
    {31, 57, 32}
};

/* 半周期正弦表，值域 0~32，用于缓动呼吸 */
static const u8 sine_tab[16] = {
    0, 6, 12, 18, 23, 26, 29, 30, 32, 30, 29, 26, 23, 18, 12, 6
};

static Snow_t  snow[SNOW_COUNT];
static Light_t lights[LIGHT_COUNT];

static u8  dirty_pages;        /* 每帧只刷新被改动的页范围 */
static u8  enter_rows;         /* 出场动画已画出的行数 */
static u8  tree_complete;
static u32 scene_start;        /* 出场结束时刻，星与呼吸从此计时 */
static u8  star_mode;          /* 0xFF 表示尚未绘制 */
static u8  contrast_last;

/*==================== 基础绘制 ====================*/
static void Tree_MarkPoint(u8 x, u8 y, u8 on)
{
    if (x >= 128 || y >= 64) return;
    OLED_DrawPoint(x, y, on);
    dirty_pages |= (u8)(1u << (y >> 3));
}

/* 该行树冠半宽：取所有覆盖该行的三角形中最宽者，整数对齐、左右对称 */
static u8 Tree_HalfAt(u8 y)
{
    u8 i;
    u8 best = 0;

    for (i = 0; i < 3; i++)
    {
        const TreeLayer *l = &tree_layers[i];
        u8 height;
        u8 half;

        if (y < l->top || y > l->bottom) continue;

        height = (u8)(l->bottom - l->top);
        if (height == 0) continue;

        half = (u8)(((u16)(y - l->top) * l->half_w + height / 2) / height);
        if (half > best) best = half;
    }
    return best;
}

/* 判断像素是否属于树/树干/星的安全区，雪花不得进入，避免擦除时打穿画面 */
static u8 Tree_Contains(u8 x, u8 y)
{
    u8 dx;

    if (y >= TREE_TOP && y <= TREE_BOTTOM)
    {
        dx = (x > TREE_CX) ? (u8)(x - TREE_CX) : (u8)(TREE_CX - x);
        if (dx <= Tree_HalfAt(y)) return 1;
    }
    if (x >= TRUNK_X0 && x <= TRUNK_X1 && y >= TRUNK_Y0 && y <= TRUNK_Y1) return 1;
    if (x >= STAR_BOX_X0 && x <= STAR_BOX_X1 &&
        y >= STAR_BOX_Y0 && y <= STAR_BOX_Y1) return 1;

    return 0;
}

static void Tree_DrawRow(u8 y)
{
    u8 half = Tree_HalfAt(y);
    u8 i;

    Tree_MarkPoint(TREE_CX, y, 1);
    for (i = 1; i <= half; i++)
    {
        Tree_MarkPoint((u8)(TREE_CX - i), y, 1);
        Tree_MarkPoint((u8)(TREE_CX + i), y, 1);
    }
}

static void Tree_DrawTrunk(void)
{
    u8 x, y;

    for (x = TRUNK_X0; x <= TRUNK_X1; x++)
    {
        for (y = TRUNK_Y0; y <= TRUNK_Y1; y++)
        {
            Tree_MarkPoint(x, y, 1);
        }
    }
}

/*==================== 雪花 ====================*/
static u8 Snow_IsVisible(const Snow_t *p)
{
    u8 dx, dy;

    for (dy = 0; dy < p->size; dy++)
    {
        for (dx = 0; dx < p->size; dx++)
        {
            u8 x = (u8)(p->x + dx);
            u8 y = (u8)(p->y + dy);

            if (x >= 128 || y >= 64) return 0;
            if (Tree_Contains(x, y)) return 0;
        }
    }
    return 1;
}

static void Snow_Paint(const Snow_t *p, u8 on)
{
    u8 dx, dy;

    for (dy = 0; dy < p->size; dy++)
    {
        for (dx = 0; dx < p->size; dx++)
        {
            Tree_MarkPoint((u8)(p->x + dx), (u8)(p->y + dy), on);
        }
    }
}

static void Snow_Reset(Snow_t *p)
{
    p->y = 0;
    p->x = (u8)(rand() % 128);
    p->speed = (u8)(1 + rand() % 2);
    if (p->size == 2 && p->x > 126) p->x = 126;
}

static void Snow_Init(void)
{
    u8 i;

    for (i = 0; i < SNOW_COUNT; i++)
    {
        Snow_t *p = &snow[i];

        p->y = (u8)(rand() % 64);
        p->x = (u8)(rand() % 128);
        p->speed = (u8)(1 + rand() % 2);
        p->size = (u8)((rand() % 3) == 0 ? 2 : 1);
        if (p->size == 2 && p->x > 126) p->x = 126;
        p->visible = 0;
    }
}

static void Snow_Update(void)
{
    u8 i;

    for (i = 0; i < SNOW_COUNT; i++)
    {
        Snow_t *p = &snow[i];

        if (p->visible) Snow_Paint(p, 0);
        p->visible = 0;

        p->y = (u8)(p->y + p->speed);
        if ((u16)p->y + p->size > 63) Snow_Reset(p);

        if (Snow_IsVisible(p))
        {
            Snow_Paint(p, 1);
            p->visible = 1;
        }
    }
}

/*==================== 出场动画 ====================*/
static void Tree_EnterStep(void)
{
    u8 y;

    if (tree_complete) return;

    y = (u8)(TREE_BOTTOM - enter_rows);
    Tree_DrawRow(y);
    enter_rows++;

    if (enter_rows > (u8)(TREE_BOTTOM - TREE_TOP))
    {
        tree_complete = 1;
        scene_start = Timer_GetMs();
        star_mode = 0xFF;
    }
}

/*==================== 顶星 ====================*/
static void Tree_ClearStarBox(void)
{
    u8 x, y;

    for (y = STAR_BOX_Y0; y <= STAR_BOX_Y1; y++)
    {
        for (x = STAR_BOX_X0; x <= STAR_BOX_X1; x++)
        {
            Tree_MarkPoint(x, y, 0);
        }
    }
}

/* big=1 为完整八角星，big=0 为小十字，交替形成独立于呼吸的闪烁 */
static void Tree_DrawStar(u8 big)
{
    s8 dx, dy;
    u8 ax, ay;
    u8 arm = big ? 4 : 2;
    u8 diag = big ? 2 : 1;

    Tree_ClearStarBox();

    for (dy = -arm; dy <= arm; dy++)
    {
        ay = (u8)(dy < 0 ? -dy : dy);
        for (dx = -arm; dx <= arm; dx++)
        {
            ax = (u8)(dx < 0 ? -dx : dx);

            if ((ax == 0 && ay <= arm) ||
                (ay == 0 && ax <= arm) ||
                (ax == ay && ax <= diag))
            {
                Tree_MarkPoint((u8)(STAR_CX + dx), (u8)(STAR_CY + dy), 1);
            }
        }
    }
}

static void Tree_StarUpdate(u32 now)
{
    u8 mode;
    u32 t;

    if (!tree_complete) return;

    t = (now - scene_start) % STAR_PERIOD_MS;
    mode = (u8)(t < STAR_ON_MS ? 1 : 0);

    if (mode == star_mode) return;

    Tree_DrawStar(mode);
    star_mode = mode;
}

/*==================== 树内彩灯 ====================*/
static void Lights_Init(void)
{
    u8 i, tries;

    for (i = 0; i < LIGHT_COUNT; i++)
    {
        Light_t *l = &lights[i];
        u8 y, half, offset;
        u8 j, dup;

        tries = 0;
        do {
            y = (u8)(TREE_TOP + 3 + rand() % (TREE_BOTTOM - TREE_TOP - 5));
            half = Tree_HalfAt(y);
            tries++;
        } while (half < 3 && tries < 8);

        offset = (u8)(rand() % (2 * half + 1));
        l->x = (u8)(TREE_CX - half + offset);
        l->y = y;
        l->on = 0;
        l->next_ms = 0;

        /* 避免两颗灯落在同一像素上互相擦除 */
        dup = 0;
        for (j = 0; j < i; j++)
        {
            if (lights[j].x == l->x && lights[j].y == l->y) dup = 1;
        }
        if (dup) l->x = TREE_CX;   /* 落到中轴，保证仍在树体内 */
    }
}

static void Lights_Start(u32 now)
{
    u8 i;

    for (i = 0; i < LIGHT_COUNT; i++)
    {
        lights[i].next_ms = now + (u32)(50 + rand() % 400);
    }
}

static void Lights_Update(u32 now)
{
    u8 i;

    for (i = 0; i < LIGHT_COUNT; i++)
    {
        Light_t *l = &lights[i];

        if ((s32)(now - l->next_ms) < 0) continue;

        l->on = (u8)!l->on;
        Tree_MarkPoint(l->x, l->y, (u8)!l->on);   /* 灯亮时留下暗像素 */
        l->next_ms = now + (u32)(110 + rand() % 320);
    }
}

/*==================== 对比度呼吸 ====================*/
static void Tree_BreathUpdate(u32 now)
{
    u32 t;
    u8 phase, idx, value, contrast;

    if (!tree_complete) return;

    t = (now - scene_start) % BREATH_PERIOD_MS;
    phase = (u8)(t * 32u / BREATH_PERIOD_MS);
    idx = (u8)(phase < 16 ? phase : 31 - phase);
    value = sine_tab[idx];
    contrast = (u8)(CONTRAST_MIN +
                    (u16)value * (CONTRAST_MAX - CONTRAST_MIN) / 32u);

    if (contrast == contrast_last) return;

    OLED_WR_Byte(0x81, OLED_CMD);
    OLED_WR_Byte(contrast, OLED_CMD);
    contrast_last = contrast;
}

/*==================== 帧调度 ====================*/
static void Tree_Flush(void)
{
    u8 i;
    u8 first = 0;
    u8 last = 0;
    u8 found = 0;

    if (dirty_pages == 0) return;

    for (i = 0; i < 8; i++)
    {
        if (dirty_pages & (u8)(1u << i))
        {
            if (!found)
            {
                first = i;
                found = 1;
            }
            last = i;
        }
    }
    OLED_RefreshPages(first, last);
    dirty_pages = 0;
}

static void Tree_Frame(u32 now)
{
    Snow_Update();

    if (!tree_complete)
    {
        Tree_EnterStep();
        if (tree_complete)
        {
            Lights_Start(now);
            Tree_DrawStar(1);
            star_mode = 1;
            contrast_last = CONTRAST_DEFAULT;
        }
    }

    if (tree_complete)
    {
        Tree_StarUpdate(now);
        Lights_Update(now);
    }
    Tree_BreathUpdate(now);
    Tree_Flush();
}

void Tree_Run(void)
{
    u32 last_frame;

    srand(Timer_GetMs());

    OLED_Clear_GRAM();
    dirty_pages = 0;
    enter_rows = 0;
    tree_complete = 0;
    star_mode = 0xFF;
    contrast_last = CONTRAST_DEFAULT;

    Tree_DrawTrunk();
    Snow_Init();
    Lights_Init();
    OLED_Refresh();
    dirty_pages = 0;

    Key_ClearEvents();
    last_frame = Timer_GetMs();

    while (1)
    {
        u32 now = Timer_GetMs();

        IWDG_Feed();

        if (Key_GetEvent(&key_enter) == KEY_EVENT_LONG) break;

        if ((u32)(now - last_frame) >= FRAME_MS)
        {
            last_frame += FRAME_MS;
            if ((u32)(now - last_frame) > FRAME_MS * 2) last_frame = now;
            Tree_Frame(now);
        }
    }

    Settings_Apply();   /* 恢复用户设置的对比度与反色 */
    Key_ClearEvents();
}
