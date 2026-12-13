#!/usr/bin/env python3
"""
1998 Jeep Cherokee (XJ) ISO 9141-2 K-Line OBD-II Live Data & Diagnostic Reader
Designed for Raspberry Pi 2 Model B + discrete breadboard interface (NO ELM327 / NO transceiver IC).

Features:
  - Zero external Python dependencies (uses Linux termios2 ioctl for native 10,400 baud + TIOCSBRK 5-baud init)
  - Built-in breadboard self-test (--selftest) to verify wiring before plugging into the Jeep
  - Built-in simulated 1998 Jeep XJ PCM (--simulate) for offline testing
  - Reads Stored DTCs (Mode 03), Pending DTCs (Mode 07), and live sensor PIDs (Mode 01)
  - Writes a paste-ready diagnostic report (jeep_report.txt) and timestamped CSV (jeep_live_log.csv)

Usage:
  python3 jeep_obd.py --selftest
  python3 jeep_obd.py --simulate
  python3 jeep_obd.py --snapshot --duration 30
  python3 jeep_obd.py --live
  python3 jeep_obd.py --snapshot --debug
"""

import argparse
import csv
import datetime
import fcntl
import os
import select
import struct
import sys
import termios
import time
from typing import Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# Linux termios2 constants (identical across ARM32, ARM64, and x86_64)
# ---------------------------------------------------------------------------
TCGETS2 = 0x802C542A
TCSETS2 = 0x402C542B
TIOCSBRK = 0x5427
TIOCCBRK = 0x5428

BOTHER = 0o010000
CBAUD = 0o010017
IBSHIFT = 16
VMIN_IDX = 6
VTIME_IDX = 5


# ---------------------------------------------------------------------------
# Common 1998 Jeep Cherokee XJ / Chrysler JTEC DTC Descriptions
# ---------------------------------------------------------------------------
JEEP_XJ_DTCS: Dict[str, str] = {
    # Fuel & Air Metering
    "P0107": "MAP Sensor Voltage Too Low",
    "P0108": "MAP Sensor Voltage Too High",
    "P0112": "Intake Air Temp (IAT) Sensor Voltage Low",
    "P0113": "Intake Air Temp (IAT) Sensor Voltage High",
    "P0117": "Engine Coolant Temp (ECT) Sensor Voltage Low",
    "P0118": "Engine Coolant Temp (ECT) Sensor Voltage High",
    "P0121": "Throttle Position Sensor (TPS) Voltage Does Not Agree With MAP",
    "P0122": "Throttle Position Sensor (TPS) Voltage Low",
    "P0123": "Throttle Position Sensor (TPS) Voltage High",
    "P0125": "Insufficient Coolant Temp for Closed Loop Fuel Control",
    "P0131": "O2 Sensor 1/1 (Upstream) Shorted to Ground",
    "P0132": "O2 Sensor 1/1 (Upstream) Shorted to Voltage",
    "P0133": "O2 Sensor 1/1 (Upstream) Slow Response",
    "P0134": "O2 Sensor 1/1 (Upstream) Stays at Center / No Activity",
    "P0135": "O2 Sensor 1/1 (Upstream) Heater Failure",
    "P0137": "O2 Sensor 1/2 (Downstream) Shorted to Ground",
    "P0138": "O2 Sensor 1/2 (Downstream) Shorted to Voltage",
    "P0140": "O2 Sensor 1/2 (Downstream) No Activity",
    "P0141": "O2 Sensor 1/2 (Downstream) Heater Failure",
    "P0171": "Fuel System 1/1 Lean",
    "P0172": "Fuel System 1/1 Rich",
    # Injectors
    "P0201": "Injector #1 Control Circuit",
    "P0202": "Injector #2 Control Circuit",
    "P0203": "Injector #3 Control Circuit",
    "P0204": "Injector #4 Control Circuit",
    "P0205": "Injector #5 Control Circuit",
    "P0206": "Injector #6 Control Circuit",
    # Ignition / Misfire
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
    # Emissions / EVAP / Idle / Speed
    "P0420": "Catalyst Efficiency Below Threshold",
    "P0441": "EVAP Purge Flow Monitor Failure",
    "P0442": "EVAP Small Leak Detected",
    "P0443": "EVAP Purge Solenoid Circuit",
    "P0455": "EVAP Large Leak Detected",
    "P0500": "No Vehicle Speed Sensor (VSS) Signal",
    "P0505": "Idle Air Control (IAC) Motor Circuits",
    # Transmission & PCM
    "P0700": "Transmission Control System (TCM Requested MIL)",
    "P0705": "Transmission Range Sensor (NSS) Circuit",
    "P0715": "Input Speed Sensor Circuit",
    "P0720": "Output Speed Sensor Circuit",
    "P0740": "Torque Converter Clutch (TCC) Out of Range",
    "P0751": "Overdrive / Shift Solenoid A Performance",
    "P0753": "Transmission 3-4 / Shift Solenoid Circuit",
    # Chrysler / Jeep Specific (P1xxx)
    "P1281": "Engine Is Cold Too Long (Stuck Open Thermostat or Bad ECT)",
    "P1282": "Fuel Pump Relay Control Circuit",
    "P1294": "Target Idle Not Reached (Vacuum Leak or IAC Issue)",
    "P1296": "No 5 Volts to MAP Sensor",
    "P1297": "No Change in MAP From Start to Run",
    "P1388": "Auto Shutdown (ASD) Relay Control Circuit",
    "P1389": "No ASD Relay Output Voltage at PCM",
    "P1391": "Intermittent Loss of CMP or CKP Signal (Classic XJ Crank/Cam Sensor!)",
    "P1489": "High Speed Fan Control Relay Circuit",
    "P1490": "Low Speed Fan Control Relay Circuit",
    "P1491": "Radiator Fan Control Relay Circuit",
    "P1492": "Battery Temp Sensor Voltage Too High",
    "P1493": "Battery Temp Sensor Voltage Too Low",
    "P1494": "Leak Detection Pump (LDP) Switch or Mechanical Fault",
    "P1495": "Leak Detection Pump (LDP) Solenoid Circuit",
    "P1496": "5-Volt Supply Output Too Low (Sensor Shorted to Ground!)",
    "P1594": "Charging System Voltage Too High",
    "P1596": "Speed Control Switch Always High",
    "P1682": "Charging System Voltage Too Low",
    "P1694": "No CCD Bus Messages Received From PCM",
    "P1698": "No CCD Bus Messages Received From TCM",
}


