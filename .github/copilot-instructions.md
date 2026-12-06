# Repository instructions

## Project and build

- This is a bare-metal STM32F103C8T6 (Cortex-M3) project built in Keil MDK-ARM with ARMCC V5.06.
- Open `USER/OLED.uvprojx` in uVision and build target `Target 1` with `F7`; flash it with `F8` using ST-Link or DAP-Link.
- The project output is `OBJ/OLED.axf` and `OBJ/OLED.hex`. `USER/_build.log` is generated build evidence, not a test suite.
- There is no package manifest, CMake/Make build, automated test framework, or lint configuration. Verification is a successful uVision build followed by hardware execution.
- The STM32F1 device, startup, firmware library sources, include paths, and source membership are defined by `USER/OLED.uvprojx`. When adding or moving a source file, update that project file as well as the include paths in the target configuration.

## Architecture

- `USER/main.c` owns the application finite state machine. It uses `STATE_BOOT`, `STATE_MENU`, `STATE_SENSOR_PAGE`, `STATE_OPERATOR_PAGE`, `STATE_SETTINGS`, and `STATE_SYSTEM_INFO` to sequence boot artwork, menu navigation, the light-sensor page, the FFT view, persisted settings, and diagnostics.
- `USER/ui.c` contains application-level rendering: menu layout, sensor page, and fast 128x64 bitmap drawing. It depends on the OLED and bitmap modules rather than initializing hardware.
- `HARDWARE/OLED/oled.c` is the display hardware abstraction layer. The active transport is software I2C on PB6 (SCL) and PB7 (SDA); the hardware I2C implementation is left as commented deadlock workarounds.
- `USER/images.c` stores display bitmaps. The 128x64 logo is a 1024-byte column/page-oriented byte array intended for `UI_DrawBMP_Fast`.
- `USER/key.c` scans the two active keys (PA1 Next, PA2 Enter) from the TIM3 1 ms interrupt with a 20 ms debounce. Events are `DOWN`, `CLICK` (short release), `LONG` (600 ms), and `REPEAT` (400 ms delay, 120 ms period), consumed through `Key_GetEvent`. Call `Key_ClearEvents()` on page transitions; it also suppresses an in-progress press until release.
- `SYSTEM/timer/timer.c` provides a volatile millisecond counter from TIM3. Game timing and flash timing use `Timer_GetMs()`; do not replace it with blocking delays in state-machine or game loops.
- `USER/snake.c` is a separate blocking game loop invoked from the terminal menu. It owns snake state and returns to the menu only after its exit condition.
- `USER/bsp_adc.c` keeps ADC1 channel 0 on PA0 in free-running conversion and decimates it to 1 kHz from the TIM3 interrupt into a 128-sample ring buffer of full 12-bit values. The internal temperature sensor and Vrefint are read through the ADC injected group so they do not disturb the PA0 stream. Keep the input within the ADC's 0-3.3 V range; microphone modules need suitable bias/amplification.
- `USER/settings.c` persists OLED contrast, display inversion, and the Snake high score in the last 1 KB flash page (`0x0800FC00`) with a magic value and checksum.
- `USER/sysinfo.c` reports chip temperature, estimated VDD, Vrefint, uptime, reset cause, and key press counts.
- `USER/spectrum.c` removes the sample mean, applies a Hann window, performs a fixed-point 128-point FFT, and reduces its 64 bins to 16 bars. The Operator menu page calls it on the 12-bit buffer; the Base page does not. Because PA0 is slow-varying, the bars mostly show quantization/ripple noise.
- The Base page is split vertically: `USER/ui.c` draws the waveform only in rows 0-31 and the voltage/progress panel in rows 32-63. The Operator page shows a title in rows 0-31 and spectrum bars in rows 32-63.
- STM32 peripheral support comes from `STM32F10x_FWLib`, startup/core files come from `CORE/` and `USER/RTE/`, and system delay facilities come from `SYSTEM/delay/`.

## Hardware and rendering conventions

- OLED coordinates are 128 columns by 64 rows. The in-memory display is `OLED_GRAM[144][8]`, indexed by x and page (y / 8).
- Normal display updates should draw into `OLED_GRAM` and call `OLED_Refresh()`. Use `OLED_Clear_GRAM()` for a frame replacement, then `OLED_Refresh()`, as the Snake implementation does.
- `OLED_Clear()` both zeros and refreshes the physical display, so using it in a tight loop has a display-traffic cost.
- `UI_DrawBMP_Fast()` copies the bitmap into `OLED_GRAM` and flushes the affected pages; preserve its byte order and the `mode` convention (`0` invert, `1` normal).
- Preserve the current pin assignments: software I2C PB6/PB7, light ADC PA0, and the two active-high keys PA1 (Next) and PA2 (Enter). PA3/PA5/PA6 remain configured as pull-down inputs but are not scanned because the 5-key pad is prone to contact issues.

## Code conventions

- The codebase uses ARMCC-era C with project typedefs such as `u8`, `u16`, `u32` from `stm32f10x.h`; follow existing declarations and avoid modern-only C syntax that the ARMCC V5 toolchain would reject.
- Keep hardware initialization, peripheral registers, and ISR behavior near the owning module. `TIM3_IRQHandler` belongs in `timer.c`, and key GPIO/read callbacks belong in `key.c`.
- Use short module prefixes for public APIs: `OLED_`, `UI_`, `Key_`, `ADC_`, `Timer_`, and `Snake_`.
- Preserve the active state-machine loop structure in `main.c`: initialization once, then state dispatch in `while (1)`. New menu actions should return to a state rather than introduce a second app-level event loop unless implementing a self-contained mode such as Snake.
- Keys are scanned only from `TIM3_IRQHandler` via `Key_ScanAll()`. `Key_GetEvent()` consumes one pending event at a time; a short press yields `DOWN` then `CLICK`, and a long press yields `DOWN`, `REPEAT` events, and `LONG`, with no `CLICK` on release. UI pages act on `CLICK`/`LONG`; the Snake game acts on `DOWN` for immediate response.
- Interrupt-shared variables are `volatile`; the TIM3 millisecond counter is read via `Timer_GetMs()` rather than accessed directly.
