"""
1998 Jeep Cherokee (XJ) ISO 9141-2 OBD-II Live Data Reader
For Raspberry Pi Pico / Pico 2 (MicroPython) + Discrete Breadboard Circuit

Pin connections (Pico plugged into breadboard Rows 1-20, USB at top):
  - GP0 (Pin 1, Row 1 left)  -> TX to breadboard (through 5.1K to Q1 Base)
  - GP1 (Pin 2, Row 2 left)  -> RX from breadboard (10K / 2K voltage divider)
  - GND (Pin 3, Row 3 left)  -> Breadboard Left Blue (-) rail
  - 3V3 (Pin 36, Row 5 right)-> Breadboard Left Red (+) rail

Run this script in Thonny (or save as main.py on the Pico) and use the menu:
  1 = Safe 3.3V Desk Self-Test (BEFORE connecting to Jeep)
  2 = 1998 Jeep Cherokee Diagnostic Snapshot + Live Data
  3 = Jeep Diagnostic Snapshot with Raw Hex Debug Output
"""

from machine import Pin, UART
import time

TX_PIN_NUM = 0  # GP0 (Physical Pin 1)
RX_PIN_NUM = 1  # GP1 (Physical Pin 2)

# Common 1998 Jeep Cherokee XJ / Chrysler JTEC Trouble Codes
JEEP_XJ_DTCS = {
    "P0107": "MAP Sensor Voltage Too Low",
    "P0108": "MAP Sensor Voltage Too High",
    "P0112": "Intake Air Temp (IAT) Sensor Voltage Low",
    "P0113": "Intake Air Temp (IAT) Sensor Voltage High",
    "P0117": "Engine Coolant Temp (ECT) Sensor Voltage Low",
    "P0118": "Engine Coolant Temp (ECT) Sensor Voltage High",
    "P0121": "TPS Voltage Does Not Agree With MAP",
    "P0122": "Throttle Position Sensor (TPS) Voltage Low",
    "P0123": "Throttle Position Sensor (TPS) Voltage High",
    "P0125": "Insufficient Coolant Temp for Closed Loop",
    "P0131": "O2 Sensor 1/1 (Upstream) Shorted to Ground",
    "P0132": "O2 Sensor 1/1 (Upstream) Shorted to Voltage",
    "P0133": "O2 Sensor 1/1 (Upstream) Slow Response",
    "P0134": "O2 Sensor 1/1 (Upstream) No Activity",
    "P0135": "O2 Sensor 1/1 (Upstream) Heater Failure",
    "P0137": "O2 Sensor 1/2 (Downstream) Shorted to Ground",
    "P0138": "O2 Sensor 1/2 (Downstream) Shorted to Voltage",
    "P0140": "O2 Sensor 1/2 (Downstream) No Activity",
    "P0141": "O2 Sensor 1/2 (Downstream) Heater Failure",
    "P0171": "Fuel System 1/1 Lean",
    "P0172": "Fuel System 1/1 Rich",
    "P0201": "Injector #1 Control Circuit",
    "P0202": "Injector #2 Control Circuit",
    "P0203": "Injector #3 Control Circuit",
    "P0204": "Injector #4 Control Circuit",
    "P0205": "Injector #5 Control Circuit",
    "P0206": "Injector #6 Control Circuit",
    "P0300": "Multiple Cylinder Misfire Detected",
    "P0301": "Cylinder #1 Misfire Detected",
    "P0302": "Cylinder #2 Misfire Detected",
    "P0303": "Cylinder #3 Misfire Detected",
    "P0304": "Cylinder #4 Misfire Detected",
    "P0305": "Cylinder #5 Misfire Detected",
    "P0306": "Cylinder #6 Misfire Detected",
    "P0320": "No Crank Reference Signal at PCM (CKP Sensor)",
    "P0340": "No Cam Signal at PCM (CMP / Distributor Pickup)",
    "P0351": "Ignition Coil #1 Primary Circuit",
    "P0420": "Catalyst Efficiency Below Threshold",
    "P0441": "EVAP Purge Flow Monitor Failure",
    "P0442": "EVAP Small Leak Detected",
    "P0443": "EVAP Purge Solenoid Circuit",
    "P0455": "EVAP Large Leak Detected",
    "P0500": "No Vehicle Speed Sensor (VSS) Signal",
    "P0505": "Idle Air Control (IAC) Motor Circuits",
    "P0700": "Transmission Control System (TCM Requested MIL)",
    "P0705": "Transmission Range Sensor (NSS) Circuit",
    "P0715": "Input Speed Sensor Circuit",
    "P0720": "Output Speed Sensor Circuit",
    "P0740": "Torque Converter Clutch (TCC) Out of Range",
    "P0751": "Overdrive / Shift Solenoid A Performance",
    "P0753": "Transmission 3-4 / Shift Solenoid Circuit",
    "P1281": "Engine Is Cold Too Long (Thermostat / ECT)",
    "P1282": "Fuel Pump Relay Control Circuit",
    "P1294": "Target Idle Not Reached (Vacuum Leak / IAC)",
    "P1296": "No 5 Volts to MAP Sensor",
    "P1297": "No Change in MAP From Start to Run",
    "P1388": "Auto Shutdown (ASD) Relay Control Circuit",
    "P1389": "No ASD Relay Output Voltage at PCM",
    "P1391": "Intermittent Loss of CMP or CKP Signal (Classic XJ!)",
    "P1489": "High Speed Fan Control Relay Circuit",
    "P1490": "Low Speed Fan Control Relay Circuit",
    "P1491": "Radiator Fan Control Relay Circuit",
    "P1494": "Leak Detection Pump (LDP) Switch / Fault",
    "P1495": "Leak Detection Pump (LDP) Solenoid Circuit",
    "P1496": "5-Volt Supply Output Too Low (Shorted Sensor)",
    "P1594": "Charging System Voltage Too High",
    "P1682": "Charging System Voltage Too Low",
    "P1694": "No CCD Bus Messages Received From PCM",
    "P1698": "No CCD Bus Messages Received From TCM",
}

