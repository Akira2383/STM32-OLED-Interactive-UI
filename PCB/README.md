# STM32 OLED UI 主板 (PCB)

为 `STM32-Custom-OLED-Animation` 固件配套的独立一体板：STM32F103C8T6 + USB-C 供电 + SWD + 0.96" I2C OLED + 双按键 + 模拟输入。

- 板框：60 × 45 mm，圆角 3 mm，2 层，1.6 mm 厚，4 × M3 安装孔
- 工程格式：KiCad 8（`STM32_OLED_UI.kicad_pro/.kicad_sch/.kicad_pcb`）
- 元件：39 个 + 4 个安装孔；原理图与 PCB 网络已对齐
- PCB 已完成布局，**未布线**（保留网络飞线，布线留给你）

> 原理图是"连通性优先"画法：每个引脚用一小段导线 + 网络标签连接，没有长走线。
> 这样导入后网络绝对正确，外观可以在立创EDA里随意重排；**请保留网络标签名称**，改名会断网。

## 文件

| 文件 | 说明 |
|---|---|
| `lceda/STM32_OLED_UI.epro` | **立创EDA专业版工程（推荐，直接导入/打开）** |
| `lceda/STM32_OLED_UI.elibz` | 转换时提取的器件库（备用） |
| `kicad/STM32_OLED_UI.kicad_pro` | KiCad 8 工程 |
| `kicad/STM32_OLED_UI.kicad_sch` | 原理图（内嵌官方符号，不依赖外部库） |
| `kicad/STM32_OLED_UI.kicad_pcb` | PCB（内嵌官方封装） |
| `kicad/STM32_OLED_UI_kicad.zip` | KiCad 工程压缩包（开始页导入用） |
| `kicad/BOM.csv` | 逐位号 BOM |
| `tools/` | 生成与自检脚本（可复现工程） |

## 导入立创EDA专业版

**首选：直接导入 `.epro`（已验证转换结果：43 个封装位号、25 个网络、131 个带网络焊盘）**

1. 立创EDA专业版 → **文件 → 导入 → 嘉立创EDA（专业版）**。
2. 选择 `lceda/STM32_OLED_UI.epro`。
3. 打开原理图确认 39 个元件、25 个网络；打开 PCB 确认 43 个封装（含 4 个安装孔）、板框和飞线。
4. 布线即可。

也可以直接双击 `.epro` 文件，或在开始页把 `.epro` 拖进去。

**备选：导入 KiCad 工程**

立创EDA专业版的 KiCad 导入入口要求 **从开始页导入 KiCad 打包的 zip**，而不是直接选单个 `.kicad_pro`：

1. 开始页 → **导入 → KiCad**。
2. 选择 `kicad/STM32_OLED_UI_kicad.zip`。

如果仍提示版本不支持，用官方的「嘉立创EDA格式转换助手」把 `kicad/` 目录转成 `.epro`（本工程的 `.epro` 就是这样生成的）。

## 接口定义

### J1 — USB-C（仅供电）

| 信号 | 说明 |
|---|---|
| VBUS | 5 V，经 F1（0.5 A 自恢复保险丝）进 AMS1117 |
| CC1 / CC2 | 各 5.1 kΩ 下拉到 GND（受电设备标识） |
| D+ / D- / SBU | 未连接（固件没有 USB 功能） |

### J3 — SWD 烧录（2.54 mm，5 pin）

| 脚 | 信号 | MCU |
|---|---|---|
| 1 | 3V3 | +3V3 |
| 2 | SWDIO | PA13 (34) |
| 3 | SWCLK | PA14 (37) |
| 4 | GND | GND |
| 5 | NRST | NRST |

### J4 — OLED（2.54 mm 母座，4 pin）

| 脚 | 信号 | MCU |
|---|---|---|
| 1 | GND | GND |
| 2 | VCC | +3V3 |
| 3 | SCL | PB6 (42) |
| 4 | SDA | PB7 (43) |

常见 0.96" SSD1306 模块的引脚顺序就是 GND/VCC/SCL/SDA。模块通常自带 4.7 kΩ 上拉；板上 R6/R7 是备用上拉，**模块已有上拉时可不焊**（并联后约 2.35 kΩ，低速软件 I2C 也能用，但不必要）。

### J5 — 模拟输入（3 pin）

