# Step-by-Step Breadboard Walkthrough — Raspberry Pi Pico / Pico 2

Because you have a **Raspberry Pi Pico** (20 pins along each edge), it plugs **straight into the breadboard** across the middle groove! You only need **Male-to-Male** jumper wires—no Female-to-Male wires, no ELM327, and no extra adapter chips.

Fits on **both** standard breadboard sizes (400-point 30-row and 830-point 63-row).

---

## ⚠️ 2 Safety Rules (Read First)

1. **Unplug the USB cable** from the Pico while wiring the breadboard.
2. **NEVER plug Jeep wires directly into Pico pins** — the Pico is 3.3V max, while the Jeep is 12V–14.4V. Our breadboard circuit sits in between and keeps the Pico 100% safe.
3. **Leave the Elegoo Power MB V2 off the breadboard** — the Pico gets power from your laptop/PC USB cable!

---

## Step 0: Gather These Exact Parts From Your Elegoo Kit

1. **Raspberry Pi Pico / Pico 2** + USB cable to your computer
2. **1 × Breadboard**
3. **2 × `PN2222` transistors** *(tiny black D-shaped head with 3 legs and `PN2222` on the flat side)*
4. **6 × Resistors** *(check the label on the paper strip; resistors have no direction)*:
   - **3 × `1K`** (`1 kΩ`)
   - **1 × `5.1K`** (`5.1 kΩ`)
   - **1 × `10K`** (`10 kΩ`)
   - **1 × `2K`** (`2 kΩ`)
5. **12 × Male-to-Male jumper wires** (9 for the breadboard, 3 later for the Jeep OBD-II port)

---

## Quick 15-Second Breadboard Lesson

Place the breadboard vertically with **Row 1 at the top**, **Column `a` on the left**, and **Column `j` on the right**:
- **Left Blue `-` rail** = connected top-to-bottom → we use this for **Ground (GND)**.
- **Left Red `+` rail** = connected top-to-bottom → we use this for **3.3V** (from the Pico).
- **Numbered rows:** `a–b–c–d–e` connect horizontally, and `f–g–h–i–j` connect horizontally. They do **NOT** connect across the middle groove, and different row numbers don't touch.

---

## Step 1: Plug the Raspberry Pi Pico Into the Breadboard (Rows 1–20)

1. Turn the Pico so the **USB port is at the TOP (Row 1)** and the green board/chips face UP.
2. Straddle the middle groove:
   - Push the **left 20 pins** into **Column `c`, Rows 1 through 20**.
   - Push the **right 20 pins** into **Column `h`, Rows 1 through 20**.
   - *(Check: you should have 2 open columns `a, b` to the left of the Pico and 2 open columns `i, j` to the right of the Pico.)*

With the Pico seated in Rows 1–20, the 4 Pico pins we use are right here:
- **Row 1 left (`1a` / `1b`)** = `GP0` (TX — sends data to Jeep)
- **Row 2 left (`2a` / `2b`)** = `GP1` (RX — receives data from Jeep)
- **Row 3 left (`3a` / `3b`)** = `GND` (Ground)
- **Row 5 right (`5i` / `5j`)** = `3V3_OUT` (3.3V power out — 5th pin down on the right edge)

---

## Step 2: Plug In the 2 Transistors (`PN2222`)

**Direction matters here!** Turn **both** transistors so the **FLAT side faces LEFT** (toward Column `a` / the blue & red rails) and the rounded side faces the middle groove:

1. **Transistor #1 (`Q1`):** legs into **`22e`**, **`23e`**, **`24e`**
   - `22e` = Emitter (E), `23e` = Base (B), `24e` = Collector (C)
2. **Transistor #2 (`Q2`):** legs into **`26e`**, **`27e`**, **`28e`**
   - `26e` = Emitter (E), `27e` = Base (B), `28e` = Collector (C)