DTC_PREFIX = ("P", "C", "B", "U")

LIVE_PIDS_PRIORITY = (
    0x03,  # Fuel System Status
    0x0C,  # Engine RPM
    0x05,  # Coolant Temp (ECT)
    0x0B,  # Intake Manifold Pressure (MAP)
    0x11,  # Throttle Position (TPS)
    0x06,  # Short Term Fuel Trim B1
    0x07,  # Long Term Fuel Trim B1
    0x14,  # Upstream O2 Sensor B1S1
    0x15,  # Downstream O2 Sensor B1S2
    0x0E,  # Timing Advance
    0x0F,  # Intake Air Temp (IAT)
    0x04,  # Calculated Engine Load
    0x0D,  # Vehicle Speed
    0x42,  # Control Module Voltage (if supported)
)


def hex_str(data):
    if not data:
        return "(none)"
    return " ".join("{:02X}".format(b) for b in data)


class PicoKLine:
    """ISO 9141-2 K-Line driver for Raspberry Pi Pico / Pico 2."""

    def __init__(self, debug=False):
        self.debug = debug
        self.uart = None
        self.key_bytes = (0, 0)

    def _log(self, msg):
        if self.debug:
            print("[DEBUG]", msg)

    def open_uart(self):
        self.uart = UART(
            0,
            baudrate=10400,
            bits=8,
            parity=None,
            stop=1,
            tx=Pin(TX_PIN_NUM),
            rx=Pin(RX_PIN_NUM),
        )
        self.flush_rx()

    def flush_rx(self):
        if self.uart is None:
            return
        while self.uart.any():
            self.uart.read()

    def read_exact(self, count, timeout_ms):
        out = bytearray()
        deadline = time.ticks_add(time.ticks_ms(), timeout_ms)
        while len(out) < count and time.ticks_diff(deadline, time.ticks_ms()) > 0:
            if self.uart.any():
                chunk = self.uart.read(count - len(out))
                if chunk:
                    out.extend(chunk)
            else:
                time.sleep_ms(1)
        return bytes(out)

    def read_frame_chunk(self, first_timeout_ms=350, inter_byte_ms=30):
        out = bytearray()
        deadline = time.ticks_add(time.ticks_ms(), first_timeout_ms)
        # Wait for first byte
        while time.ticks_diff(deadline, time.ticks_ms()) > 0:
            if self.uart.any():
                chunk = self.uart.read()
                if chunk:
                    out.extend(chunk)
                    break
            time.sleep_ms(1)
        if not out:
            return b""

        # Read until inter_byte_ms of silence
        last_rx = time.ticks_ms()
        while time.ticks_diff(time.ticks_ms(), last_rx) < inter_byte_ms:
            if self.uart.any():
                chunk = self.uart.read()
                if chunk:
                    out.extend(chunk)
                    last_rx = time.ticks_ms()
            else:
                time.sleep_ms(1)
        return bytes(out)

    def send_5baud_0x33(self):
        """Bit-bang 0x33 at exactly 5 baud (200 ms per bit, 8N1, LSB first) on GP0."""
        if self.uart is not None:
            try:
                self.uart.deinit()
            except Exception:
                pass
            self.uart = None

        tx = Pin(TX_PIN_NUM, Pin.OUT, value=1)
        # W5: keep bus idle HIGH before init
        time.sleep_ms(350)

        # 0x33 = 00110011 -> Start(0), 1, 1, 0, 0, 1, 1, 0, 0, Stop(1)
        bits = (0, 1, 1, 0, 0, 1, 1, 0, 0, 1)
        t = time.ticks_ms()
        for b in bits:
            tx.value(b)
            t = time.ticks_add(t, 200)
            while time.ticks_diff(t, time.ticks_ms()) > 0:
                time.sleep_ms(1)
        tx.value(1)

    def init_5baud(self, retries=3):
        """Perform ISO 9141-2 slow initialization handshake with the 1998 Jeep PCM."""
        for attempt in range(1, retries + 1):
            print("Initializing ISO 9141-2 (5-baud wakeup 0x33, attempt {}/{})...".format(attempt, retries))
            self.send_5baud_0x33()

            # Immediately switch GP0/GP1 to 10,400 baud hardware UART
            self.open_uart()
            time.sleep_ms(5)
            self.flush_rx()

            # Wait for sync byte 0x55 (W1 = 60..300 ms; skip stray 0x00)
            sync_ok = False
            deadline = time.ticks_add(time.ticks_ms(), 600)
            while time.ticks_diff(deadline, time.ticks_ms()) > 0:
                rem = time.ticks_diff(deadline, time.ticks_ms())
                b = self.read_exact(1, max(10, rem))
                if not b:
                    break
                self._log("Init RX byte: 0x{:02X}".format(b[0]))
                if b[0] == 0x55:
                    sync_ok = True
                    break

            if not sync_ok:
                print("  No 0x55 sync byte from PCM (check ignition key ON & wiring).")
                if attempt < retries:
                    time.sleep_ms(2500)
                continue

            kw = self.read_exact(2, 150)
            if len(kw) < 2:
                print("  Got 0x55 sync, but incomplete key bytes:", hex_str(kw))
                if attempt < retries:
                    time.sleep_ms(2500)
                continue

            kw1, kw2 = kw[0], kw[1]
            self.key_bytes = (kw1, kw2)
            self._log("Sync 0x55, KW1=0x{:02X}, KW2=0x{:02X}".format(kw1, kw2))

            # W4: wait 30 ms, send inverted KW2
            time.sleep_ms(30)
            inv_kw2 = (~kw2) & 0xFF
            self._log("TX ~KW2 = 0x{:02X}".format(inv_kw2))
            self.uart.write(bytes([inv_kw2]))

            # Consume half-duplex local echo
            echo = self.read_exact(1, 50)
            self._log("Echo ~KW2: " + hex_str(echo))

            # Expect ~0x33 == 0xCC from Jeep PCM
            ack = self.read_exact(1, 200)
            self._log("ECU ack: " + hex_str(ack))
            if ack and ack[0] == 0xCC:
                print("  Connected to 1998 Jeep PCM! (Key Bytes: 0x{:02X} 0x{:02X})".format(kw1, kw2))
                time.sleep_ms(60)  # P3 delay
                return True

            print("  Handshake incomplete (expected 0xCC, got {}).".format(hex_str(ack)))
            if attempt < retries:
                time.sleep_ms(2500)
        return False

    def request(self, payload):
        """Send an ISO 9141-2 OBD-II request and return all valid ECU response frames."""
        frame = [0x68, 0x6A, 0xF1] + list(payload)
        frame.append(sum(frame) & 0xFF)
        raw_req = bytes(frame)
        self._log("TX: " + hex_str(raw_req))

        self.flush_rx()

        # Transmit byte-by-byte with 5 ms P4 spacing (required by Chrysler JTEC PCMs)
        for idx, b in enumerate(raw_req):
            self.uart.write(bytes([b]))
            echo = self.read_exact(1, 30)
            if not echo or echo[0] != b:
                self._log("  Echo mismatch at {}: sent 0x{:02X}, got {}".format(idx, b, hex_str(echo)))
            if idx < len(raw_req) - 1:
                time.sleep_ms(5)

        responses = []
        while True:
            chunk = self.read_frame_chunk(
                first_timeout_ms=350 if not responses else 120,
                inter_byte_ms=30,
            )
            if not chunk:
                break
            self._log("RX raw: " + hex_str(chunk))
            responses.extend(extract_valid_frames(chunk))

        time.sleep_ms(60)  # P3 inter-message delay
        return responses


