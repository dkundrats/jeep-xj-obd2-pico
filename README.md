# 1998 Jeep Cherokee (XJ) DIY OBD-II Live Data Reader (Rust + Raspberry Pi Pico)

A DIY bare-metal Rust OBD-II diagnostic reader for a **1998 Jeep Cherokee (XJ)** built with a **Raspberry Pi Pico (RP2040)** and a discrete breadboard circuit (**2 × PN2222 NPN transistors + 6 resistors**)—no ELM327, CAN shield, or dedicated transceiver IC required.

Communicates over **ISO 9141-2** (5-baud `0x33` slow init, 10,400 baud half-duplex K-Line on OBD-II Pin 7), reading the Engine PCM and AW4 Transmission Control Module.

## Project Layout

- **`firmware/`** — Bare-metal `#![no_std]` Rust firmware for the **Raspberry Pi Pico (RP2040)** built on [`embassy-rp`](https://github.com/embassy-rs/embassy):
  - [firmware/src/kline.rs](firmware/src/kline.rs) — ISO 9141-2 K-Line driver on `UART0` (`GP0` TX / `GP1` RX). Handles drift-free 5-baud `0x33` GPIO bit-banging, 10,400 baud 8N1 UART handshake (`0x55` sync → `KW1`/`KW2` → `~KW2` → `0xCC` ack), byte-by-byte 5 ms `P4` spacing for Chrysler JTEC PCMs, half-duplex echo handling, and supported PID discovery.
  - [firmware/src/obd.rs](firmware/src/obd.rs) — Checksum-validated ISO 9141-2 frame extractor (`0x48 0x6B`), Mode `0x03` Stored & Mode `0x07` Pending DTC decoder with 68 Chrysler/Jeep XJ `P0xxx`/`P1xxx` descriptions, and Mode `0x01` live sensor decoders (`MIL`, `Fuel Status`, `RPM`, `ECT`, `MAP`, `TPS`, `STFT`, `LTFT`, `O2 B1S1/B1S2`, `Timing Advance`, `IAT`, `Load`, `Speed`, `Battery Voltage`).
  - [firmware/src/console.rs](firmware/src/console.rs) — USB CDC ACM serial console (`/dev/ttyACM*` / `COM*`) with non-blocking `Ctrl-C` detection during live streaming.
  - [firmware/src/main.rs](firmware/src/main.rs) — Interactive menu: Desk Self-Test (`1`), 10-Sample Snapshot (`2`), Raw Hex Debug (`3`), and Continuous Live Stream (`4`).
  - [firmware/jeep-pico-firmware.uf2](firmware/jeep-pico-firmware.uf2) — Pre-built RP2040 UF2 image ready to drag-and-drop onto the Pico.
- **`src/`** — Rust host CLI serial terminal and session logger:
  - [src/run_interface.rs](src/run_interface.rs) — Auto-detects the Pico serial port (`/dev/ttyACM*`, `/dev/ttyUSB*`, `/dev/cu.usbmodem*`), asserts DTR, opens a raw-mode interactive console (`Ctrl-]` to exit), and logs every session to `jeep_session_log.txt`.
- **Hardware Documentation:**
  - [BREADBOARD_WALKTHROUGH.md](BREADBOARD_WALKTHROUGH.md) — Hole-by-hole breadboard guide for the Raspberry Pi Pico using standard Elegoo starter-kit parts (`2 × PN2222`, `3 × 1kΩ`, `1 × 5.1kΩ`, `1 × 10kΩ`, `1 × 2kΩ`), including the safe 3.3V desk self-test.
  - [WIRING_GUIDE.md](WIRING_GUIDE.md) — 3.3V ↔ 12V non-inverting circuit schematic, resistor math, Jeep OBD-II connector pinout, and safety rules.

## Quick Start

### 1. Wire the Breadboard
Follow [BREADBOARD_WALKTHROUGH.md](BREADBOARD_WALKTHROUGH.md) to wire the 2-transistor K-Line level shifter on your breadboard.

### 2. Flash the Pico Firmware
Either use the pre-built UF2 or build from source:

- **Pre-built UF2:**
  1. Hold **BOOTSEL** on the Pico while plugging it into USB, then release **BOOTSEL**.
  2. Copy `firmware/jeep-pico-firmware.uf2` onto the `RPI-RP2` drive. The Pico reboots automatically and appears as a USB serial device (`Pico ISO 9141-2 Reader`).

- **Build from source:**
  ```bash
  rustup target add thumbv6m-none-eabi
  cd firmware
  cargo build --release
  picotool uf2 convert -t elf \
    target/thumbv6m-none-eabi/release/jeep-pico-firmware \
    jeep-pico-firmware.uf2 --family rp2040
  ```

### 3. Connect With the Host CLI
From the repository root:
```bash
cargo run
# or specify a port explicitly:
cargo run -- --port /dev/ttyACM0
```
Press **`Ctrl-]`** anytime to exit the serial console. Output is automatically appended to `jeep_session_log.txt`.

> **Linux permissions:** If opening `/dev/ttyACM0` returns `Permission denied`, add yourself to `dialout` (`sudo usermod -aG dialout $USER`) and log out/in (or run `newgrp dialout`).
>
> **WSL2 users:** Attach the Pico's USB serial port (`VID:PID 2e8a:000a`) from an Administrator Windows PowerShell using `usbipd`:
> ```powershell
> usbipd list
> usbipd bind --busid <BUSID>
> usbipd attach --wsl --busid <BUSID>
> ```

### 4. Desk Self-Test & Jeep Connection
1. **Run the Safe 3.3V Desk Self-Test first** (Menu Option **`1`**) per [BREADBOARD_WALKTHROUGH.md](BREADBOARD_WALKTHROUGH.md) to verify `GP0` → `Q1` → `Q2` → `GP1` loopback before connecting to the Jeep.
2. **Before connecting to the Jeep:** remove the temporary desk-test jumper (`Left Red + → 24j`) and re-insert the **`2kΩ`** voltage-divider resistor (`30b → Ground`).
3. With the ignition **OFF**, connect Jeep OBD-II **Pin 5 (`GND`)**, **Pin 7 (`K-Line` → `28j`)**, and **Pin 16 (`+12V` → `24j`)**.
4. Turn the ignition key **ON** (or start the engine) and choose Option **`2`** (10-sample snapshot + report), **`3`** (raw hex debug), or **`4`** (continuous live stream; press **`Ctrl-C`** to stop and print the summary report).
