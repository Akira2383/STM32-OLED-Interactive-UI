# STM32 OLED UI 主板 (PCB)

为 `STM32-Custom-OLED-Animation` 固件配套的独立一体板：STM32F103C8T6 + USB-C 供电 + SWD + 0.96" I2C OLED + 双按键 + 模拟输入。

- 板框：60 × 45 mm，圆角 3 mm，2 层，1.6 mm 厚，4 × M3 安装孔
- 工程格式：KiCad 10（PCB `20260206` / 原理图 `20260306`，已由 KiCad 10 重新铺铜并保存）
- 元件：39 个 + 4 个安装孔；原理图与 PCB 网络已对齐
- PCB 已完成布局**与布线**：25 个网络全部连通，F.Cu / B.Cu 双面铺 GND，可直接出板
- 电源主干 30 mil（0.762 mm），LQFP-48 / USB-C 细间距焊盘处自动缩颈到 0.2 mm

## 布局

- 电源链（J1 → F1 → C1 → U1 → C2 → D2 → C3）贴近左侧 USB 输入，10uF 输入/输出电容环绕 U1，缩短 VBUS/3V3 大电流回路。
- OSC：Y1 紧贴 U2 左侧引脚 5/6。XTAL_IN 焊盘到引脚 5 约 1.7 mm；XTAL_OUT 焊盘到引脚 6 约 4.7 mm。3225 四脚晶振的两个信号焊盘是对角排列的，同一封装无法让两端同时贴住相邻的 5/6 脚，因此取“一端最近”的摆法。C11 紧贴 XTAL_IN（距引脚 5 约 1.6 mm），C12 紧贴 Y1 的 XTAL_OUT 焊盘（约 1.4 mm），负载电容回路保持最短。
- 去耦：C9/C10（VDDA）距引脚 9 约 2.6 / 2.1 mm；C13（NRST）距引脚 7 约 3.0 mm。C14（AIN）移到 U2 上方约 2.5 mm 的空区，给 0.6 mm 过孔让出 U2 左侧的逃逸通道；R8/C11/R5 也各微调 0.2–0.4 mm，为相邻的 0.6 mm 过孔留出 0.2 mm 间距。C4/C9–C14/Y1 与 U2 的器件外框有少量重叠，这是为了让焊盘尽量贴近引脚；实际铜箔间距由 DRC 保证。
- SW1/SW2/SW3 等距排在底边（中心 x = 14/30/46 mm）；OLED 座 J4 居中贴顶边，方便外壳面板开孔对齐。
- C5/C6/C7 分别贴近 U2 的 VDD 引脚 48/36/24，C8（4.7uF）放在右侧电源入口。

> 原理图是"连通性优先"画法：每个引脚用一小段导线 + 网络标签连接，没有长走线。
> 这样导入后网络绝对正确，外观可以在立创EDA里随意重排；**请保留网络标签名称**，改名会断网。

## 文件

| 文件 | 说明 |
|---|---|
| `kicad/STM32_OLED_UI_kicad.zip` | **立创EDA 4.1.128 实测可导入的工程包（推荐）** |
| `kicad/STM32_OLED_UI.kicad_pro` | KiCad 10 工程（设计规则已显式写入） |
| `kicad/DRC_report.rpt` | 官方 `kicad-cli pcb drc` 报告（0 违规 / 0 未连接） |
| `kicad/gerber/` | Gerber 与 Excellon 钻孔文件（22 个） |
| `kicad/STM32_OLED_UI_gerber.zip` | Gerber 打包，可直接上传嘉立创 |
| `kicad/STM32_OLED_UI.kicad_sch` | 原理图（内嵌官方符号，不依赖外部库） |
| `kicad/STM32_OLED_UI.kicad_pcb` | PCB（内嵌官方封装） |
| `kicad/BOM.csv` | 逐位号 BOM |
| `tools/generate_board.py` | 生成原理图 / 布局 / BOM / 工程文件 |
| `tools/route_board.py` | 两层自动布线（A*）＋ 30 mil 电源主干/自动缩颈 ＋ 双面 GND 铺铜 ＋ 板边缝合过孔 |
| `tools/check_board.py` | 原理图与封装一致性自检 |
| `tools/check_routes.py` | 布线连通性 / 0.2 mm 间距 / 板边自检 |

## 导入立创EDA专业版

已在 **立创EDA专业版 4.1.128** 实测导入成功（原理图、PCB、封装、网络全部保留）。

1. 立创EDA专业版 → **文件 → 导入 → KiCad**（开始页的“导入KiCad”按钮也可以）。
2. 选择 `kicad/STM32_OLED_UI_kicad.zip`。
3. 弹出注意事项，点 **确认**。
4. 导入对话框保持默认“导入文档”“自动关联封装/3D模型”，点 **导入**。
5. 选择 **新建工程**，工程名如 `STM32_OLED_UI_kicad`，文件格式选 **eprj2**，点 **导入**。
6. 提示成功后选择 **在新窗口打开**；左侧工程树里双击“原理图”和“PCB”即可查看。