def extract_valid_frames(raw):
    """Extract one or more checksum-validated ISO 9141-2 frames from a byte chunk."""
    frames = []
    i = 0
    n = len(raw)
    while i + 5 <= n:
        if raw[i] == 0x48 and raw[i + 1] == 0x6B:
            found = False
            for end in range(i + 5, n + 1):
                cand = raw[i:end]
                if (sum(cand[:-1]) & 0xFF) == cand[-1]:
                    if end == n or (end + 2 <= n and raw[end] == 0x48 and raw[end + 1] == 0x6B):
                        frames.append(cand)
                        i = end
                        found = True
                        break
            if found:
                continue
        i += 1
    return frames


def decode_dtcs(frames, expected_mode):
    codes = []
    for f in frames:
        if len(f) < 6 or f[3] != expected_mode:
            continue
        data = f[4:-1]
        for idx in range(0, len(data) - 1, 2):
            b1, b2 = data[idx], data[idx + 1]
            if b1 == 0 and b2 == 0:
                continue
            prefix = DTC_PREFIX[(b1 >> 6) & 0x03]
            d1 = (b1 >> 4) & 0x03
            d2 = b1 & 0x0F
            d3 = (b2 >> 4) & 0x0F
            d4 = b2 & 0x0F
            code = "{}{}{:X}{:X}{:X}".format(prefix, d1, d2, d3, d4)
            if code not in codes:
                codes.append(code)
    return codes


