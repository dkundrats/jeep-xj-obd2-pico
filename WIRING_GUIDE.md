# 1998 Jeep Cherokee (XJ) ISO 9141-2 K-Line Circuit Schematic & Wiring Reference

A **1998 Jeep Cherokee (XJ)** communicates engine and transmission OBD-II diagnostics over **ISO 9141-2** (a single-wire, 12V, half-duplex serial line at **10,400 baud** on OBD-II **Pin 7 / K-Line**).

Because it is plain slow serial (not CAN bus), you **do not** need an ELM327, MCP2515, or L9637D transceiver chip. You can build a safe **3.3V ↔ 12V non-inverting interface** right on a breadboard using **2 common NPN transistors and 6 resistors**.

For hole-by-hole breadboard placement on a Raspberry Pi Pico, see [BREADBOARD_WALKTHROUGH.md](BREADBOARD_WALKTHROUGH.md).

---

## ⚠️ CRITICAL SAFETY RULES (READ FIRST)

1. **NEVER connect OBD-II Pin 7 (K-Line) or Pin 16 (+12V) directly to any Pico GPIO pin.**
   - RP2040 GPIOs are strictly **3.3V max**. The Jeep's K-Line idles at **12V–14.4V** (up to 14.4V with the engine running) and will permanently destroy the Pico if wired directly.
2. **Power the Pico via USB from your laptop/host.** Do **not** power the Pico from OBD-II Pin 16.
3. **Never short OBD-II Pin 16 (+12V) to Pin 4/5 (GND).** Wrap bare jumper tips in electrical tape if inserting wires directly into the OBD-II connector so they cannot touch.
4. **Run Desk Self-Test (Menu Option `1`) first** before plugging into the Jeep, and make sure the `2kΩ` voltage-divider resistor (`R4`) is back in place before connecting 12V.

---

## 1. Parts Needed (Standard Starter-Kit Parts)

- **Raspberry Pi Pico (RP2040)** + USB data cable
- **Breadboard + Male-to-Male jumper wires**
- **2 × NPN transistors** — virtually any common small-signal NPN works:
  - `PN2222` *(included in Elegoo starter kits)*, `2N2222`, `2N3904`, `BC547`, `BC337`, `S8050`, or `C1815`
  - *Check the pinout of your exact transistor!* For **`PN2222`** (and `2N2222`/`2N3904`), hold the **flat face toward you** with legs pointing down: **Left = Emitter (E), Middle = Base (B), Right = Collector (C)**. (`BC547` is reversed: C-B-E.)
- **6 Resistors (¼W standard kit resistors):**
  - **`R_K` (K-Line 12V Pull-Up):** Two **`1 kΩ`** resistors in parallel (= `500 Ω`, safely rated for 0.5W) — *or* one `510 Ω` / `470 Ω` (½W) — *or* a single `1 kΩ` (¼W).
  - **`R1` (Q1 Base):** **`5.1 kΩ`** or `4.7 kΩ` *(anything from `2 kΩ` to `10 kΩ` works)*
  - **`R2` (Q1 Collector / Q2 Base):** **`1 kΩ`** (or `2 kΩ`)
  - **`R3` + `R4` (RX Voltage Divider, 12V–14.4V → safe 2.0V–2.4V for Pico):**
    - **Elegoo kit values:** `R3 = 10 kΩ`, `R4 = 2 kΩ` *(1/6 ratio: 12.6V → 2.1V, 14.4V → 2.4V, safe up to 19.8V)*
    - **Alternatives:** `R3 = 47 kΩ, R4 = 10 kΩ` or `R3 = 10 kΩ, R4 = 2.2 kΩ`

> **Note on MB102 / Elegoo Power MB V2:** Do **not** use a breadboard power supply module in the Jeep. Its AMS1117 linear regulators max out around ~15V (risky with alternator spikes). Power the Pico over USB instead.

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

### Raspberry Pi Pico Pins Used (Only 4 Pins)

| Physical Pin | Pico Name | Role in This Circuit |
| :--- | :--- | :--- |
| **Pin 1** | **GP0 (`UART0 TX`)** | 5-baud wakeup bit-bang & 10,400-baud TX to `R1` / `Q1` base |
| **Pin 2** | **GP1 (`UART0 RX`)** | 10,400-baud RX from `R3`/`R4` voltage divider |
| **Pin 3** | **GND** | Common ground (connects to breadboard GND rail & Jeep Pin 4/5) |
| **Pin 36** | **3V3 (OUT)** | Pull-up power for `Q1`/`Q2` driver (NEVER use 5V!) |

