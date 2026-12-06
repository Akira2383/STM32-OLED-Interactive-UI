#include "brick.h"
#include "stm32f10x.h"
#include "oled.h"
#include "key.h"
#include "timer.h"
#include "bsp_iwdg.h"
#include "stdlib.h"

/*==================== 游戏参数 ====================*/
#define FRAME_MS        40      /* 帧间隔 ms（整屏重绘，留出 I2C 刷新时间） */
#define FIELD_TOP       8       /* 顶部状态栏下方的场地边界 */
#define FIELD_BOTTOM    63
#define PADDLE_W        16
#define PADDLE_H        3
#define PADDLE_Y        58
#define PADDLE_STEP     5
#define BALL_W          2
#define BALL_H          2
#define BALL_SPEED      3
#define BRICK_COLS      12
#define BRICK_ROWS      4
#define BRICK_W         8
#define BRICK_H         4
#define BRICK_PITCH_X   10
#define BRICK_PITCH_Y   5
#define BRICK_X0        4
#define BRICK_Y0        12
#define LIVES_START     3

/*==================== 游戏数据 ====================*/
static u16 bricks[BRICK_ROWS];   /* 每行一个位掩码，bit c = 砖块存活 */
static u8  bricks_left;
static u8  paddle_x;
static u8  ball_x, ball_y;
static u8  prev_y;
static s8  ball_vx, ball_vy;
static u8  lives;
static u16 score;
static u32 last_frame;

/*==================== 内部函数 ====================*/

static u8 Brick_Alive(u8 row, u8 col)
{
    return (u8)((bricks[row] >> col) & 1u);
}

static void Brick_Fill(u8 x, u8 y, u8 w, u8 h)
{
    u8 i, j;

    for (i = 0; i < w; i++)
    {
        for (j = 0; j < h; j++)
        {
            OLED_DrawPoint((u8)(x + i), (u8)(y + j), 1);
        }
    }
}

static void Brick_DrawFrame(void)
{
    u8 r, c;

    OLED_Clear_GRAM();

    OLED_ShowString(0, 0, (u8 *)"S:", 8, 1);
    OLED_ShowNum(12, 0, score, 3, 8, 1);
    OLED_ShowString(100, 0, (u8 *)"L:", 8, 1);
    OLED_ShowNum(112, 0, lives, 1, 8, 1);

    OLED_DrawLine(0, FIELD_TOP, 127, FIELD_TOP, 1);
    OLED_DrawLine(0, FIELD_BOTTOM, 127, FIELD_BOTTOM, 1);
    OLED_DrawLine(0, FIELD_TOP, 0, FIELD_BOTTOM, 1);
    OLED_DrawLine(127, FIELD_TOP, 127, FIELD_BOTTOM, 1);

    for (r = 0; r < BRICK_ROWS; r++)
    {
        for (c = 0; c < BRICK_COLS; c++)
        {
            if (Brick_Alive(r, c))
            {
                Brick_Fill((u8)(BRICK_X0 + c * BRICK_PITCH_X),
                           (u8)(BRICK_Y0 + r * BRICK_PITCH_Y),
                           BRICK_W, BRICK_H);
            }
        }
    }

    Brick_Fill(paddle_x, PADDLE_Y, PADDLE_W, PADDLE_H);
    Brick_Fill(ball_x, ball_y, BALL_W, BALL_H);

    OLED_Refresh();
}

/* 球心贴在球拍上方，随机向左上或右上发出 */
static void Brick_ResetBall(void)
{
    ball_x = (u8)(paddle_x + PADDLE_W / 2 - BALL_W / 2);
    ball_y = (u8)(PADDLE_Y - BALL_H);
    prev_y = ball_y;
    ball_vy = (s8)-BALL_SPEED;
    ball_vx = (rand() & 1) ? (s8)BALL_SPEED : (s8)-BALL_SPEED;
}

/* 检测球与砖块的矩形重叠；命中后打掉砖块并按撞击方向反弹 */
static void Brick_CheckBricks(void)
{
    u8 r, c, bx, by;

    for (r = 0; r < BRICK_ROWS; r++)
    {
        for (c = 0; c < BRICK_COLS; c++)
        {
            if (!Brick_Alive(r, c)) continue;

            bx = (u8)(BRICK_X0 + c * BRICK_PITCH_X);
            by = (u8)(BRICK_Y0 + r * BRICK_PITCH_Y);

            if ((u8)(ball_x + BALL_W) > bx && ball_x < (u8)(bx + BRICK_W) &&
                (u8)(ball_y + BALL_H) > by && ball_y < (u8)(by + BRICK_H))
            {
                bricks[r] &= (u16)~(1u << c);
                bricks_left--;
                score++;

                if ((u8)(prev_y + BALL_H) <= by || prev_y >= (u8)(by + BRICK_H))
                {
                    ball_vy = (s8)-ball_vy;   /* 从上下方撞入 */
                }
                else
                {
                    ball_vx = (s8)-ball_vx;   /* 从侧面撞入 */
                }
                return;
            }
        }
    }
}

