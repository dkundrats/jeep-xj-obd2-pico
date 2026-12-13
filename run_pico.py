#!/usr/bin/env python3
"""
Zero-dependency launcher for Raspberry Pi Pico / Pico 2 (100% Python stdlib).
Uploads pico_jeep_obd.py to the Pico, starts the interactive Jeep OBD-II menu in your
terminal, and automatically saves everything printed to jeep_session_log.txt.

Usage:
  python3 run_pico.py                  # Upload + open interactive Jeep OBD-II menu
  python3 run_pico.py --port /dev/ttyACM0
  python3 run_pico.py --no-upload      # Re-open menu without re-uploading
"""

import argparse
import base64
import fcntl
import glob
import os
import select
import sys
import termios
import time
import tty


SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PICO_SCRIPT = os.path.join(SCRIPT_DIR, "pico_jeep_obd.py")
LOG_FILE = os.path.join(SCRIPT_DIR, "jeep_session_log.txt")


class StdlibSerial:
    """Minimal POSIX raw serial port using only Python's standard library."""

    def __init__(self, device: str):
        self.fd = os.open(device, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        flags = fcntl.fcntl(self.fd, fcntl.F_GETFL)
        fcntl.fcntl(self.fd, fcntl.F_SETFL, flags & ~os.O_NONBLOCK)

        attrs = termios.tcgetattr(self.fd)
        # Raw 115200 8N1
        attrs[0] = 0  # iflag
        attrs[1] = 0  # oflag
        attrs[2] = (attrs[2] & ~(termios.CSIZE | termios.PARENB | termios.CSTOPB)) | termios.CS8 | termios.CREAD | termios.CLOCAL
        attrs[3] = 0  # lflag
        attrs[4] = termios.B115200
        attrs[5] = termios.B115200
        attrs[6][termios.VMIN] = 0
        attrs[6][termios.VTIME] = 0
        termios.tcsetattr(self.fd, termios.TCSANOW, attrs)
        termios.tcflush(self.fd, termios.TCIOFLUSH)

    def write(self, data: bytes) -> None:
        total = 0
        while total < len(data):
            total += os.write(self.fd, data[total:])

    def flush(self) -> None:
        termios.tcdrain(self.fd)

    def reset_input_buffer(self) -> None:
        termios.tcflush(self.fd, termios.TCIFLUSH)

    def read_some(self, timeout: float = 0.05, max_bytes: int = 1024) -> bytes:
        r, _, _ = select.select([self.fd], [], [], timeout)
        if not r:
            return b""
        return os.read(self.fd, max_bytes)

    def close(self) -> None:
        os.close(self.fd)


def find_pico_port(requested: str = "") -> str:
    if requested:
        return requested
    candidates = sorted(
        glob.glob("/dev/ttyACM*")
        + glob.glob("/dev/ttyUSB*")
        + glob.glob("/dev/cu.usbmodem*")
    )
    if not candidates:
        print("[ERROR] No Raspberry Pi Pico serial port found (/dev/ttyACM* or /dev/cu.usbmodem*).")
        print("Check:")
        print("  1) Is the Pico plugged in via a DATA USB cable (not a charge-only cable)?")
        print("  2) After copying the .uf2 file, did the Pico reboot automatically?")
        sys.exit(1)
    return candidates[0]


def read_until_bytes(ser: StdlibSerial, marker: bytes, timeout: float = 3.0) -> bytes:
    buf = bytearray()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        rem = max(0.01, min(0.05, deadline - time.monotonic()))
        chunk = ser.read_some(timeout=rem)
        if chunk:
            buf.extend(chunk)
            if marker in buf:
                break
    return bytes(buf)


def raw_exec(ser: StdlibSerial, code: str, timeout: float = 4.0) -> bytes:
    """Execute a snippet in MicroPython Raw REPL and raise on stderr."""
    ser.write(code.encode("utf-8") + b"\x04")
    ser.flush()
    resp = read_until_bytes(ser, b"\x04>", timeout=timeout)
    ok_idx = resp.find(b"OK")
    if ok_idx == -1:
        raise RuntimeError(f"Unexpected raw REPL response: {resp!r}")
    body = resp[ok_idx + 2 :]
    parts = body.split(b"\x04")
    stdout = parts[0] if len(parts) > 0 else b""
    stderr = parts[1] if len(parts) > 1 else b""
    if stderr.strip():
        raise RuntimeError(f"Pico error: {stderr.decode('utf-8', errors='replace')}")
    return stdout


def upload_script(ser: StdlibSerial, local_path: str, remote_name: str = "pico_jeep_obd.py") -> None:
    with open(local_path, "rb") as f:
        content = f.read()

    print(f"Uploading {os.path.basename(local_path)} ({len(content)} bytes) to Pico...")

    # Interrupt anything currently running & enter Raw REPL (Ctrl-C, Ctrl-C, Ctrl-A)
    ser.write(b"\r\x03\x03")
    ser.flush()
    time.sleep(0.2)
    ser.reset_input_buffer()

    ser.write(b"\x01")
    ser.flush()
    banner = read_until_bytes(ser, b"raw REPL; CTRL-B to exit\r\n>", timeout=2.5)
    if b">" not in banner:
        ser.write(b"\x03\x03\x01")
        ser.flush()
        banner = read_until_bytes(ser, b">", timeout=2.5)
    if b">" not in banner:
        raise RuntimeError(
            "Could not enter MicroPython Raw REPL. Try unplugging and replugging the Pico."
        )

    raw_exec(ser, f"import ubinascii\n_f = open({remote_name!r}, 'wb')\n")

    chunk_size = 240
    total_chunks = (len(content) + chunk_size - 1) // chunk_size
    for idx in range(0, len(content), chunk_size):
        b64 = base64.b64encode(content[idx : idx + chunk_size]).decode("ascii")
        raw_exec(ser, f"_f.write(ubinascii.a2b_base64(b'{b64}'))\n")
        done = (idx // chunk_size) + 1
        print(f"  Progress: {done}/{total_chunks} chunks", end="\r", flush=True)

    raw_exec(ser, "_f.close()\n")
    print(f"  Upload complete! ({total_chunks}/{total_chunks} chunks)      ")

    # Exit Raw REPL (Ctrl-B) and soft-reboot (Ctrl-D) for clean module import
    ser.write(b"\x02")
    ser.flush()
    time.sleep(0.15)
    ser.write(b"\x04")
    ser.flush()
    read_until_bytes(ser, b">>> ", timeout=2.0)


def interactive_console(ser: StdlibSerial, log_path: str) -> None:
    print(f"Logging all output to: {log_path}")
    print("Tip: Press Ctrl-] anytime to exit this terminal.\n")

    ser.write(b"import pico_jeep_obd; pico_jeep_obd.main()\r\n")
    ser.flush()

    stdin_fd = sys.stdin.fileno()
    old_settings = termios.tcgetattr(stdin_fd)
    try:
        tty.setraw(stdin_fd)
        with open(log_path, "ab") as log_f:
            while True:
                r, _, _ = select.select([stdin_fd, ser.fd], [], [], 0.05)
                if ser.fd in r:
                    data = os.read(ser.fd, 1024)
                    if data:
                        os.write(sys.stdout.fileno(), data)
                        log_f.write(data)
                        log_f.flush()
                if stdin_fd in r:
                    ch = os.read(stdin_fd, 1)
                    if not ch:
                        break
                    if ch == b"\x1d":  # Ctrl-] exits cleanly
                        break
                    if ch == b"\n":
                        ch = b"\r"
                    ser.write(ch)
                    ser.flush()
    finally:
        termios.tcsetattr(stdin_fd, termios.TCSADRAIN, old_settings)
        print("\nDisconnected from Pico.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run pico_jeep_obd.py on Raspberry Pi Pico")
    parser.add_argument("--port", default="", help="Serial port (default: auto-detect /dev/ttyACM0)")
    parser.add_argument("--no-upload", action="store_true", help="Skip uploading, just open menu")
    args = parser.parse_args()

    port = find_pico_port(args.port)
    print(f"Connecting to Raspberry Pi Pico on {port}...")

    try:
        ser = StdlibSerial(port)
    except PermissionError:
        print(f"\n[PERMISSION DENIED] Your user cannot open {port} yet.")
        print("Run these two commands in your terminal, then try again:")
        print("  sudo usermod -aG uucp $USER")
        print("  newgrp uucp")
        print("  python3 /home/david/Projects/jeep/run_pico.py")
        return 1
    except OSError as exc:
        print(f"[ERROR] Could not open {port}: {exc}")
        return 1

    try:
        if not args.no_upload:
            upload_script(ser, PICO_SCRIPT)
        else:
            ser.write(b"\r\x03\x03")
            ser.flush()
            time.sleep(0.15)
            ser.reset_input_buffer()
        interactive_console(ser, LOG_FILE)
        return 0
    finally:
        ser.close()


if __name__ == "__main__":
    sys.exit(main())