---

## 3. Circuit Schematic (Non-Inverting 3.3V ↔ 12V)

This circuit is **non-inverting**, matching the RP2040's hardware `UART0` directly:
- **TX (`GP0` → Jeep Pin 7):** Two cascaded NPN transistors (`Q1` inverts, `Q2` inverts back). When `GP0` idles HIGH (3.3V), `Q1` is ON → `Q2` is OFF → K-Line idles HIGH (12V). When `GP0` pulls LOW (0V), `Q1` turns OFF → `R2` turns `Q2` ON → K-Line pulls LOW (0V).
- **RX (Jeep Pin 7 → `GP1`):** A resistor divider (`R3` / `R4`) steps 0V–14.4V safely down to 0V–2.4V (non-inverting).

```text
                                                      +12V (Jeep OBD Pin 16)
                                                        |
                                                      [R_K]  (Two 1kΩ in parallel = 500Ω,
                                                        |     or one 1kΩ resistor)
        Pico Pin 36 (+3.3V)                             |
               |                                        +-----------> Jeep OBD Pin 7 (K-LINE)
             [R2] (1 kΩ)                                |         |
               |                                        |        [R3] (10 kΩ)
               +-------------------+                    |         |
               |                   |                    |         +-------> Pico Pin 2 (GP1 / RX)
               C (Collector)       |                    C (Coll)  |
  Pico Pin 1   |                   B (Base)             |        [R4] (2 kΩ)
   (GP0 TX) --[R1]-- B (Q1 NPN)    +---- Q2 (NPN) ------+         |
            (5.1kΩ)  |                                  |         |
               E (Emitter)                              E (Emit)  |
               |                                        |         |
              GND                                      GND       GND
               |________________________________________|_________|
                                         |
                        Common GND Rail <+---> Pico Pin 3 (GND)
                                         +---> Jeep OBD Pin 4 or 5 (GND)
```

### Pin-by-Pin Wiring Summary

| From | To | Component / Wire |
| :--- | :--- | :--- |
| Pico Pin 3 (`GND`) | Breadboard `GND` rail | Wire |
| Jeep OBD Pin 4 or 5 (`GND`) | Breadboard `GND` rail | Wire |
| Pico Pin 36 (`3V3 OUT`) | Breadboard `3.3V` rail | Wire |
| Pico Pin 1 (`GP0 TX`) | `Q1` Base | `R1` (`5.1 kΩ`) |
| `Q1` Emitter | Breadboard `GND` rail | Wire |
| Breadboard `3.3V` rail | `Q1` Collector | `R2` (`1 kΩ`) |
| `Q1` Collector | `Q2` Base | Wire |
| `Q2` Emitter | Breadboard `GND` rail | Wire |
| `Q2` Collector | **K-Line Node** | Wire |
| Jeep OBD Pin 16 (`+12V`) | **K-Line Node** | `R_K` (two `1 kΩ` in parallel) |
| **K-Line Node** | Jeep OBD Pin 7 (`K-Line`) | Wire |
| **K-Line Node** | **RX Node** | `R3` (`10 kΩ`) |
| **RX Node** | Breadboard `GND` rail | `R4` (`2 kΩ`) |
| **RX Node** | Pico Pin 2 (`GP1 RX`) | Wire |

---

## 4. Troubleshooting If 5-Baud Init Fails

- Run Menu Option **`3`** (Raw Hex Debug) in the Pico console (`cargo run`) to inspect the raw handshake bytes (`0x55` sync, `KW1`/`KW2`, `~KW2` echo, `0xCC` ack).
- Verify the ignition key is in **ON (Run)** (dash lights illuminated)—the '98 XJ PCM sleeps when the key is OFF.
- Check that OBD Pin 16 has +12V (a blown cigarette-lighter / diagnostic fuse is common on XJs).
- Confirm the Desk Self-Test (Option **`1`**) passes, and that the temporary 3.3V jumper was removed and `R4` (`2kΩ`) was reinserted before connecting to the Jeep.