/* 推进一帧球的位置；返回 1 表示球掉出底线 */
static u8 Brick_UpdateBall(void)
{
    int nx, ny;
    s8 old_vx;
    s8 rel;

    prev_y = ball_y;

    nx = (int)ball_x + (int)ball_vx;
    ny = (int)ball_y + (int)ball_vy;

    if (nx < 1)
    {
        nx = 1;
        ball_vx = (s8)-ball_vx;
    }
    if (nx > 127 - BALL_W)
    {
        nx = 127 - BALL_W;
        ball_vx = (s8)-ball_vx;
    }
    if (ny < FIELD_TOP + 1)
    {
        ny = FIELD_TOP + 1;
        ball_vy = (s8)-ball_vy;
    }

    if (ball_vy > 0 &&
        ny + BALL_H > PADDLE_Y && ny < PADDLE_Y + PADDLE_H &&
        nx + BALL_W > paddle_x && nx < paddle_x + PADDLE_W)
    {
        old_vx = ball_vx;
        ny = PADDLE_Y - BALL_H;
        ball_vy = (s8)-BALL_SPEED;

        /* 击球点越靠边，横向速度越大 */
        rel = (s8)((nx + BALL_W / 2) - (paddle_x + PADDLE_W / 2));
        if (rel <= -6)      ball_vx = (s8)-2;
        else if (rel <= -2) ball_vx = (s8)-1;
        else if (rel >= 6)  ball_vx = (s8)2;
        else if (rel >= 2)  ball_vx = (s8)1;
        else                ball_vx = (old_vx > 0) ? (s8)1 : (s8)-1;
    }

    ball_x = (u8)nx;
    ball_y = (u8)ny;

    Brick_CheckBricks();

    return (u8)(ny > PADDLE_Y);
}

static void Brick_ShowEnd(const char *message)
{
    OLED_Clear_GRAM();
    OLED_ShowString(16, 16, (u8 *)message, 16, 1);
    OLED_ShowString(16, 40, (u8 *)"SCORE:", 12, 1);
    OLED_ShowNum(72, 40, score, 3, 12, 1);
    OLED_Refresh();

    Key_ClearEvents();
    while (Key_GetEvent(&key_next) == KEY_EVENT_NONE &&
           Key_GetEvent(&key_enter) == KEY_EVENT_NONE)
    {
        IWDG_Feed();
    }
    Key_ClearEvents();
}

static void Brick_Init(void)
{
    u8 r;

    for (r = 0; r < BRICK_ROWS; r++)
    {
        bricks[r] = (u16)0x0FFF;   /* 12 列全部存活 */
    }
    bricks_left = (u8)(BRICK_ROWS * BRICK_COLS);

    paddle_x = (u8)((128 - PADDLE_W) / 2);
    lives = LIVES_START;
    score = 0;

    srand(Timer_GetMs());
    Brick_ResetBall();
    last_frame = Timer_GetMs();
}

/*==================== 对外入口 ====================*/
void Brick_Run(void)
{
    u8 lost;
    u8 game_over = 0;
    u8 win = 0;

    Brick_Init();
    Brick_DrawFrame();

    while (1)
    {
        IWDG_Feed();

        if (Key_GetEvent(&key_enter) == KEY_EVENT_LONG)
        {
            break;   /* 长按 Enter 随时退出 */
        }

        if (Timer_GetMs() - last_frame < FRAME_MS)
        {
            continue;
        }
        last_frame = Timer_GetMs();

        if (Key_IsPressed(&key_next) &&
            (u8)(paddle_x + PADDLE_STEP) <= (u8)(128 - PADDLE_W))
        {
            paddle_x = (u8)(paddle_x + PADDLE_STEP);
        }
        if (Key_IsPressed(&key_enter) && paddle_x >= PADDLE_STEP)
        {
            paddle_x = (u8)(paddle_x - PADDLE_STEP);
        }

        lost = Brick_UpdateBall();
        if (lost)
        {
            lives--;
            if (lives == 0)
            {
                game_over = 1;
            }
            else
            {
                Brick_ResetBall();
            }
        }

        if (bricks_left == 0)
        {
            win = 1;
        }

        if (game_over || win)
        {
            break;
        }

        Brick_DrawFrame();
    }

    if (win)
    {
        Brick_ShowEnd("YOU WIN!");
    }
    else if (game_over)
    {
        Brick_ShowEnd("GAME OVER");
    }
}