*(Notice Row 25 is left empty between them so it's easy to see!)*

---

## Step 3: Plug In the 6 Resistors

1. **`5.1K` (`R1`):** **`21c`** to **`23c`**
2. **`1K` #1 (`R2`):** **`24b`** to any hole on the **Left Red `+` rail**
3. **`1K` #2 (`R_K` part 1):** **`24g`** to **`28g`** *(right side of groove!)*
4. **`1K` #3 (`R_K` part 2):** **`24h`** to **`28h`** *(right next to #2 — together they make 500 Ω)*
5. **`10K` (`R3`):** **`28i`** to **`30i`** *(right side of groove!)*
6. **`2K` (`R4`):** **`30b`** to any hole on the **Left Blue `-` rail**

---

## Step 4: Plug In the 9 Breadboard Jumper Wires (Male-to-Male)

1. **Pico Ground:** **`3a`** → **Left Blue `-` rail**
2. **Pico 3.3V:** **`5j`** → **Left Red `+` rail** *(loop cleanly around the top of the Pico)*
3. **Pico TX:** **`1a`** → **`21a`**
4. **Pico RX:** **`2a`** → **`30a`**
5. **Q1 Ground:** **`22a`** → **Left Blue `-` rail**
6. **Q1 to Q2:** **`24d`** → **`27d`**
7. **Q2 Ground:** **`26a`** → **Left Blue `-` rail**
8. **K-Line bridge across groove:** **`28d`** → **`28f`**
9. **RX bridge across groove:** **`30f`** → **`30e`**

---

## Visual Check Map (Rows 21–30, Right Below the Pico)

```text
  -  +    a   b   c   d   e   |   f   g   h   i   j
(GND 3.3)                     |
          *       [           |                        Row 21: Wire 1a->21a; R1(5.1K) 21c-23c
  o-------+               E   |                        Row 22: Wire 22a->Blue(-); Q1(E) 22e
  |  |            ]       B   |  <-- Q1 flat faces L   Row 23: R1(5.1K) 23c;      Q1(B) 23e
  |  o--------+       o   C   |       [   [       *    Row 24: R2(1K) 24b->Red(+); 24d->27d; R_K(1K,1K) 24g,24h; Jeep Pin 16 (+12V) -> 24j
  |  |                |       |       |   |            Row 25: (empty gap)
  o-------+           |   E   |       |   |            Row 26: Wire 26a->Blue(-); Q2(E) 26e
  |  |                o   B   |       |   |  <-- Q2 flat faces L   Row 27: Wire 24d->27d; Q2(B) 27e
  |  |                o===C===|===o   ]   ]   [   *    Row 28: 28d->28f; R_K 28g,28h; R3(10K) 28i; Jeep Pin 7 (K-Line) -> 28j
  |  |                        |               |        Row 29: (empty gap)
  o---+---*           o=======|===o           ]        Row 30: Wire 2a->30a; R4(2K) 30b->Blue(-); 30e->30f; R3(10K) 30i
```

---

## Step 5: Load MicroPython & `pico_jeep_obd.py` Onto the Pico

1. Install **Thonny** (free beginner-friendly Python editor for Raspberry Pi Pico) on your computer:
   - Linux: `sudo apt install thonny` (or `pip install thonny`)
   - Windows/Mac: download from `thonny.org`
2. If your Pico doesn't have MicroPython installed yet:
   - Hold down the white **BOOTSEL** button on the Pico while plugging the USB cable into your computer, then release BOOTSEL.
   - In Thonny, click the bottom-right interpreter menu → **Configure interpreter → MicroPython (Raspberry Pi Pico)** → click **Install or update MicroPython**, select your exact model (**Raspberry Pi Pico** or **Raspberry Pi Pico 2**), and click **Install**.
3. Open `pico_jeep_obd.py` in Thonny and click the green **Run** button (or save it to the Pico as `main.py`).

---

## Step 6: Safe Desk Self-Test (BEFORE Walking Out to the Jeep!)

With **NO Jeep wires connected**:

1. Temporarily pull the **`2K`** resistor (`30b` → Left Blue `-`) **out** of the breadboard and set it next to you.
2. Add **1 temporary jumper wire** from the **Left Red `+` rail (3.3V)** to **`24j`**.
3. Run `pico_jeep_obd.py` in Thonny and choose **`1` (Desk Self-Test)**.
4. If it prints **`[PASS]`**, your breadboard circuit and Pico are 100% wired right!
5. **CRITICAL — Undo the 2 temporary changes BEFORE going to the Jeep:**
   - [ ] **REMOVE** the temporary wire from `Left Red +` to `24j`!
   - [ ] **PLUG BACK IN** the **`2K` resistor** from **`30b`** to the **Left Blue `-` rail**! *(This resistor protects your Pico from the Jeep's 14.4V!)*

---

## Step 7: Plug Into Your 1998 Jeep Cherokee

Look straight into the OBD-II port under the driver's side dash (wider side on top):

```text
       ______________________________________
      /  1    2    3   [4]  [5]   6   [7]   8 \
     /   9   10   11   12   13   14   15  [16] \
     --------------------------------------------
```

With the Jeep **key OFF** (wrap a little electrical tape around the wire tips so they can't touch each other inside the plug):

1. **Jeep Pin 5 (or Pin 4) — Ground** → any hole on the **Left Blue `-` rail**
2. **Jeep Pin 7 — K-Line** → **`28j`**
3. **Jeep Pin 16 — +12V** → **`24j`**

Turn the Jeep key **ON** (or start the engine for live running data), plug the Pico's USB cable into your laptop, run `pico_jeep_obd.py`, choose **`2` (Jeep Diagnostic Snapshot)**, and copy-paste the printed report right back into our chat!