def decode_fuel_status(val):
    names = {
        0x01: "Open Loop (Cold)",
        0x02: "Closed Loop (Using O2 Sensor)",
        0x04: "Open Loop (Load / Decel Cut)",
        0x08: "Open Loop (System Failure)",
        0x10: "Closed Loop (O2 Feedback Fault)",
    }
    return names.get(val, "Unknown (0x{:02X})".format(val))


def decode_pid(pid, data):
    if not data:
        return None
    a = data[0]
    b = data[1] if len(data) > 1 else 0

    if pid == 0x01:
        mil = "ON" if (a & 0x80) else "OFF"
        return ("MIL / DTC Count", "MIL {} ({} stored DTCs)".format(mil, a & 0x7F), float(a & 0x7F))
    if pid == 0x03:
        return ("Fuel System Status", decode_fuel_status(a), float(a))
    if pid == 0x04:
        v = a * 100.0 / 255.0
        return ("Engine Load", "{:.1f} %".format(v), round(v, 1))
    if pid == 0x05:
        c = a - 40
        f = c * 9.0 / 5.0 + 32.0
        return ("Coolant Temp (ECT)", "{} C ({:.0f} F)".format(c, f), float(c))
    if pid == 0x06:
        v = (a - 128) * 100.0 / 128.0
        return ("Short Term Fuel Trim B1", "{:+.1f} %".format(v), round(v, 1))
    if pid == 0x07:
        v = (a - 128) * 100.0 / 128.0
        return ("Long Term Fuel Trim B1", "{:+.1f} %".format(v), round(v, 1))
    if pid == 0x0B:
        inhg = a * 0.2953
        return ("Intake Manifold (MAP)", "{} kPa ({:.1f} inHg)".format(a, inhg), float(a))
    if pid == 0x0C and len(data) >= 2:
        rpm = ((a * 256) + b) / 4.0
        return ("Engine RPM", "{:.0f} rpm".format(rpm), round(rpm, 1))
    if pid == 0x0D:
        mph = a * 0.621371
        return ("Vehicle Speed", "{} km/h ({:.1f} mph)".format(a, mph), float(a))
    if pid == 0x0E:
        deg = a / 2.0 - 64.0
        return ("Timing Advance", "{:+.1f} deg BTDC".format(deg), round(deg, 1))
    if pid == 0x0F:
        c = a - 40
        f = c * 9.0 / 5.0 + 32.0
        return ("Intake Air Temp (IAT)", "{} C ({:.0f} F)".format(c, f), float(c))
    if pid == 0x11:
        v = a * 100.0 / 255.0
        return ("Throttle Position (TPS)", "{:.1f} %".format(v), round(v, 1))
    if pid == 0x14 and len(data) >= 2:
        v = a / 200.0
        stft = "N/A" if b == 0xFF else "{:+.1f}%".format((b - 128) * 100.0 / 128.0)
        return ("O2 B1S1 (Upstream)", "{:.3f} V (STFT {})".format(v, stft), round(v, 3))
    if pid == 0x15 and len(data) >= 2:
        v = a / 200.0
        stft = "N/A" if b == 0xFF else "{:+.1f}%".format((b - 128) * 100.0 / 128.0)
        return ("O2 B1S2 (Downstream)", "{:.3f} V (STFT {})".format(v, stft), round(v, 3))
    if pid == 0x42 and len(data) >= 2:
        v = ((a * 256) + b) / 1000.0
        return ("PCM Battery Voltage", "{:.2f} V".format(v), round(v, 2))
    return ("PID 0x{:02X}".format(pid), hex_str(data), None)


