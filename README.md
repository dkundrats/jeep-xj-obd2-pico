# 1998 Jeep Cherokee (XJ) DIY OBD-II Live Data Reader

A DIY live OBD-II diagnostic reader for a **1998 Jeep Cherokee (XJ)** built with a **Raspberry Pi Pico / Pico 2** and a simple discrete breadboard circuit (**2 × PN2222 NPN transistors + 6 resistors**)—no ELM327, CAN shield, or dedicated transceiver IC required.

Tested live on a 1998 Jeep Cherokee XJ (`ISO 9141-2`, 5-baud `0x33` init, 10,400 baud K-Line on OBD-II Pin 7), reading both the Engine PCM (`0xD1`) and AW4 Transmission Control Module (`0x18`).

## Files

- **[BREADBOARD_WALKTHROUGH.md](BREADBOARD_WALKTHROUGH.md)** — Beginner-friendly, hole-by-hole breadboard guide for Raspberry Pi Pico / Pico 2 using standard Elegoo starter-kit parts (`2 × PN2222`, `3 × 1kΩ`, `1 × 5.1kΩ`, `1 × 10kΩ`, `1 × 2kΩ`), including a safe 3.3V desk self-test before connecting to the Jeep.
- **[pico_jeep_obd.py](pico_jeep_obd.py)** — MicroPython script for Raspberry Pi Pico / Pico 2. Handles 5-baud `0x33` slow init, 10,400 baud ISO 9141-2 framing, Mode 03 Stored DTCs, Mode 07 Pending DTCs (with Chrysler/Jeep `P1xxx` descriptions), and Mode 01 live sensor streaming (`RPM`, `ECT`, `MAP`, `TPS`, `STFT`, `LTFT`, `O2 B1S1/B1S2`, `Timing Advance`, `IAT`, `Load`, `Speed`).
- **[jeep_dashboard.py](jeep_dashboard.py)** — Zero-dependency live web plotting dashboard (`http://127.0.0.1:8765`, works on macOS and Linux with built-in Python 3). Plots live scrolling charts for **RPM**, **TPS + Timing**, **MAP**, **Fuel Trims (STFT/LTFT/Total)**, **O2 Sensors (Upstream vs Downstream)**, and **Temperatures**, auto-saves CSV logs, and supports `--demo` and `--replay`.
- **[run_pico.py](run_pico.py)** — Zero-dependency Python 3 launcher (pure stdlib) that uploads `pico_jeep_obd.py` to the Pico, opens the interactive terminal menu, and logs sessions to `jeep_session_log.txt`.
- **[WIRING_GUIDE.md](WIRING_GUIDE.md)** & **[jeep_obd.py](jeep_obd.py)** — Alternative full-size Raspberry Pi (Linux `termios2` UART) wiring guide and standalone Python 3 script (with `--selftest` and `--simulate` modes).

## Quick Start (Raspberry Pi Pico)

1. Flash official MicroPython onto your Pico / Pico 2 (`BOOTSEL` → drag `.uf2` onto USB drive).
2. Wire the breadboard per [BREADBOARD_WALKTHROUGH.md](BREADBOARD_WALKTHROUGH.md) and run the **Safe 3.3V Desk Self-Test (Option `1`)** first.
3. Upload and launch from Linux:
   ```bash
   python3 run_pico.py
   ```
   Or connect directly from macOS (once `pico_jeep_obd.py` is on the Pico):
   ```bash
   screen /dev/cu.usbmodem* 115200
   # then press Enter and run:
   # import pico_jeep_obd; pico_jeep_obd.main()
   ```
4. **Before connecting to the Jeep:** remove the temporary desk-test wire (`Left Red + → 24j`) and re-insert the `2kΩ` divider resistor (`30b → Ground`).
5. Connect Jeep OBD-II **Pin 5 (`GND`)**, **Pin 7 (`K-Line` → `28j`)**, and **Pin 16 (`+12V` → `24j`)**, turn the ignition key **ON** (or start the engine), and select Option **`2`** (Snapshot) or **`4`** (Continuous Live Stream).
