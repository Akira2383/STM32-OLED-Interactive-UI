# STM32 Custom OLED UI & State Machine

This project is an interactive display system based on the **STM32F103C8T6** microcontroller, driving a 0.96-inch I2C OLED (SSD1306). 

Unlike basic text-only demos, this project implements a complete **Finite State Machine (FSM)** architecture to handle custom bitmap rendering, boot animations, an interactive terminal menu with a game submenu (Snake / Breakout / Christmas Tree), a real-time sensor visualization page, a live FFT view, a system diagnostics page, and persisted device settings.

##  UI Showcase

The system boots up with a custom 128x64 Rhodes Island logo, featuring a normal/inverted blinking animation. After the boot sequence, it transitions smoothly into an "Arknights" terminal-style menu with a moving cursor. All five entries are wired: Terminal opens a game submenu (Snake / Breakout / Christmas Tree), Squads opens the system diagnostics page, Operator opens the live FFT view, Store opens persisted settings, and Base opens the live sensor page.

![UI Showcase](https://cdn.jsdelivr.net/gh/Akira2383/STM32-OLED-Interactive-UI@main/images/ui_showcase.gif)

##  Key Features

*   **Custom Bitmap Rendering:** Implemented a low-level `ShowPicture` / `UI_DrawBMP_Fast` function to parse 1024-byte hex arrays into OLED GRAM pixels, displaying a full-screen 128x64 image.
*   **Finite State Machine (FSM):** Decoupled the UI logic into distinct states (`STATE_BOOT`, `STATE_MENU`, `STATE_GAME_MENU`, `STATE_SENSOR_PAGE`, `STATE_OPERATOR_PAGE`, `STATE_SETTINGS`, `STATE_SYSTEM_INFO`), ensuring smooth transitions and preventing rendering conflicts.
*   **Interactive Terminal Menu:** Five menu entries with a looping cursor. Next supports hold-to-repeat scrolling; a short Enter press activates the entry and a long Enter press goes back from any sub-page.
*   **Snake Game:** A self-contained game mode on a 32x16 grid (4x4 pixel cells, 150ms steps) with wall/self collision detection, a win condition, and a blinking end screen.
*   **Breakout Game:** 48 bricks in a 12x4 grid, a 16-pixel paddle and a 2x2 ball with per-frame collision against walls, paddle and bricks. Next moves the paddle right and Enter moves it left; holding Enter for 600 ms quits. Three lives, a live score/lives HUD, and win/lose end screens. Rendered by a full-screen redraw every 40 ms.
*   **Christmas Tree Page:** A third Games entry runs a non-blocking 30 ms animation scheduled from the 1 ms timer timestamp, with no delays. The three triangular tiers are revealed bottom-up one pixel row per frame, then the star appears. Up to 8 snow particles with random speeds and sizes fall behind the tree and wrap to the top; erasing and redrawing only the changed pixels avoids a full-screen clear, and dirty pages are refreshed in one contiguous I2C burst. A sine-eased breathing animation modulates SSD1306 contrast on a 2.6 s cycle, the top star twinkles on its own 480 ms timer, and six random ornament pixels blink inside the tree. Long Enter returns to the Games submenu.
*   **Live Sensor Page:** The ADC on PA0 runs in free-running conversion and is decimated to 1 kHz by the 1 ms timer into a 128-sample ring buffer using the full 12-bit range. The upper half renders an auto-gaining waveform (~30ms refresh), while the lower half shows the voltage, raw ADC value, and a progress bar (~100ms refresh).
*   **Operator Spectrum Page:** The Operator menu entry opens a live FFT view. `spectrum.c` runs a 128-point fixed-point FFT (mean removal, Hann window, Q15 twiddles, lookup-table square root) over the 12-bit ADC samples and reduces 64 bins into 16 bars. The title sits in the upper half and the bars in the lower half. Note: the PA0 light-sensor input is slow-varying, so the bars mostly reflect quantization and ripple noise rather than a meaningful spectrum.
*   **System Diagnostics Page (Squads):** Reads the internal temperature sensor and Vrefint through the ADC injected group (without disturbing the PA0 stream), estimates VDD, and shows uptime, reset cause, and per-key press counters.
*   **Persisted Settings (Store):** OLED contrast and display inversion are stored in the last 1 KB flash page with a magic value and checksum; the Snake high score is stored there as well. Settings survive power cycles without an external EEPROM.
*   **Hardware-to-Software I2C Fallback:** Attempted to use the STM32 hardware I2C peripheral (`I2C1`). Due to the infamous "F103 I2C Bus Deadlock" hardware bug causing the system to hang, I gracefully rolled back to a stable software-simulated I2C driver. The UI logic remains completely independent of the underlying driver.
*   **Event-Driven Key Driver:** Two keys in use (PA1 Next, PA2 Enter), scanned from the 1 ms timer interrupt with a 20 ms stable-time debounce state machine. Events are `DOWN` (used by the game), `CLICK`, `LONG` (600 ms), and `REPEAT` (after 400 ms, every 120 ms), consumed through `Key_GetEvent()`. State transitions suppress any in-progress press until release so it cannot leak into the next page.
*   **Independent Watchdog:** LSI 40kHz with a /64 prescaler and reload value 1875, giving roughly a 3-second timeout.

##  Hardware

The firmware runs on a custom 60 × 45 mm two-layer board (`PCB/`) built around the STM32F103C8T6, mounted in a 3D-printed enclosure (`enclosure/`).

![PCB](images/pcb.png)

*   **Power**: USB-C (5 V supply only) → 0.5 A fuse → AMS1117-3.3 → Schottky diode → +3V3
*   **OLED**: 0.96" SSD1306 module plugs into the 4-pin socket J4 (GND / VCC / SCL / SDA)
*   **SCL**: PB6 (Software I2C)
*   **SDA**: PB7 (Software I2C)
*   **Keys**: PA1 (Next), PA2 (Enter) — internal pull-down, active high (pressed = 3.3V). PA3/PA5/PA6 are left as spare inputs (the original 5-key pad is prone to contact issues, so only two keys are used). SW1 is the reset button.
*   **Analog Input**: PA0 (ADC1 Channel 0, 0–3.3V), routed through an RC filter from the 3-pin input J5
*   **Debug**: 5-pin SWD header J3 (3V3 / SWDIO / SWCLK / GND / NRST)

Note: PA2 is defined as `OLED_RES` in `oled.h`, but that initialization is commented out and the pin is actually used as the Enter key.

See `PCB/README.md` for the schematic, layout and BOM details.

###  Enclosure

The board fits into a two-part 3D-printed shell (front shell, back cover and three button caps; 56.1 × 65.1 × 22.4 mm). STL files are in `enclosure/stl/`, and the full design notes and print settings are in `enclosure/README.md`.

![Enclosure](enclosure/renders/hero.png)

##  Tech Stack & Architecture

*   **MCU**: STM32F103C8T6 (ARM Cortex-M3)
*   **Toolchain**: Keil MDK-ARM V5.39 (ARMCC v5.06 update 6)
*   **Version Control**: Git / GitHub Desktop
*   **Image Processing**: PCtoLCD2002 (Column-by-column C51 format)

**Architecture Note:** 
The `main.c` handles only the application logic (FSM and UI rendering). The `oled.c` acts as the hardware abstraction layer (HAL), handling the I2C communication. This decoupling allows for easy future upgrades (e.g., switching to SPI or a different screen). All rendering, including bitmap blits, is buffered in `OLED_GRAM[144][8]` and flushed to the panel in page-sized I2C bursts, either with `OLED_Refresh()` or with `OLED_RefreshPages()` when only part of the screen changed.

## How to Build

1. Clone this repository.
2. Open `USER/OLED.uvprojx` in Keil MDK.
3. Build the project (`F7`).
4. Flash the code to the board using DAP-Link or ST-Link (`F8`).

The build produces `OBJ/OLED.axf` and `OBJ/OLED.hex`. There is no CMake/Make/CI setup; verification is a successful uVision build followed by hardware execution.