def discover_supported_pids(kline):
    supported = []
    for base in (0x00, 0x20, 0x40):
        frames = kline.request([0x01, base])
        mask = 0
        for f in frames:
            if len(f) >= 10 and f[3] == 0x41 and f[4] == base:
                mask |= (f[5] << 24) | (f[6] << 16) | (f[7] << 8) | f[8]
        if mask == 0:
            break
        for bit in range(1, 33):
            if mask & (1 << (32 - bit)):
                supported.append(base + bit)
        if not (mask & 1):
            break
    return supported


def run_selftest():
    print("\n=== Raspberry Pi Pico + Breadboard Desk Self-Test ===")
    print("Make sure:")
    print("  1) NO Jeep wires are connected")
    print("  2) 2K resistor (30b -> Blue -) is temporarily pulled out")
    print("  3) Temporary wire connects Left Red (+) 3.3V -> 24j\n")

    kline = PicoKLine(debug=False)
    kline.open_uart()

    patterns = (b"\x55", b"\xAA", b"\x68\x6A\xF1\x01\x0C\xD0")
    all_ok = True
    for pat in patterns:
        kline.flush_rx()
        rx = bytearray()
        for b in pat:
            kline.uart.write(bytes([b]))
            rx.extend(kline.read_exact(1, 50))
            time.sleep_ms(5)
        ok = bytes(rx) == pat
        print("  TX: {:20s} -> RX: {:20s} [{}]".format(hex_str(pat), hex_str(rx), "OK" if ok else "MISMATCH"))
        if not ok:
            all_ok = False

    print()
    if all_ok:
        print("[PASS] Your breadboard wiring and Pico UART work perfectly!")
        print("\nIMPORTANT BEFORE GOING TO THE JEEP:")
        print("  1) REMOVE the temporary wire from Left Red (+) to 24j!")
        print("  2) PLUG BACK IN the 2K resistor from 30b to Left Blue (-)!")
    else:
        print("[FAIL] RX did not match TX. Check:")
        print("  - Both PN2222 transistors have FLAT side facing LEFT")
        print("  - Temporary wire is in Left Red (+) -> 24j, and 2K resistor is pulled out")
        print("  - Wires 1a->21a, 2a->30a, 3a->Blue(-), 5j->Red(+), 24d->27d, 28d->28f, 30f->30e")


