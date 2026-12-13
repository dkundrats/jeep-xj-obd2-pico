# 1998 Jeep Cherokee (XJ) OBD-II Live Reader — Raspberry Pi 2B + Breadboard Guide

A **1998 Jeep Cherokee (XJ)** communicates engine/OBD-II diagnostics over **ISO 9141-2** (a single-wire, 12V, half-duplex serial line at **10,400 baud** on OBD-II **Pin 7 / K-Line**).

Because it is plain slow serial (not CAN bus), you **do not** need an ELM327, MCP2515, or L9637D transceiver chip. You can build a safe **3.3V ↔ 12V non-inverting interface** right on a breadboard using **2 common NPN transistors and 5–6 resistors**.

---

## ⚠️ CRITICAL SAFETY RULES (READ FIRST)

1. **NEVER connect OBD-II Pin 7 (K-Line) or Pin 16 (+12V) directly to any Raspberry Pi GPIO pin.**
   - Raspberry Pi 2B GPIOs are strictly **3.3V max**. The Jeep's K-Line idles at **12V–14.4V** (up to 14.4V with the engine running) and will permanently destroy the Pi if wired directly.
2. **Power the Raspberry Pi separately** (e.g., a 5V USB power bank or a 5V USB car charger in the cigarette lighter). Do **not** power the Pi from OBD-II Pin 16.
3. **Never short OBD-II Pin 16 (+12V) to Pin 4/5 (GND).** Wrap bare jumper tips in electrical tape if inserting wires directly into the OBD-II connector so they cannot touch.
4. **Run `--selftest` on your desk first** (see Step 5 below) before plugging into the Jeep.

---

## 1. Parts Needed (Standard Breadboard / Starter Kit Parts)

- **Raspberry Pi 2 Model B** (running Raspberry Pi OS)
- **Breadboard + jumper wires**
- **2 × NPN transistors** — virtually any common small-signal NPN works:
  - `2N2222`, `PN2222` *(included in Elegoo starter kits)*, `2N3904`, `BC547`, `BC337`, `S8050`, or `C1815`
  - *Check the pinout of your exact transistor!* For Elegoo's **`PN2222`** (and `2N2222`/`2N3904`), hold the **flat face toward you** with legs pointing down: **Left = Emitter (E), Middle = Base (B), Right = Collector (C)**. (`BC547` is reversed: C-B-E.)
- **5 or 6 Resistors (¼W standard kit resistors):**
  - **`R_K` (K-Line 12V Pull-Up):** Two **`1 kΩ`** resistors in parallel (= `500 Ω`, safely rated for 0.5W) — *or* one `510 Ω` / `470 Ω` (½W) — *or* a single `1 kΩ` (¼W) works fine too.
  - **`R1` (Q1 Base):** `4.7 kΩ` or **`5.1 kΩ`** *(Elegoo kit value; anything from `2 kΩ` to `10 kΩ` works)*
  - **`R2` (Q1 Collector / Q2 Base):** **`1 kΩ`** (or `2 kΩ`)
  - **`R3` + `R4` (RX Voltage Divider, 12V–14.4V → safe 2.0V–2.6V for Pi):**
    - **Option A (Elegoo kit exact values):** `R3 = 10 kΩ`, `R4 = 2 kΩ` *(1/6 ratio: 12.6V → 2.1V, 14.4V → 2.4V, safe up to 19.8V!)*
    - **Option B:** `R3 = 47 kΩ`, `R4 = 10 kΩ`
    - **Option C:** `R3 = 10 kΩ`, `R4 = 2.2 kΩ`

> **Note on the Elegoo Power MB V2 (MB102 Breadboard Power Supply):** Do **not** use the Power MB V2 in the Jeep. It is a 3.3V/5V linear power supply (not a signal translator), its AMS1117 regulators max out at ~15V (risky with a 14.4V alternator + spikes), and it cannot supply enough current for a Raspberry Pi 2B. Keep it off the breadboard when connected to the Jeep.

---

## 2. Connector Pinouts

### 1998 Jeep Cherokee XJ OBD-II Port (Under Driver-Side Dash)

Looking **straight into** the female trapezoidal port under the steering column (wider side on top):

```text
       ______________________________________
      /  1    2    3   [4]  [5]   6   [7]   8 \
     /   9   10   11   12   13   14   15  [16] \
     --------------------------------------------
```