注意：
- 直接选单个 `.kicad_pro` 或双击会失败，必须走上面的“导入 → KiCad”并选 zip。
- 立创EDA 4.x 的工程文件是 SQLite 的 `.eprj2`，旧版格式转换助手生成的 `.epro` 会报“导入的 zip 格式不符合标准”，本工程不再提供 `.epro`。
- 导入得到的是**工程快照**，后续修改 `kicad/` 里的源文件不会自动同步；改完需重新导入。工程名重复会提示“工程名称已存在”，换个名字导入即可（旧工程可自行删除）。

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

## 布线结果

已用 `tools/route_board.py` 完成两层布线，规则如下：

| 项目 | 实际值 |
|---|---|
| 一般信号 | 0.20 mm |
| VBUS / VBUS_F / +3V3_REG / +3V3 / VDDA | 30 mil = 0.762 mm 主干 |
| LQFP-48 / USB-C 焊盘出口 | 0.20 mm 缩颈（0.5 / 0.8 mm 间距焊盘无法直接出 0.762 mm 线） |
| GND | F.Cu + B.Cu 双面整片铺铜；焊盘到过孔支线优先 0.762 mm，密集处 0.2 mm |
| 间距 | 0.20 mm（铺铜按 0.35 mm 避让） |
| 过孔 | **全部 167 个统一 0.60 mm 外径 / 0.30 mm 钻孔**（含 101 个板边 GND 缝合孔） |
| 板边铜皮 | ≥ 0.30 mm |

- GND 用双面铜皮而不是细线：F.Cu 与 B.Cu 各铺一整片 GND。每个贴片地焊盘就近打一个过孔下地，另在板子四周空闲区加 101 个 0.6/0.3 mm 缝合过孔，把顶层与底层地连成一体。绝大多数过孔中心在焊盘外；USB-C VBUS 与 R9 地焊盘等少数大焊盘沿用板上原有的 via-in-pad 做法（这两处没有能放下 0.6 mm 孔的焊盘外位置）。
- 30 mil 网络在 LQFP-48、USB-C 焊盘处自动缩颈；VBUS 从 USB-C 焊盘经 0.2 mm 短颈到 F1，F1 之后为 30 mil。VDDA 从 U2 引脚 9 经短颈到 C9/C10，其余为 30 mil。
- 0.5 mm 间距的 LQFP-48 采用两层扇出：左/右/上/下四边引脚的出口通道在布线前预留，避免相邻网络抢占通道；晶振 C11/C12 与 Y1 的回路保持最短。
- 4 个安装孔（H1–H4）与 USB-C 定位孔周围设 0.32 mm（≥12 mil）铜箔禁布区（keepout），禁止铺铜、走线和过孔；板边圆角按实际轮廓避让。
- 铺铜由 KiCad 10 重新填充并保存为当前格式，不再使用旧版 `filled_polygon` 条带填充；`route_board.py` 写完后会自动调用 `kicad-cli pcb drc --refill-zones --save-board` 完成格式升级与铺铜。
- 官方 DRC（对发布板重新铺铜复验）：**0 违规、0 未连接**。工程规则已把四类非电气检查设为忽略：courtyard 外框重叠（去耦电容刻意贴近 U2，实际器件本体不碰撞）、封装库版本差异（内嵌 KiCad 8 封装 vs 本机 KiCad 10 库）、丝印压铜/重叠（中文标注与高密度封装）、文字高度。电气规则（间距、过孔、孔间距、板边）全部保持 error。
- 板边铜皮最小 0.4196 mm；工程规则按嘉立创 ≥0.4 mm 工艺设为 0.3 mm，因此板边告警按工艺能力放行。
- 自动布线后曾出现 10 处断头（+3V3 主干 4 处、NRST/KEY_NEXT/KEY_ENTER/OLED_SCL/OLED_SDA 各 1 处），本发布板已手工补线并重新铺铜；重新布线后请以官方 DRC 的 unconnected 结果为准。
- 0.6 mm 过孔比原 0.4 mm 孔径每边多 0.1 mm 铜盘，U2 左侧原 0.4 mm 过孔刚好挤过的通道放不下。本发布板对 AIN/VDDA 两条网络做了手工重布，并把 XTAL_OUT 外部过孔移到 Y1 外侧；重跑 `tools/route_board.py` 后如遇 0.6 mm 过孔放不下，按同样思路微调过孔位置与走线。
- Gerber 由 `kicad-cli pcb export gerbers` 与 `kicad-cli pcb export drill` 生成，见 `kicad/gerber/`；上传嘉立创可直接用 `kicad/STM32_OLED_UI_gerber.zip`。

重新生成（先生成布局，再布线；直接跑生成脚本会清掉布线）：

```bash
python tools/generate_board.py
python tools/route_board.py -o kicad/STM32_OLED_UI.kicad_pcb
python tools/check_board.py
python tools/check_routes.py kicad/STM32_OLED_UI.kicad_pcb
```

> `route_board.py` 不带 `-o` 时只做一次布线试算、不落盘；改完 `generate_board.py` 里的布局后按上面的顺序重跑即可。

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