def run_jeep_diagnostic(debug=False, num_samples=10):
    print("\n=== 1998 Jeep Cherokee (XJ) Diagnostic Reader ===")
    print("Make sure the 2K resistor is plugged into 30b -> Blue (-) and Jeep key is ON!\n")

    kline = PicoKLine(debug=debug)
    if not kline.init_5baud(retries=3):
        print("\nCould not connect to Jeep PCM.")
        print("Check: (1) Ignition key ON, (2) Jeep Pin 16 has +12V, (3) Desk Self-Test passed.")
        return

    mil_summary = "Unavailable"
    for f in kline.request([0x01, 0x01]):
        if len(f) >= 9 and f[3] == 0x41 and f[4] == 0x01:
            dec = decode_pid(0x01, f[5:-1])
            if dec:
                mil_summary = dec[1]
                break

    print("Reading Stored Trouble Codes (Mode 03)...")
    stored_dtcs = decode_dtcs(kline.request([0x03]), 0x43)
    print("  Stored DTCs:", ", ".join(stored_dtcs) if stored_dtcs else "None")

    print("Reading Pending Trouble Codes (Mode 07)...")
    pending_dtcs = decode_dtcs(kline.request([0x07]), 0x47)
    print("  Pending DTCs:", ", ".join(pending_dtcs) if pending_dtcs else "None")

    print("Discovering supported live sensors...")
    supported = discover_supported_pids(kline)
    poll_pids = [p for p in LIVE_PIDS_PRIORITY if p in supported]
    if not poll_pids:
        poll_pids = [0x03, 0x0C, 0x05, 0x0B, 0x11, 0x06, 0x07, 0x14, 0x15, 0x0E, 0x0F]

    latest = {}
    min_max = {}
    samples_taken = 0

    print("\nStreaming {} live samples (press Ctrl+C anytime to print summary)...\n".format(num_samples))
    try:
        for s in range(1, num_samples + 1):
            samples_taken = s
            got_any = False
            print("--- Sample #{} ---".format(s))
            for pid in poll_pids:
                for f in kline.request([0x01, pid]):
                    if len(f) >= 6 and f[3] == 0x41 and f[4] == pid:
                        dec = decode_pid(pid, f[5:-1])
                        if dec:
                            lbl, fmt, num = dec
                            latest[pid] = (lbl, fmt)
                            got_any = True
                            if num is not None:
                                if pid not in min_max:
                                    min_max[pid] = [num, num]
                                else:
                                    if num < min_max[pid][0]:
                                        min_max[pid][0] = num
                                    if num > min_max[pid][1]:
                                        min_max[pid][1] = num
                            print("  {:25s}: {}".format(lbl, fmt))
                            break
            if not got_any:
                print("  [WARN] Lost PCM reply, re-initializing...")
                kline.init_5baud(retries=2)
    except KeyboardInterrupt:
        print("\nStopped by user.")

    print("\n" + "=" * 68)
    print("1998 JEEP CHEROKEE (XJ) OBD-II DIAGNOSTIC REPORT (COPY/PASTE THIS)")
    print("Protocol : ISO 9141-2 (Key Bytes: 0x{:02X} 0x{:02X})".format(kline.key_bytes[0], kline.key_bytes[1]))
    print("MIL Info :", mil_summary)
    print("=" * 68)

    print("\n--- STORED TROUBLE CODES (Mode 03) ---")
    if stored_dtcs:
        for c in stored_dtcs:
            print("  {} : {}".format(c, JEEP_XJ_DTCS.get(c, "Standard OBD-II DTC")))
    else:
        print("  None")

    print("\n--- PENDING TROUBLE CODES (Mode 07) ---")
    if pending_dtcs:
        for c in pending_dtcs:
            print("  {} : {}".format(c, JEEP_XJ_DTCS.get(c, "Standard OBD-II DTC")))
    else:
        print("  None")

    print("\n--- LIVE SENSOR SNAPSHOT ({} samples) ---".format(samples_taken))
    for pid in poll_pids:
        if pid in latest:
            lbl, fmt = latest[pid]
            mm = ""
            if pid in min_max and pid != 0x03:
                mm = "  [min={}, max={}]".format(min_max[pid][0], min_max[pid][1])
            print("  {:25s}: {}{}".format(lbl, fmt, mm))

    print("\nSupported PIDs:", ", ".join("0x{:02X}".format(p) for p in supported))
    print("=" * 68)


def main():
    while True:
        print("\n===========================================")
        print(" 1998 Jeep Cherokee XJ — Pico OBD-II Tool")
        print("===========================================")
        print("  1) Desk Self-Test (BEFORE connecting Jeep)")
        print("  2) Read Jeep Codes + Live Data (10 samples)")
        print("  3) Read Jeep Codes + Live Data (Debug Hex)")
        print("  4) Continuous Live Stream (until Ctrl+C)")
        print("  q) Quit")
        choice = input("\nSelect option [1/2/3/4/q]: ").strip().lower()
        if choice == "1":
            run_selftest()
        elif choice == "2":
            run_jeep_diagnostic(debug=False, num_samples=10)
        elif choice == "3":
            run_jeep_diagnostic(debug=True, num_samples=5)
        elif choice == "4":
            run_jeep_diagnostic(debug=False, num_samples=999999)
        elif choice == "q":
            print("Bye!")
            break


if __name__ == "__main__":
    main()