# ---------------------------------------------------------------------------
# Serial Port Backend (Zero-Dependency Linux termios2 + Optional pyserial)
# ---------------------------------------------------------------------------
class KLinePort:
    """Raw Linux serial port configured to arbitrary baud (10,400) via termios2."""

    def __init__(self, device: str, baudrate: int = 10400, debug: bool = False):
        self.device = device
        self.baudrate = baudrate
        self.debug = debug
        self.fd: Optional[int] = None

    def open(self) -> None:
        self.fd = os.open(self.device, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        # Clear O_NONBLOCK after open; we use select() for timed reads
        flags = fcntl.fcntl(self.fd, fcntl.F_GETFL)
        fcntl.fcntl(self.fd, fcntl.F_SETFL, flags & ~os.O_NONBLOCK)
        self._configure_termios2(self.baudrate)
        self.set_break(False)
        self.flush()

    def _configure_termios2(self, baudrate: int) -> None:
        assert self.fd is not None
        buf = bytearray(44)
        fcntl.ioctl(self.fd, TCGETS2, buf, True)
        c_iflag, c_oflag, c_cflag, c_lflag, c_line, c_cc, c_ispeed, c_ospeed = struct.unpack(
            "=IIIIB19sII", buf
        )

        # Raw 8N1 mode
        c_iflag = 0
        c_oflag = 0
        c_lflag = 0
        c_cflag &= ~(
            termios.CSIZE
            | termios.PARENB
            | termios.CSTOPB
            | getattr(termios, "CRTSCTS", 0o20000000000)
            | CBAUD
            | (CBAUD << IBSHIFT)
        )
        c_cflag |= termios.CS8 | termios.CREAD | termios.CLOCAL | BOTHER | (BOTHER << IBSHIFT)

        cc_list = bytearray(c_cc)
        cc_list[VMIN_IDX] = 0
        cc_list[VTIME_IDX] = 0

        packed = struct.pack(
            "=IIIIB19sII",
            c_iflag,
            c_oflag,
            c_cflag,
            c_lflag,
            c_line,
            bytes(cc_list),
            baudrate,
            baudrate,
        )
        fcntl.ioctl(self.fd, TCSETS2, packed)

        # Read back and verify actual baud rate
        verify = bytearray(44)
        fcntl.ioctl(self.fd, TCGETS2, verify, True)
        _, _, _, _, _, _, actual_in, actual_out = struct.unpack("=IIIIB19sII", verify)
        if self.debug:
            print(
                f"[DEBUG] Opened {self.device}: requested {baudrate} baud, "
                f"kernel reports in={actual_in}, out={actual_out}"
            )

    def set_break(self, active: bool) -> None:
        """Drive TX LOW (active=True -> K-Line LOW) or idle HIGH (active=False -> K-Line HIGH)."""
        assert self.fd is not None
        fcntl.ioctl(self.fd, TIOCSBRK if active else TIOCCBRK)

    def flush(self) -> None:
        assert self.fd is not None
        termios.tcflush(self.fd, termios.TCIOFLUSH)

    def flush_input(self) -> None:
        assert self.fd is not None
        termios.tcflush(self.fd, termios.TCIFLUSH)

    def write(self, data: bytes) -> None:
        assert self.fd is not None
        total = 0
        while total < len(data):
            n = os.write(self.fd, data[total:])
            total += n
        termios.tcdrain(self.fd)

    def read_exact(self, count: int, timeout: float) -> bytes:
        """Read up to `count` bytes within `timeout` seconds."""
        assert self.fd is not None
        out = bytearray()
        deadline = time.monotonic() + timeout
        while len(out) < count:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            r, _, _ = select.select([self.fd], [], [], remaining)
            if not r:
                break
            chunk = os.read(self.fd, count - len(out))
            if not chunk:
                break
            out.extend(chunk)
        return bytes(out)

    def read_frame_chunk(self, first_byte_timeout: float = 0.35, inter_byte_timeout: float = 0.03) -> bytes:
        """Read one contiguous ISO 9141-2 frame terminated by an inter-byte silence gap."""
        assert self.fd is not None
        out = bytearray()
        # Wait for first byte
        r, _, _ = select.select([self.fd], [], [], first_byte_timeout)
        if not r:
            return b""
        out.extend(os.read(self.fd, 64))

        # Keep reading until bus goes silent for inter_byte_timeout
        while True:
            r, _, _ = select.select([self.fd], [], [], inter_byte_timeout)
            if not r:
                break
            chunk = os.read(self.fd, 64)
            if not chunk:
                break
            out.extend(chunk)
        return bytes(out)

    def close(self) -> None:
        if self.fd is not None:
            try:
                self.set_break(False)
            except OSError:
                pass
            os.close(self.fd)
            self.fd = None


# ---------------------------------------------------------------------------
# Simulated 1998 Jeep Cherokee XJ 4.0L PCM (for --simulate testing)
# ---------------------------------------------------------------------------
class SimulatedJeepXJPort:
    """Simulates a 1998 Jeep Cherokee XJ 4.0L JTEC PCM over ISO 9141-2 K-Line."""

    def __init__(self, debug: bool = False):
        self.debug = debug
        self.initialized = False
        self._rx_queue: List[bytes] = []
        self._break_events: List[Tuple[bool, float]] = []
        self._t0 = time.monotonic()

    def open(self) -> None:
        if self.debug:
            print("[SIM] Simulated 1998 Jeep Cherokee XJ 4.0L PCM attached")

    def set_break(self, active: bool) -> None:
        self._break_events.append((active, time.monotonic()))

    def flush(self) -> None:
        self._rx_queue.clear()

    def flush_input(self) -> None:
        self._rx_queue.clear()
        # If 5-baud init just finished (at least 6 break transitions), queue 0x55 0x08 0x08
        if len(self._break_events) >= 6 and not self.initialized:
            self._rx_queue.append(bytes([0x55, 0x08, 0x08]))

    def write(self, data: bytes) -> None:
        # Half-duplex K-line always echoes TX bytes immediately
        self._rx_queue.append(data)
        if not self.initialized and data == bytes([0xF7]):
            # ~KW2 (0x08 -> 0xF7) acknowledged -> ECU responds with ~0x33 (0xCC)
            self._rx_queue.append(bytes([0xCC]))
            self.initialized = True
            return

        # Accumulate full ISO 9141-2 request frame (sent byte-by-byte)
        if not hasattr(self, "_tx_buf"):
            self._tx_buf = bytearray()
        self._tx_buf.extend(data)
        if len(self._tx_buf) >= 5 and self._tx_buf[0] == 0x68 and self._tx_buf[1] == 0x6A:
            # Check if checksum matches
            if (sum(self._tx_buf[:-1]) & 0xFF) == self._tx_buf[-1]:
                frame = bytes(self._tx_buf)
                self._tx_buf.clear()
                self._handle_obd_request(frame)

    def _frame(self, payload: List[int], ecu: int = 0x10) -> bytes:
        raw = [0x48, 0x6B, ecu] + payload
        raw.append(sum(raw) & 0xFF)
        return bytes(raw)

    def _handle_obd_request(self, req: bytes) -> None:
        mode = req[3]
        pid = req[4] if len(req) > 5 else None
        t = time.monotonic() - self._t0

        if mode == 0x03:
            # Simulate two classic XJ codes: P0171 (Lean) and P1391 (Intermittent CMP/CKP)
            # P0171 -> 0x01 0x71, P1391 -> 0x13 0x91, pad -> 0x00 0x00
            self._rx_queue.append(self._frame([0x43, 0x01, 0x71, 0x13, 0x91, 0x00, 0x00]))
            return

        if mode == 0x07:
            # Pending P0300 (Multiple Misfire)
            self._rx_queue.append(self._frame([0x47, 0x03, 0x00, 0x00, 0x00, 0x00, 0x00]))
            return

        if mode == 0x01 and pid is not None:
            if pid == 0x00:
                # Supported PIDs: 01,03,04,05,06,07,0B,0C,0D,0E,0F,11,13,14,15,1C
                mask = 0
                for p in (0x01, 0x03, 0x04, 0x05, 0x06, 0x07, 0x0B, 0x0C, 0x0D, 0x0E, 0x0F, 0x11, 0x13, 0x14, 0x15, 0x1C):
                    mask |= 1 << (32 - p)
                b = mask.to_bytes(4, "big")
                self._rx_queue.append(self._frame([0x41, 0x00, b[0], b[1], b[2], b[3]]))
            elif pid == 0x01:
                # MIL ON (bit 7) + 2 DTCs -> 0x82
                self._rx_queue.append(self._frame([0x41, 0x01, 0x82, 0x07, 0x65, 0x00]))
            elif pid == 0x03:
                # Closed loop using O2 sensor (0x02)
                self._rx_queue.append(self._frame([0x41, 0x03, 0x02, 0x00]))
            elif pid == 0x04:
                self._rx_queue.append(self._frame([0x41, 0x04, 58]))  # ~22.7% load
            elif pid == 0x05:
                self._rx_queue.append(self._frame([0x41, 0x05, 136]))  # 96 C (205 F)
            elif pid == 0x06:
                stft = int(128 + (10 + 3 * (int(t) % 3)) * 1.28)
                self._rx_queue.append(self._frame([0x41, 0x06, stft]))  # ~+10..16%
            elif pid == 0x07:
                self._rx_queue.append(self._frame([0x41, 0x07, 146]))  # +14.1% LTFT
            elif pid == 0x0B:
                self._rx_queue.append(self._frame([0x41, 0x0B, 38]))  # 38 kPa MAP at idle
            elif pid == 0x0C:
                rpm = int((760 + (int(t * 10) % 40)) * 4)
                self._rx_queue.append(self._frame([0x41, 0x0C, (rpm >> 8) & 0xFF, rpm & 0xFF]))
            elif pid == 0x0D:
                self._rx_queue.append(self._frame([0x41, 0x0D, 0]))  # 0 km/h
            elif pid == 0x0E:
                self._rx_queue.append(self._frame([0x41, 0x0E, 154]))  # 13 deg BTDC
            elif pid == 0x0F:
                self._rx_queue.append(self._frame([0x41, 0x0F, 72]))  # 32 C IAT
            elif pid == 0x11:
                self._rx_queue.append(self._frame([0x41, 0x11, 38]))  # ~14.9% TPS idle
            elif pid == 0x13:
                self._rx_queue.append(self._frame([0x41, 0x13, 0x03]))  # B1S1 + B1S2
            elif pid == 0x14:
                o2v = 30 if (int(t * 2) % 2 == 0) else 155  # switching 0.15V <-> 0.775V
                self._rx_queue.append(self._frame([0x41, 0x14, o2v, 134]))
            elif pid == 0x15:
                self._rx_queue.append(self._frame([0x41, 0x15, 130, 0xFF]))  # ~0.65V steady
            elif pid == 0x1C:
                self._rx_queue.append(self._frame([0x41, 0x1C, 0x01]))  # OBD-II CARB

    def read_exact(self, count: int, timeout: float) -> bytes:
        out = bytearray()
        while len(out) < count and self._rx_queue:
            chunk = self._rx_queue.pop(0)
            take = min(count - len(out), len(chunk))
            out.extend(chunk[:take])
            if take < len(chunk):
                self._rx_queue.insert(0, chunk[take:])
        return bytes(out)

    def read_frame_chunk(self, first_byte_timeout: float = 0.35, inter_byte_timeout: float = 0.03) -> bytes:
        if not self._rx_queue:
            return b""
        return self._rx_queue.pop(0)

    def close(self) -> None:
        pass


# ---------------------------------------------------------------------------
# ISO 9141-2 Protocol Handler
# ---------------------------------------------------------------------------
class ISO9141:
    """Implements ISO 9141-2 slow init (5-baud 0x33) and OBD-II framing at 10,400 baud."""

    def __init__(self, port, debug: bool = False):
        self.port = port
        self.debug = debug
        self.connected = False
        self.key_bytes: Tuple[int, int] = (0, 0)

    def _log(self, msg: str) -> None:
        if self.debug:
            print(f"[DEBUG] {msg}")

    def _send_5baud_byte(self, byte_val: int = 0x33, fast_sim: bool = False) -> None:
        """
        Bit-bang a single byte at 5 baud (200 ms/bit, 8N1, LSB first) using UART break.
        For 0x33 (00110011), bits are: Start(0), 1, 1, 0, 0, 1, 1, 0, 0, Stop(1).
        """
        bit_sec = 0.005 if fast_sim else 0.200
        # Build 10-bit sequence: Start(0) + 8 data bits (LSB first) + Stop(1)
        bits = [0] + [(byte_val >> i) & 1 for i in range(8)] + [1]

        # Coalesce consecutive identical bits for clean transitions
        segments: List[Tuple[int, float]] = []
        for b in bits:
            if segments and segments[-1][0] == b:
                segments[-1] = (b, segments[-1][1] + bit_sec)
            else:
                segments.append((b, bit_sec))

        # W5: Ensure bus is idle HIGH before starting
        self.port.set_break(False)
        time.sleep(0.01 if fast_sim else 0.35)

        t = time.monotonic()
        for level, dur in segments:
            # level 0 -> break ON (TX LOW -> K-Line LOW); level 1 -> break OFF (K-Line HIGH)
            self.port.set_break(level == 0)
            t += dur
            while True:
                rem = t - time.monotonic()
                if rem <= 0:
                    break
                if rem > 0.002:
                    time.sleep(rem - 0.001)

        # Ensure bus returns to idle HIGH
        self.port.set_break(False)

    def init_5baud(self, retries: int = 3, fast_sim: bool = False) -> bool:
        """Perform ISO 9141-2 5-baud initialization handshake with the Jeep PCM."""
        for attempt in range(1, retries + 1):
            print(f"Initializing ISO 9141-2 (5-baud wakeup 0x33, attempt {attempt}/{retries})...")
            self.port.flush()
            self._send_5baud_byte(0x33, fast_sim=fast_sim)

            # Flush any break/framing garbage received on RX during 5-baud init
            time.sleep(0.005)
            self.port.flush_input()

            # Wait for Sync byte 0x55 (W1 = 60..300 ms; skip stray 0x00 break artifact)
            sync_byte = None
            deadline = time.monotonic() + 0.6
            while time.monotonic() < deadline:
                b = self.port.read_exact(1, timeout=max(0.01, deadline - time.monotonic()))
                if not b:
                    break
                self._log(f"Init RX byte: 0x{b[0]:02X}")
                if b[0] == 0x55:
                    sync_byte = 0x55
                    break

            if sync_byte != 0x55:
                print("  No 0x55 sync byte from PCM (check ignition key ON & wiring).")
                if attempt < retries:
                    time.sleep(0.05 if fast_sim else 2.5)
                continue

            # Read KW1 and KW2 (W2=5..20ms, W3=0..20ms)
            kw = self.port.read_exact(2, timeout=0.15)
            if len(kw) < 2:
                print(f"  Got 0x55 sync, but incomplete key bytes: {kw.hex(' ')}")
                if attempt < retries:
                    time.sleep(0.05 if fast_sim else 2.5)
                continue

            kw1, kw2 = kw[0], kw[1]
            self.key_bytes = (kw1, kw2)
            self._log(f"Received sync 0x55, KW1=0x{kw1:02X}, KW2=0x{kw2:02X}")

            # W4: wait 30 ms, then send inverted KW2
            time.sleep(0.005 if fast_sim else 0.030)
            inv_kw2 = (~kw2) & 0xFF
            self._log(f"Sending ~KW2 = 0x{inv_kw2:02X}")
            self.port.write(bytes([inv_kw2]))

            # Consume local half-duplex echo of ~KW2
            echo = self.port.read_exact(1, timeout=0.05)
            self._log(f"Echo of ~KW2: {echo.hex(' ') if echo else '(none)'}")

            # Wait for ECU response ~0x33 == 0xCC
            ack = self.port.read_exact(1, timeout=0.20)
            self._log(f"ECU ack byte: {ack.hex(' ') if ack else '(none)'}")
            if ack and ack[0] == 0xCC:
                print(f"  Connected to 1998 Jeep PCM! (ISO 9141-2 Key Bytes: 0x{kw1:02X} 0x{kw2:02X})")
                time.sleep(0.005 if fast_sim else 0.060)  # P3 inter-message delay
                self.connected = True
                return True

            print(f"  Handshake incomplete (expected 0xCC, got {ack.hex(' ') if ack else 'timeout'}).")
            if attempt < retries:
                time.sleep(0.05 if fast_sim else 2.5)

        self.connected = False
        return False

    def request(self, payload: List[int], fast_sim: bool = False) -> List[bytes]:
        """
        Send an ISO 9141-2 OBD-II request and return all valid ECU response frames.
        Each returned frame is [0x48, 0x6B, ecu_addr, mode+0x40, ..., checksum].
        """
        frame = [0x68, 0x6A, 0xF1] + payload
        frame.append(sum(frame) & 0xFF)
        raw_req = bytes(frame)
        self._log(f"TX: {raw_req.hex(' ').upper()}")

        self.port.flush_input()

        # Transmit byte-by-byte with P4 = 5 ms spacing (required by Chrysler JTEC PCMs)
        p4_delay = 0.0 if fast_sim else 0.005
        for idx, b in enumerate(raw_req):
            self.port.write(bytes([b]))
            echo = self.port.read_exact(1, timeout=0.03)
            if not echo or echo[0] != b:
                self._log(
                    f"  Echo mismatch at byte {idx}: sent 0x{b:02X}, "
                    f"got {echo.hex(' ') if echo else '(none)'}"
                )
            if p4_delay and idx < len(raw_req) - 1:
                time.sleep(p4_delay)

        # Read one or more ECU response frames
        responses: List[bytes] = []
        first_timeout = 0.05 if fast_sim else 0.35
        next_timeout = 0.02 if fast_sim else 0.12
        inter_byte = 0.01 if fast_sim else 0.03

        while True:
            chunk = self.port.read_frame_chunk(
                first_byte_timeout=first_timeout if not responses else next_timeout,
                inter_byte_timeout=inter_byte,
            )
            if not chunk:
                break
            self._log(f"RX raw: {chunk.hex(' ').upper()}")
            parsed = self._extract_valid_frames(chunk)
            responses.extend(parsed)
            if fast_sim:
                break

        # P3 inter-message minimum delay before next request
        time.sleep(0.002 if fast_sim else 0.060)
        return responses

    def _extract_valid_frames(self, raw: bytes) -> List[bytes]:
        """Extract one or more checksum-validated ISO 9141-2 frames from a raw byte chunk."""
        frames: List[bytes] = []
        i = 0
        n = len(raw)
        while i + 5 <= n:
            if raw[i] == 0x48 and raw[i + 1] == 0x6B:
                # Try full remaining buffer first, then shorter valid checksum boundaries
                found = False
                for end in range(i + 5, n + 1):
                    candidate = raw[i:end]
                    if (sum(candidate[:-1]) & 0xFF) == candidate[-1]:
                        # If more bytes follow, prefer boundary where next frame starts with 0x48 0x6B
                        if end == n or (end + 2 <= n and raw[end] == 0x48 and raw[end + 1] == 0x6B):
                            frames.append(candidate)
                            i = end
                            found = True
                            break
                if found:
                    continue
            i += 1
        return frames


# ---------------------------------------------------------------------------
# OBD-II Decoders (DTCs & Mode 01 Live PIDs)
# ---------------------------------------------------------------------------
DTC_PREFIX = ["P", "C", "B", "U"]


def decode_dtcs(frames: List[bytes], expected_mode: int) -> List[str]:
    """Decode SAE J1979 Mode 03 (0x43) or Mode 07 (0x47) DTC response frames."""
    codes: List[str] = []
    for f in frames:
        if len(f) < 6 or f[3] != expected_mode:
            continue
        data = f[4:-1]  # strip 3-byte header, mode byte, and checksum
        for idx in range(0, len(data) - 1, 2):
            b1, b2 = data[idx], data[idx + 1]
            if b1 == 0 and b2 == 0:
                continue
            prefix = DTC_PREFIX[(b1 >> 6) & 0x03]
            d1 = (b1 >> 4) & 0x03
            d2 = b1 & 0x0F
            d3 = (b2 >> 4) & 0x0F
            d4 = b2 & 0x0F
            code = f"{prefix}{d1}{d2:X}{d3:X}{d4:X}"
            if code not in codes:
                codes.append(code)
    return codes


def decode_fuel_status(val: int) -> str:
    mapping = {
        0x01: "Open Loop (Cold / Not Yet Ready)",
        0x02: "Closed Loop (Using O2 Sensor)",
        0x04: "Open Loop (Engine Load / Decel Fuel Cut)",
        0x08: "Open Loop (System Failure)",
        0x10: "Closed Loop (O2 Feedback Fault)",
    }
    return mapping.get(val, f"Unknown (0x{val:02X})")


def decode_pid(pid: int, data: bytes) -> Optional[Tuple[str, str, Optional[float]]]:
    """
    Decode a Mode 01 PID payload (bytes after [48 6B addr 41 pid] and before checksum).
    Returns (label, formatted_value, numeric_value_for_csv).
    """
    if not data:
        return None
    a = data[0]
    b = data[1] if len(data) > 1 else 0

    if pid == 0x01 and len(data) >= 1:
        mil = "ON" if (a & 0x80) else "OFF"
        cnt = a & 0x7F
        return ("MIL / DTC Count", f"MIL {mil} ({cnt} stored DTCs)", float(cnt))
    if pid == 0x03 and len(data) >= 1:
        return ("Fuel System Status", decode_fuel_status(a), float(a))
    if pid == 0x04:
        v = a * 100.0 / 255.0
        return ("Engine Load", f"{v:.1f} %", round(v, 1))
    if pid == 0x05:
        c = a - 40
        f_deg = c * 9.0 / 5.0 + 32.0
        return ("Coolant Temp (ECT)", f"{c} C ({f_deg:.0f} F)", float(c))
    if pid == 0x06:
        v = (a - 128) * 100.0 / 128.0
        return ("Short Term Fuel Trim B1", f"{v:+.1f} %", round(v, 1))
    if pid == 0x07:
        v = (a - 128) * 100.0 / 128.0
        return ("Long Term Fuel Trim B1", f"{v:+.1f} %", round(v, 1))
    if pid == 0x0B:
        inhg = a * 0.2953
        return ("Intake Manifold (MAP)", f"{a} kPa ({inhg:.1f} inHg)", float(a))
    if pid == 0x0C and len(data) >= 2:
        rpm = ((a * 256) + b) / 4.0
        return ("Engine RPM", f"{rpm:.0f} rpm", round(rpm, 1))
    if pid == 0x0D:
        mph = a * 0.621371
        return ("Vehicle Speed", f"{a} km/h ({mph:.1f} mph)", float(a))
    if pid == 0x0E:
        deg = a / 2.0 - 64.0
        return ("Timing Advance", f"{deg:+.1f} deg BTDC", round(deg, 1))
    if pid == 0x0F:
        c = a - 40
        f_deg = c * 9.0 / 5.0 + 32.0
        return ("Intake Air Temp (IAT)", f"{c} C ({f_deg:.0f} F)", float(c))
    if pid == 0x11:
        v = a * 100.0 / 255.0
        return ("Throttle Position (TPS)", f"{v:.1f} %", round(v, 1))
    if pid == 0x14 and len(data) >= 2:
        volts = a / 200.0
        stft = "N/A" if b == 0xFF else f"{(b - 128) * 100.0 / 128.0:+.1f}%"
        return ("O2 B1S1 (Upstream)", f"{volts:.3f} V (STFT {stft})", round(volts, 3))
    if pid == 0x15 and len(data) >= 2:
        volts = a / 200.0
        stft = "N/A" if b == 0xFF else f"{(b - 128) * 100.0 / 128.0:+.1f}%"
        return ("O2 B1S2 (Downstream)", f"{volts:.3f} V (STFT {stft})", round(volts, 3))
    if pid == 0x42 and len(data) >= 2:
        v = ((a * 256) + b) / 1000.0
        return ("PCM Battery Voltage", f"{v:.2f} V", round(v, 2))
    return (f"PID 0x{pid:02X}", data.hex(" ").upper(), None)


LIVE_PIDS_PRIORITY = [
    0x03,  # Fuel System Status (Open / Closed Loop)
    0x0C,  # Engine RPM
    0x05,  # Coolant Temp (ECT)
    0x0B,  # Intake MAP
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
]


def discover_supported_pids(iso: ISO9141, fast_sim: bool = False) -> List[int]:
    """Query Mode 01 PIDs 0x00, 0x20, 0x40 to discover what the Jeep PCM supports."""
    supported: List[int] = []
    for base in (0x00, 0x20, 0x40):
        frames = iso.request([0x01, base], fast_sim=fast_sim)
        mask = 0
        for f in frames:
            if len(f) >= 10 and f[3] == 0x41 and f[4] == base:
                mask |= int.from_bytes(f[5:9], "big")
        if mask == 0:
            break
        for bit in range(1, 33):
            if mask & (1 << (32 - bit)):
                supported.append(base + bit)
        # Only query next block if bit 32 (next support PID) is set
        if not (mask & 1):
            break
    return supported


# ---------------------------------------------------------------------------
# Breadboard Self-Test Mode (--selftest)
# ---------------------------------------------------------------------------
def run_selftest(device: str, debug: bool) -> int:
    print("=== Raspberry Pi 2B + Breadboard K-Line Self-Test ===")
    print(f"Port: {device} @ 10,400 baud (8N1)\n")

    port = KLinePort(device, baudrate=10400, debug=debug)
    try:
        port.open()
    except OSError as exc:
        print(f"[FAIL] Could not open {device}: {exc}")
        print("Check Step 4 in WIRING_GUIDE.md (enable serial hardware, disable login shell, dialout group).")
        return 1

    try:
        print("1) Testing 10,400 baud UART + breadboard half-duplex TX->RX loopback...")
        test_patterns = [
            b"\x55",
            b"\xAA",
            b"\x68\x6A\xF1\x01\x0C\xD0",
        ]
        all_ok = True
        for pat in test_patterns:
            port.flush_input()
            rx = bytearray()
            for b in pat:
                port.write(bytes([b]))
                echo = port.read_exact(1, timeout=0.05)
                rx.extend(echo)
                time.sleep(0.005)
            match = bytes(rx) == pat
            status = "OK" if match else "MISMATCH"
            print(f"   TX: {pat.hex(' ').upper():20s} -> RX: {rx.hex(' ').upper() or '(nothing)':20s} [{status}]")
            if not match:
                all_ok = False

        print("\n2) Testing 5-baud break timing (TIOCSBRK / TIOCCBRK)...")
        t0 = time.monotonic()
        port.set_break(True)
        time.sleep(0.200)
        port.set_break(False)
        elapsed_ms = (time.monotonic() - t0) * 1000.0
        print(f"   200 ms break pulse measured: {elapsed_ms:.1f} ms (ISO 9141-2 allows 190-210 ms)")
        timing_ok = 190.0 <= elapsed_ms <= 215.0

        print()
        if all_ok and timing_ok:
            print("[PASS] Breadboard circuit and Raspberry Pi UART are working properly!")
            print("       You are ready to connect to the 1998 Jeep Cherokee OBD-II port.")
            return 0

        print("[FAIL] Self-test did not pass:")
        if not all_ok:
            print("  - RX did not echo TX cleanly. Check:")
            print("    * Is Q1/Q2 pinout (E-B-C vs C-B-E) correct for your exact transistor?")
            print("    * Is the K-Line pull-up R_K powered for the desk test?")
            print("    * Does the RX node measure ~2.1V-3.3V when idle HIGH and ~0V during break?")
        if not timing_ok:
            print("  - Break pulse timing was outside 190-215 ms (close heavy background apps).")
        return 1
    finally:
        port.close()


# ---------------------------------------------------------------------------
# Diagnostic Session Runner (--snapshot / --live / --simulate)
# ---------------------------------------------------------------------------
def run_session(args: argparse.Namespace) -> int:
    fast_sim = args.simulate
    port = SimulatedJeepXJPort(debug=args.debug) if fast_sim else KLinePort(args.port, 10400, debug=args.debug)

    try:
        port.open()
    except OSError as exc:
        print(f"[ERROR] Could not open {args.port}: {exc}")
        print("Tip: Run `ls -l /dev/serial0` and check Step 4 in WIRING_GUIDE.md.")
        return 1

    iso = ISO9141(port, debug=args.debug)
    try:
        if not iso.init_5baud(retries=3, fast_sim=fast_sim):
            print("\nCould not initialize ISO 9141-2 communication with the Jeep PCM.")
            print("Double-check: (1) Ignition key is ON, (2) OBD Pin 16 has +12V, (3) --selftest passes.")
            return 1

        # 1. Read MIL & DTC summary (PID 01)
        mil_summary = "Unavailable"
        f_mil = iso.request([0x01, 0x01], fast_sim=fast_sim)
        for f in f_mil:
            if len(f) >= 9 and f[3] == 0x41 and f[4] == 0x01:
                dec = decode_pid(0x01, f[5:-1])
                if dec:
                    mil_summary = dec[1]
                    break

        # 2. Read Stored DTCs (Mode 03) and Pending DTCs (Mode 07)
        print("Reading Stored Trouble Codes (Mode 03)...")
        stored_dtcs = decode_dtcs(iso.request([0x03], fast_sim=fast_sim), expected_mode=0x43)

        print("Reading Pending Trouble Codes (Mode 07)...")
        pending_dtcs = decode_dtcs(iso.request([0x07], fast_sim=fast_sim), expected_mode=0x47)

        # 3. Discover supported live PIDs
        print("Discovering supported live sensors (Mode 01)...")
        supported_pids = discover_supported_pids(iso, fast_sim=fast_sim)
        poll_pids = [p for p in LIVE_PIDS_PRIORITY if p in supported_pids]
        if not poll_pids:
            # Fallback to core universal 1998 XJ PIDs if PID 00 didn't answer
            poll_pids = [0x03, 0x0C, 0x05, 0x0B, 0x11, 0x06, 0x07, 0x14, 0x15, 0x0E, 0x0F]

        print(f"Supported PIDs: {', '.join(f'0x{p:02X}' for p in supported_pids) or '(fallback list)'}")
        print(f"Polling {len(poll_pids)} live sensors...\n")

        # Setup CSV logger
        csv_headers = ["timestamp"] + [f"PID_{p:02X}" for p in poll_pids]
        csv_file = open(args.csv, "w", newline="")
        csv_writer = csv.writer(csv_file)
        csv_writer.writerow(csv_headers)

        latest_readings: Dict[int, Tuple[str, str]] = {}
        min_max: Dict[int, List[float]] = {}
        start_t = time.monotonic()
        sample_num = 0

        try:
            while True:
                sample_num += 1
                now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                row_vals: List[object] = [now_str]
                got_any = False

                for pid in poll_pids:
                    frames = iso.request([0x01, pid], fast_sim=fast_sim)
                    val_num = ""
                    for f in frames:
                        if len(f) >= 6 and f[3] == 0x41 and f[4] == pid:
                            dec = decode_pid(pid, f[5:-1])
                            if dec:
                                label, formatted, num = dec
                                latest_readings[pid] = (label, formatted)
                                got_any = True
                                if num is not None:
                                    val_num = num
                                    if pid not in min_max:
                                        min_max[pid] = [num, num]
                                    else:
                                        min_max[pid][0] = min(min_max[pid][0], num)
                                        min_max[pid][1] = max(min_max[pid][1], num)
                                break
                    row_vals.append(val_num)

                csv_writer.writerow(row_vals)
                csv_file.flush()

                # Display clean live table
                print(f"--- Sample #{sample_num} ({now_str}) ---")
                for pid in poll_pids:
                    if pid in latest_readings:
                        lbl, fmt = latest_readings[pid]
                        print(f"  {lbl:26s}: {fmt}")

                if not got_any:
                    print("  [WARN] Lost PCM reply — re-initializing ISO 9141-2 session...")
                    iso.init_5baud(retries=2, fast_sim=fast_sim)

                if args.snapshot:
                    if fast_sim and sample_num >= 3:
                        break
                    if not fast_sim and (time.monotonic() - start_t) >= args.duration:
                        break

                if fast_sim:
                    time.sleep(0.05)
        except KeyboardInterrupt:
            print("\nStopped by user.")
        finally:
            csv_file.close()

        # Write paste-ready diagnostic report
        report_lines = [
            "======================================================================",
            "1998 JEEP CHEROKEE (XJ) OBD-II DIAGNOSTIC REPORT",
            f"Captured : {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"Protocol : ISO 9141-2 (Key Bytes: 0x{iso.key_bytes[0]:02X} 0x{iso.key_bytes[1]:02X})",
            f"Mode     : {'SIMULATED PCM' if fast_sim else args.port}",
            f"MIL Info : {mil_summary}",
            "======================================================================",
            "",
            "--- STORED TROUBLE CODES (Mode 03) ---",
        ]
        if stored_dtcs:
            for code in stored_dtcs:
                desc = JEEP_XJ_DTCS.get(code, "Standard OBD-II DTC")
                report_lines.append(f"  {code} : {desc}")
        else:
            report_lines.append("  None")

        report_lines.append("")
        report_lines.append("--- PENDING TROUBLE CODES (Mode 07) ---")
        if pending_dtcs:
            for code in pending_dtcs:
                desc = JEEP_XJ_DTCS.get(code, "Standard OBD-II DTC")
                report_lines.append(f"  {code} : {desc}")
        else:
            report_lines.append("  None")

        report_lines.append("")
        report_lines.append(f"--- LIVE SENSOR SNAPSHOT ({sample_num} samples) ---")
        for pid in poll_pids:
            if pid in latest_readings:
                lbl, fmt = latest_readings[pid]
                mm = ""
                if pid in min_max and pid not in (0x03,):
                    lo, hi = min_max[pid]
                    mm = f"  [min={lo}, max={hi}]"
                report_lines.append(f"  {lbl:26s}: {fmt}{mm}")

        report_lines.append("")
        report_lines.append(f"Supported Mode 01 PIDs: {', '.join(f'0x{p:02X}' for p in supported_pids)}")
        report_lines.append(f"Full CSV log saved to : {args.csv}")
        report_lines.append("======================================================================")

        report_text = "\n".join(report_lines) + "\n"
        with open(args.report, "w") as rf:
            rf.write(report_text)

        print("\n" + report_text)
        print(f"Saved report to {args.report} — copy/paste it into chat for full diagnosis!")
        return 0
    finally:
        port.close()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="1998 Jeep Cherokee XJ ISO 9141-2 Live Data Reader (Raspberry Pi 2B + Breadboard)"
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--selftest", action="store_true", help="Test Pi UART + breadboard loopback before connecting to Jeep")
    mode.add_argument("--snapshot", action="store_true", help="Read DTCs + capture live data for --duration seconds")
    mode.add_argument("--live", action="store_true", help="Stream live data continuously until Ctrl+C")
    mode.add_argument("--simulate", action="store_true", help="Run against a built-in simulated 1998 Jeep XJ PCM")

    parser.add_argument("--port", default="/dev/serial0", help="Serial device path (default: /dev/serial0)")
    parser.add_argument("--duration", type=int, default=15, help="Seconds to log in --snapshot mode (default: 15)")
    parser.add_argument("--report", default="jeep_report.txt", help="Output summary report file")
    parser.add_argument("--csv", default="jeep_live_log.csv", help="Output live CSV log file")
    parser.add_argument("--debug", action="store_true", help="Print raw hex ISO 9141-2 traffic")

    args = parser.parse_args()
    if args.selftest:
        return run_selftest(args.port, args.debug)
    if args.simulate:
        args.snapshot = True
    return run_session(args)


if __name__ == "__main__":
    sys.exit(main())