| 脚 | 信号 | 说明 |
|---|---|---|
| 1 | 3V3 | 传感器供电 |
| 2 | AIN | 经 1 kΩ + 100 nF 低通到 PA0 (10) |
| 3 | GND | |

### J6 — 备用 GPIO（5 pin）

| 脚 | 信号 |
|---|---|
| 1 | PA3 (13) |
| 2 | PA5 (15) |
| 3 | PA6 (16) |
| 4 | 3V3 |
| 5 | GND |

### 按键 / 启动

| 位号 | 功能 | 接法 |
|---|---|---|
| SW1 | RESET | NRST 对 GND |
| SW2 | NEXT | PA1 (11) 对 3V3，内部下拉，按下为高 |
| SW3 | ENTER | PA2 (12) 对 3V3，内部下拉，按下为高 |
| J2 | BOOT0 | 1=BOOT0，2=3V3；**短接=串口下载，开路=正常运行** |

## 电源

```
USB-C VBUS ── F1 0.5A ── AMS1117-3.3 ── D2 SS14 ── +3V3 ── MCU / OLED / 上拉
                              │
                             GND
```

- D2 用于防止 SWD 探头的 3.3 V 反灌到稳压器输出。SWD 的 3V3 与板上 +3V3 直接相连。
- 因此 **USB 和探头同时给板子供电是允许的**，但长时间调试建议只保留一路。
- 电源指示 LED：D1 + R3（约 1.3 mA）。

## 时钟与复位

- Y1：8 MHz 3225 贴片晶振，C11/C12 = 20 pF；固件按 8 MHz HSE → PLL 72 MHz 配置，**不能省晶振**。
- NRST：R4 10 kΩ 上拉 + C13 100 nF + SW1。
- BOOT0：R5 10 kΩ 下拉 + J2 跳线。
- PB2/BOOT1：R9 10 kΩ 下拉。

## 装配注意

1. **先焊电源部分**（J1、F1、U1、C1/C2/C3、D2），上电测 +3V3 正常后再焊 MCU。
2. U2 为 LQFP-48，0.5 mm 间距；手工焊建议加助焊剂并用拖焊，或直接走嘉立创 PCBA。
3. OLED 母座建议用 2.54 mm 圆孔母座，模块插拔更稳。
4. 板上丝印已标 USB / OLED / SWD / RST / NEXT / ENTER / AIN / SPARE / BOOT0。
5. OLED 模块会从板子上边缘向外伸出约 25 mm，装外壳时预留空间；如需模块压在板上方，把 J4 旋转 180° 重新布局即可。

## 布线建议

- 设计规则：信号 0.25 mm，电源 0.5 mm，过孔 0.6/0.3 mm，间距 0.2 mm。
- 建议顺序：USB → 3.3V → 晶振 → SWD → OLED I2C → 按键 → ADC。
- 晶振走线尽量短，C11/C12 地回流直接到 MCU 的 GND 引脚，晶振下方不要走其他信号。
- 底层整片铺 GND；顶层剩余区域也可铺 GND，注意 I2C 与 ADC 之间留间距。
- ADC 的 R8/C14 靠近 MCU 的 PA0 放置，模拟走线远离 I2C 和晶振。
- USB-C 的 CC 电阻靠近 J1；VBUS 走线加宽。

## 与固件的对应关系

| 固件 | 板载 |
|---|---|
| 软件 I2C PB6/PB7 | J4 + R6/R7 |
| PA1/PA2 按键（高有效、内部下拉） | SW2/SW3 接 3V3 |
| PA0 ADC1_IN0 | J5 + RC 滤波 |
| 内部温度 / Vrefint | 无需外部器件 |
| Flash 末页存设置 | 无需外部 EEPROM |
| IWDG | 内部 LSI |
| 72 MHz | Y1 8 MHz |

## 已知取舍

- USB 只供电，不做 USB 通信（固件没有 USB 协议栈）。
- 没有 32.768 kHz LSE、没有外部 EEPROM、没有蜂鸣器。
- 没有 USB ESD 保护；若经常插拔，可在 VBUS/CC 上加 TVS。
- PA4/PA7/PB0/PB1/PB8/PB9/PB10/PB11/PB12–PB15/PC13–PC15 未引出，原理图中标为 no-connect。