Only **3 connections** are needed from the Jeep:
- **Pin 4 or Pin 5:** Ground (`GND`) *(either works; Pin 5 is Signal Ground)*
- **Pin 7:** **K-Line** (ISO 9141-2 data line — Pink wire behind the plug on most '98 XJs)
- **Pin 16:** **+12V Battery** (used ONLY to feed the `R_K` pull-up resistor)

### Raspberry Pi 2B GPIO Header (Only 4 Pins Used)

Looking at the 40-pin header with the USB ports pointing **down** (Pin 1 is top-left):

| Physical Pin | BCM Name | Role in This Circuit |
| :--- | :--- | :--- |
| **Pin 1** | **3.3V** | Pull-up power for Q1/Q2 driver (NEVER use 5V!) |
| **Pin 6** | **GND** | Common ground (connects to breadboard GND rail & Jeep Pin 4/5) |
| **Pin 8** | **GPIO 14 (TXD)** | UART Transmit to Q1 base |
| **Pin 10** | **GPIO 15 (RXD)** | UART Receive from RX voltage divider |

---

## 3. Breadboard Circuit Schematic (Non-Inverting 3.3V ↔ 12V)

This circuit is **non-inverting**, which matches the Raspberry Pi's hardware UART (`/dev/ttyAMA0`) directly:
- **TX (Pi Pin 8 → Jeep Pin 7):** Two cascaded NPN transistors (`Q1` inverts, `Q2` inverts back). When Pi TXD idles HIGH (3.3V), `Q1` is ON → `Q2` is OFF → K-Line idles HIGH (12V). When Pi TXD drops LOW (0V), `Q1` turns OFF → `R2` turns `Q2` ON → K-Line pulls LOW (0V).
- **RX (Jeep Pin 7 → Pi Pin 10):** A precision resistor divider (`R3` / `R4`) steps 0V–14.4V safely down to 0V–2.6V (non-inverting).

```text
                                                      +12V (Jeep OBD Pin 16)
                                                        |
                                                      [R_K]  (Two 1kΩ in parallel = 500Ω,
                                                        |     or one 1kΩ resistor)
        Pi Pin 1 (+3.3V)                                |
               |                                        +-----------> Jeep OBD Pin 7 (K-LINE)
             [R2] (1 kΩ)                                |         |
               |                                        |        [R3] (47 kΩ  --OR--  10 kΩ)
               +-------------------+                    |         |
               |                   |                    |         +-------> Pi Pin 10 (GPIO 15 / RXD)
               C (Collector)       |                    C (Coll)  |
  Pi Pin 8     |                   B (Base)             |        [R4] (10 kΩ  --OR--  2.2 kΩ)
 (GPIO 14) --[R1]-- B (Q1 NPN)     +---- Q2 (NPN) ------+         |
  (TXD)     (4.7kΩ) |                                   |         |
               E (Emitter)                              E (Emit)  |
               |                                        |         |
              GND                                      GND       GND
               |________________________________________|_________|
                                         |
                        Common GND Rail <+---> Pi Pin 6 (GND)
                                         +---> Jeep OBD Pin 4 or 5 (GND)
```

### Double-Check Wiring Table (Pin-by-Pin)

| From | To | Component / Wire |
| :--- | :--- | :--- |
| Pi Pin 6 (`GND`) | Breadboard `GND` rail | Wire |
| Jeep OBD Pin 4 or 5 (`GND`) | Breadboard `GND` rail | Wire |
| Pi Pin 1 (`3.3V`) | Breadboard `3.3V` rail | Wire |
| Pi Pin 8 (`GPIO 14 TXD`) | `Q1` Base | `R1` (`4.7 kΩ`) |
| `Q1` Emitter | Breadboard `GND` rail | Wire |
| Breadboard `3.3V` rail | `Q1` Collector | `R2` (`1 kΩ`) |
| `Q1` Collector | `Q2` Base | Wire |
| `Q2` Emitter | Breadboard `GND` rail | Wire |
| `Q2` Collector | **K-Line Node** (unused breadboard row) | Wire |
| Jeep OBD Pin 16 (`+12V`) | **K-Line Node** | `R_K` (two `1 kΩ` in parallel, or one `1 kΩ`) |
| **K-Line Node** | Jeep OBD Pin 7 (`K-Line`) | Wire |
| **K-Line Node** | **RX Node** (unused breadboard row) | `R3` (`47 kΩ` or `10 kΩ`) |
| **RX Node** | Breadboard `GND` rail | `R4` (`10 kΩ` if R3=47kΩ, or `2.2 kΩ` if R3=10kΩ) |
| **RX Node** | Pi Pin 10 (`GPIO 15 RXD`) | Wire |

---

## 4. Enable the Hardware UART on Raspberry Pi 2B

On a **Raspberry Pi 2 Model B**, there is no built-in Bluetooth, so the full hardware PL011 UART (`/dev/ttyAMA0`, aliased as `/dev/serial0`) is connected straight to Pins 8 and 10. You only need to disable the Linux login console on the serial port while keeping the serial hardware enabled:

1. Run `sudo raspi-config`:
   - Go to **Interface Options → Serial Port**
   - *"Would you like a login shell to be accessible over serial?"* → **No**
   - *"Would you like the serial port hardware to be enabled?"* → **Yes**
   - Finish and **Reboot**.
2. Verify after reboot:
   ```bash
   ls -l /dev/serial0
   ```
   It should point to `ttyAMA0`.
3. Make sure your user is in the `dialout` group (so you don't need `sudo` every time):
   ```bash
   sudo usermod -aG dialout $USER
   ```
   (Log out and back in if you weren't already in `dialout`.)

*(No extra `pip` packages are required! `jeep_obd.py` uses Linux's built-in `termios2` ioctl natively in Python 3, though it also works seamlessly if `pyserial` is installed.)*

---

## 5. Desk Self-Test (BEFORE Plugging Into the Jeep!)

Test your breadboard right on your desk **while completely disconnected from the Jeep**:

- **Option 1 (Best — tests the full 12V circuit with a 12V wall adapter or 12V battery):**
  1. Connect the 12V supply `+` to the top of `R_K`, and 12V supply `-` to the breadboard `GND` rail.
  2. If you have a multimeter, measure the **RX Node** (before connecting Pi Pin 10) relative to GND: it should read **~2.1V–2.2V** (safely under 3.3V!).
  3. Connect Pi Pin 10 and run:
     ```bash
     python3 jeep_obd.py --selftest
     ```
- **Option 2 (No 12V supply on desk — 3.3V-only transistor test):**
  1. Make sure NO 12V source is connected!
  2. Temporarily connect the top of `R_K` to the Pi's **3.3V rail**, and temporarily bypass `R3`/`R4` by jumpering **K-Line Node** directly to **Pi Pin 10**.
  3. Run `python3 jeep_obd.py --selftest`.
  4. **IMPORTANT:** Before going to the Jeep, remove the temporary bypass wire and restore `R3`/`R4` and move `R_K` back to the Jeep OBD Pin 16 wire!

Because K-Line is single-wire half-duplex, every test byte sent out of Pin 8 loops through `Q1 → Q2 → K-Line → RX → Pin 10` and echoes right back. If `--selftest` prints **PASS**, your breadboard circuit and Pi UART are ready for the Jeep!

---

## 6. Connecting to the 1998 Jeep Cherokee & Collecting Data

1. With the Jeep key **OFF**, connect the 3 OBD-II wires (`GND` Pin 4/5, `K-Line` Pin 7, `+12V` Pin 16) to your breadboard.
2. Turn the Jeep ignition key to **ON (Run)** (engine OFF first to read trouble codes, or start the engine for live running data!).
3. Run a full diagnostic snapshot + 30-second live capture:
   ```bash
   python3 jeep_obd.py --snapshot --duration 30
   ```
   Or watch live sensors continuously:
   ```bash
   python3 jeep_obd.py --live
   ```
4. This writes:
   - `jeep_report.txt` — Human-readable trouble codes (stored & pending) + live sensor snapshot (**paste this directly into our chat for diagnosis!**)
   - `jeep_live_log.csv` — Timestamped live sensor log for catching intermittent issues (misfires, stalls, overheating, O2 sensor dropouts, fuel trim swings).

### Troubleshooting If Init Fails
- Run with verbose hex trace:
  ```bash
  python3 jeep_obd.py --snapshot --debug
  ```
- Verify the ignition key is in **ON** (dash lights on) — the '98 XJ PCM sleeps when the key is OFF.
- Check that OBD Pin 16 actually has +12V (blown cigarette-lighter / diagnostic fuse is common on XJs).
- Paste the `--debug` output back into our chat and we'll pinpoint the exact step immediately.
