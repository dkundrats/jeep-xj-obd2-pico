#!/usr/bin/env python3
"""
1998 Jeep Cherokee (XJ) Live OBD-II Plotting Dashboard
100% Python Standard Library — works out-of-the-box on BOTH macOS and Linux (zero pip installs!).

Connects to your Raspberry Pi Pico running pico_jeep_obd.py, automatically starts Option 4
(Continuous Live Stream), logs every sample to CSV, and opens a live scrolling multi-chart
dashboard in your web browser (http://127.0.0.1:8765).

Usage:
  python3 jeep_dashboard.py                    # Live mode (auto-detects Pico on macOS or Linux)
  python3 jeep_dashboard.py --demo             # Preview live charts with simulated '98 XJ data
  python3 jeep_dashboard.py --replay log.csv   # Re-plot a previously saved CSV session
  python3 jeep_dashboard.py --port /dev/cu.usbmodem1101
"""

import argparse
import csv
import datetime
import fcntl
import glob
import http.server
import json
import math
import os
import queue
import re
import select
import socketserver
import sys
import termios
import threading
import time
import webbrowser
from typing import Any, Dict, List, Optional


SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# Shared live state for SSE clients
STATE_LOCK = threading.Lock()
HISTORY: List[Dict[str, Any]] = []
MAX_HISTORY = 600
META: Dict[str, Any] = {
    "status": "Starting...",
    "mode": "live",
    "fuel_status": "--",
    "stored_dtcs": [],
    "pending_dtcs": [],
    "csv_file": "",
}
CLIENTS: List["queue.Queue[str]"] = []


def broadcast(event: str, payload: Dict[str, Any]) -> None:
    msg = f"event: {event}\ndata: {json.dumps(payload)}\n\n"
    with STATE_LOCK:
        dead = []
        for q in CLIENTS:
            try:
                q.put_nowait(msg)
            except queue.Full:
                dead.append(q)
        for q in dead:
            CLIENTS.remove(q)


def update_meta(**kwargs: Any) -> None:
    with STATE_LOCK:
        META.update(kwargs)
        snap = dict(META)
    broadcast("meta", snap)


def push_sample(sample: Dict[str, Any]) -> None:
    with STATE_LOCK:
        HISTORY.append(sample)
        if len(HISTORY) > MAX_HISTORY:
            HISTORY.pop(0)
        if sample.get("fuel_status"):
            META["fuel_status"] = sample["fuel_status"]
    broadcast("sample", sample)


# ---------------------------------------------------------------------------
# Pure-stdlib POSIX Serial Port (macOS + Linux)
# ---------------------------------------------------------------------------
class StdlibSerial:
    def __init__(self, device: str):
        self.fd = os.open(device, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        flags = fcntl.fcntl(self.fd, fcntl.F_GETFL)
        fcntl.fcntl(self.fd, fcntl.F_SETFL, flags & ~os.O_NONBLOCK)

        attrs = termios.tcgetattr(self.fd)
        attrs[0] = 0
        attrs[1] = 0
        attrs[2] = (
            (attrs[2] & ~(termios.CSIZE | termios.PARENB | termios.CSTOPB))
            | termios.CS8
            | termios.CREAD
            | termios.CLOCAL
        )
        attrs[3] = 0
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
        termios.tcdrain(self.fd)

    def read_some(self, timeout: float = 0.1) -> bytes:
        r, _, _ = select.select([self.fd], [], [], timeout)
        if not r:
            return b""
        return os.read(self.fd, 1024)

    def close(self) -> None:
        os.close(self.fd)


def find_pico_port(requested: str = "") -> str:
    if requested:
        return requested
    candidates = sorted(
        glob.glob("/dev/cu.usbmodem*")
        + glob.glob("/dev/ttyACM*")
        + glob.glob("/dev/ttyUSB*")
    )
    if not candidates:
        raise FileNotFoundError(
            "No Raspberry Pi Pico found (/dev/cu.usbmodem* or /dev/ttyACM*). "
            "Plug in the Pico or run with --demo to preview charts."
        )
    return candidates[0]


# ---------------------------------------------------------------------------
# Parser for pico_jeep_obd.py Text Output
# ---------------------------------------------------------------------------
FLOAT_RE = re.compile(r"([+-]?\d+(?:\.\d+)?)")
PARENS_F_RE = re.compile(r"\(([+-]?\d+(?:\.\d+)?)\s*F\)")


class SampleParser:
    def __init__(self, csv_path: str):
        self.csv_path = csv_path
        self.current: Dict[str, Any] = {}
        self.sample_idx = 0
        self.t0 = time.monotonic()
        self.csv_fields = [
            "timestamp",
            "elapsed_s",
            "rpm",
            "tps",
            "timing",
            "map_kpa",
            "stft",
            "ltft",
            "total_ft",
            "o2_b1s1",
            "o2_b1s2",
            "ect_c",
            "ect_f",
            "iat_c",
            "iat_f",
            "load",
            "speed_mph",
            "fuel_status",
        ]
        self._csv_fp = open(csv_path, "w", newline="")
        self._writer = csv.DictWriter(self._csv_fp, fieldnames=self.csv_fields)
        self._writer.writeheader()
        self._csv_fp.flush()

    def _first_float(self, text: str) -> Optional[float]:
        m = FLOAT_RE.search(text)
        return float(m.group(1)) if m else None

    def flush_sample(self) -> None:
        if not self.current:
            return
        self.sample_idx += 1
        stft = self.current.get("stft")
        ltft = self.current.get("ltft")
        if stft is not None and ltft is not None:
            self.current["total_ft"] = round(stft + ltft, 1)
        self.current["sample"] = self.sample_idx
        self.current["timestamp"] = datetime.datetime.now().strftime("%H:%M:%S")
        self.current["elapsed_s"] = round(time.monotonic() - self.t0, 1)

        row = {k: self.current.get(k, "") for k in self.csv_fields}
        self._writer.writerow(row)
        self._csv_fp.flush()
        push_sample(dict(self.current))
        self.current = {}

    def feed_line(self, line: str) -> None:
        s = line.strip()
        if not s:
            return

        if s.startswith("--- Sample #"):
            self.flush_sample()
            update_meta(status="LIVE — Streaming from 1998 Jeep PCM")
            return

        if s.startswith("Connected to 1998 Jeep PCM"):
            update_meta(status="Connected to 1998 Jeep PCM! Discovering sensors...")
            return

        if s.startswith("Initializing ISO 9141-2"):
            update_meta(status=s)
            return

        if s.startswith("Stored DTCs:"):
            val = s.split(":", 1)[1].strip()
            dtcs = [] if val.lower() == "none" else [c.strip() for c in val.split(",") if c.strip()]
            update_meta(stored_dtcs=dtcs)
            return

        if s.startswith("Pending DTCs:"):
            val = s.split(":", 1)[1].strip()
            dtcs = [] if val.lower() == "none" else [c.strip() for c in val.split(",") if c.strip()]
            update_meta(pending_dtcs=dtcs)
            return

        if ":" not in s:
            return
        key, val = [p.strip() for p in s.split(":", 1)]

        if key == "Fuel System Status":
            self.current["fuel_status"] = val
        elif key == "Engine RPM":
            v = self._first_float(val)
            if v is not None:
                self.current["rpm"] = v
        elif key == "Throttle Position (TPS)":
            v = self._first_float(val)
            if v is not None:
                self.current["tps"] = v
        elif key == "Timing Advance":
            v = self._first_float(val)
            if v is not None:
                self.current["timing"] = v
        elif key == "Intake Manifold (MAP)":
            v = self._first_float(val)
            if v is not None:
                self.current["map_kpa"] = v
        elif key == "Short Term Fuel Trim B1":
            v = self._first_float(val)
            if v is not None:
                self.current["stft"] = v
        elif key == "Long Term Fuel Trim B1":
            v = self._first_float(val)
            if v is not None:
                self.current["ltft"] = v
        elif key == "O2 B1S1 (Upstream)":
            v = self._first_float(val)
            if v is not None:
                self.current["o2_b1s1"] = v
        elif key == "O2 B1S2 (Downstream)":
            v = self._first_float(val)
            if v is not None:
                self.current["o2_b1s2"] = v
        elif key == "Coolant Temp (ECT)":
            c = self._first_float(val)
            if c is not None:
                self.current["ect_c"] = c
                mf = PARENS_F_RE.search(val)
                self.current["ect_f"] = float(mf.group(1)) if mf else round(c * 9.0 / 5.0 + 32.0, 1)
        elif key == "Intake Air Temp (IAT)":
            c = self._first_float(val)
            if c is not None:
                self.current["iat_c"] = c
                mf = PARENS_F_RE.search(val)
                self.current["iat_f"] = float(mf.group(1)) if mf else round(c * 9.0 / 5.0 + 32.0, 1)
        elif key == "Engine Load":
            v = self._first_float(val)
            if v is not None:
                self.current["load"] = v
        elif key == "Vehicle Speed":
            m = re.search(r"\(([+-]?\d+(?:\.\d+)?)\s*mph\)", val)
            if m:
                self.current["speed_mph"] = float(m.group(1))

    def close(self) -> None:
        self.flush_sample()
        self._csv_fp.close()


# ---------------------------------------------------------------------------
# Background Data Producers (Live Pico / Demo / CSV Replay)
# ---------------------------------------------------------------------------
def run_live_pico_thread(port_arg: str, csv_path: str, stop_evt: threading.Event) -> None:
    try:
        port_path = find_pico_port(port_arg)
    except FileNotFoundError as exc:
        update_meta(status=f"ERROR: {exc}")
        print(f"[ERROR] {exc}")
        return

    update_meta(status=f"Opening Pico on {port_path}...", csv_file=csv_path)
    try:
        ser = StdlibSerial(port_path)
    except OSError as exc:
        update_meta(status=f"ERROR opening {port_path}: {exc}")
        print(f"[ERROR] Could not open {port_path}: {exc}")
        return

    parser = SampleParser(csv_path)
    try:
        # Interrupt any running code on Pico and launch continuous streaming directly
        ser.write(b"\r\x03\x03")
        time.sleep(0.25)
        ser.read_some(0.1)

        cmd = b"import pico_jeep_obd; pico_jeep_obd.run_jeep_diagnostic(debug=False, num_samples=999999)\r\n"
        ser.write(cmd)
        update_meta(status="Waking up 1998 Jeep PCM (ISO 9141-2 5-baud init)...")

        buf = ""
        while not stop_evt.is_set():
            chunk = ser.read_some(0.1)
            if not chunk:
                continue
            text = chunk.decode("utf-8", errors="replace")
            sys.stdout.write(text)
            sys.stdout.flush()
            buf += text
            while "\n" in buf:
                line, buf = buf.split("\n", 1)
                parser.feed_line(line)
    finally:
        try:
            ser.write(b"\x03\x03")
        except OSError:
            pass
        parser.close()
        ser.close()


def run_demo_thread(csv_path: str, stop_evt: threading.Event) -> None:
    update_meta(
        status="DEMO MODE — Simulated 1998 Jeep XJ (with intermittent sticky-cable surge)",
        mode="demo",
        stored_dtcs=["P0505", "P0108"],
        pending_dtcs=[],
        csv_file=csv_path,
    )
    parser = SampleParser(csv_path)
    t = 0
    try:
        while not stop_evt.is_set():
            t += 1
            # Simulate normal 740 RPM idle, with a sticky-cable surge every ~14 samples
            surge = (t % 14) in (9, 10, 11)
            tps = 14.5 if surge else 12.9 + (0.4 if (t % 5 == 0) else 0.0)
            rpm = 1190 + 25 * math.sin(t) if surge else 740 + 12 * math.sin(t * 0.7)
            timing = 33.5 if surge else 14.5 + 1.5 * math.sin(t)
            map_kpa = 36.0 if surge else 41.5 + 1.2 * math.cos(t * 0.5)
            stft = -3.0 + 4.0 * math.sin(t * 0.6)
            ltft = 5.5
            o2_up = 0.45 + 0.35 * math.sin(t * 1.4)
            o2_dn = 0.69 + 0.02 * math.sin(t * 0.2)
            ect_c = min(93.0, 68.0 + t * 0.4)
            iat_c = min(40.0, 30.0 + t * 0.1)

            sample = {
                "fuel_status": "Closed Loop (Using O2 Sensor)",
                "rpm": round(rpm, 1),
                "tps": round(tps, 1),
                "timing": round(timing, 1),
                "map_kpa": round(map_kpa, 1),
                "stft": round(stft, 1),
                "ltft": ltft,
                "o2_b1s1": round(max(0.05, min(0.95, o2_up)), 3),
                "o2_b1s2": round(o2_dn, 3),
                "ect_c": round(ect_c, 1),
                "ect_f": round(ect_c * 9.0 / 5.0 + 32.0, 1),
                "iat_c": round(iat_c, 1),
                "iat_f": round(iat_c * 9.0 / 5.0 + 32.0, 1),
                "load": 11.8 if surge else 4.7,
                "speed_mph": 0.0,
            }
            parser.current = sample
            parser.flush_sample()
            time.sleep(0.7)
    finally:
        parser.close()


def load_replay_csv(path: str) -> None:
    update_meta(status=f"REPLAY — {os.path.basename(path)}", mode="replay", csv_file=path)
    with open(path, "r", newline="") as f:
        reader = csv.DictReader(f)
        idx = 0
        for row in reader:
            idx += 1
            sample: Dict[str, Any] = {
                "sample": idx,
                "timestamp": row.get("timestamp", str(idx)),
                "fuel_status": row.get("fuel_status", ""),
            }
            for k in (
                "elapsed_s", "rpm", "tps", "timing", "map_kpa",
                "stft", "ltft", "total_ft", "o2_b1s1", "o2_b1s2",
                "ect_c", "ect_f", "iat_c", "iat_f", "load", "speed_mph",
            ):
                val = row.get(k, "")
                if val != "" and val is not None:
                    try:
                        sample[k] = float(val)
                    except ValueError:
                        pass
            push_sample(sample)


# ---------------------------------------------------------------------------
# Embedded HTML5 Live Plotting Dashboard (Zero External JS/CDN Needed!)
# ---------------------------------------------------------------------------
DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>1998 Jeep Cherokee XJ — Live OBD-II Dashboard</title>
<style>
  :root {
    --bg: #0f1318; --card: #171d26; --border: #283241; --text: #e6edf3;
    --muted: #8b9bb0; --green: #3fb950; --yellow: #d29922; --red: #f85149;
    --blue: #58a6ff; --purple: #bc8cff; --cyan: #39c5cf; --orange: #f0883e;
  }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
         background: var(--bg); color: var(--text); padding: 14px; }
  header { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
           gap: 10px; background: var(--card); border: 1px solid var(--border);
           border-radius: 10px; padding: 12px 16px; margin-bottom: 14px; }
  h1 { margin: 0; font-size: 18px; letter-spacing: 0.3px; }
  .pill { display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: 12px;
          font-weight: 600; background: #212a36; border: 1px solid var(--border); }
  .pill.live { background: rgba(63,185,80,.15); color: var(--green); border-color: var(--green); }
  .pill.warn { background: rgba(248,81,73,.15); color: var(--red); border-color: var(--red); }
  .controls { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
  button { background: #232d3b; color: var(--text); border: 1px solid var(--border);
           border-radius: 6px; padding: 6px 12px; cursor: pointer; font-size: 12px; font-weight: 600; }
  button:hover { background: #2f3c4e; }
  .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
          gap: 10px; margin-bottom: 14px; }
  .kpi { background: var(--card); border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; }
  .kpi .lbl { font-size: 11px; color: var(--muted); text-transform: uppercase; }
  .kpi .val { font-size: 22px; font-weight: 700; margin-top: 2px; font-variant-numeric: tabular-nums; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(430px, 1fr)); gap: 12px; }
  .chart-card { background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px; }
  .chart-head { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 6px; }
  .chart-title { font-size: 13px; font-weight: 700; }
  .legend { font-size: 11px; color: var(--muted); display: flex; gap: 10px; }
  .dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 4px; }
  canvas { width: 100%; height: 175px; display: block; background: #0c1015; border-radius: 6px; }
</style>
</head>
<body>
<header>
  <div>
    <h1>1998 Jeep Cherokee (XJ) — Live OBD-II Scope</h1>
    <div style="margin-top:6px; display:flex; gap:8px; flex-wrap:wrap;">
      <span id="statusPill" class="pill live">Connecting...</span>
      <span id="fuelPill" class="pill">Fuel: --</span>
      <span id="dtcPill" class="pill">DTCs: --</span>
    </div>
  </div>
  <div class="controls">
    <button id="pauseBtn">Pause</button>
    <button id="clearBtn">Clear Charts</button>
    <button id="csvBtn">Download CSV</button>
  </div>
</header>

<section class="kpis">
  <div class="kpi"><div class="lbl">Engine RPM</div><div class="val" id="k_rpm" style="color:var(--green)">--</div></div>
  <div class="kpi"><div class="lbl">TPS (%)</div><div class="val" id="k_tps" style="color:var(--orange)">--</div></div>
  <div class="kpi"><div class="lbl">Timing (°BTDC)</div><div class="val" id="k_timing" style="color:var(--purple)">--</div></div>
  <div class="kpi"><div class="lbl">MAP (kPa)</div><div class="val" id="k_map" style="color:var(--blue)">--</div></div>
  <div class="kpi"><div class="lbl">Total Trim (%)</div><div class="val" id="k_trim" style="color:var(--cyan)">--</div></div>
  <div class="kpi"><div class="lbl">O2 Up / Down</div><div class="val" id="k_o2" style="color:var(--yellow)">--</div></div>
  <div class="kpi"><div class="lbl">Coolant (°F)</div><div class="val" id="k_ect" style="color:var(--red)">--</div></div>
</section>

<section class="grid">
  <div class="chart-card">
    <div class="chart-head">
      <span class="chart-title">Engine RPM (Idle Target ~750)</span>
      <span class="legend"><span><i class="dot" style="background:var(--green)"></i>RPM</span></span>
    </div>
    <canvas id="c_rpm"></canvas>
  </div>

  <div class="chart-card">
    <div class="chart-head">
      <span class="chart-title">Throttle (TPS %) &amp; Timing Advance (°BTDC)</span>
      <span class="legend">
        <span><i class="dot" style="background:var(--orange)"></i>TPS %</span>
        <span><i class="dot" style="background:var(--purple)"></i>Timing °</span>
      </span>
    </div>
    <canvas id="c_tps_tim"></canvas>
  </div>

  <div class="chart-card">
    <div class="chart-head">
      <span class="chart-title">Intake Manifold Pressure (MAP kPa)</span>
      <span class="legend"><span><i class="dot" style="background:var(--blue)"></i>MAP kPa (Idle ~32–43)</span></span>
    </div>
    <canvas id="c_map"></canvas>
  </div>

  <div class="chart-card">
    <div class="chart-head">
      <span class="chart-title">Fuel Trims — STFT, LTFT &amp; Total (%)</span>
      <span class="legend">
        <span><i class="dot" style="background:var(--cyan)"></i>STFT</span>
        <span><i class="dot" style="background:var(--yellow)"></i>LTFT</span>
        <span><i class="dot" style="background:#fff"></i>Total</span>
      </span>
    </div>
    <canvas id="c_trim"></canvas>
  </div>

  <div class="chart-card">
    <div class="chart-head">
      <span class="chart-title">Oxygen Sensors (V) — Upstream vs Downstream</span>
      <span class="legend">
        <span><i class="dot" style="background:var(--yellow)"></i>B1S1 Up</span>
        <span><i class="dot" style="background:var(--blue)"></i>B1S2 Down</span>
      </span>
    </div>
    <canvas id="c_o2"></canvas>
  </div>

  <div class="chart-card">
    <div class="chart-head">
      <span class="chart-title">Temperatures (°F) — Coolant (ECT) &amp; Intake (IAT)</span>
      <span class="legend">
        <span><i class="dot" style="background:var(--red)"></i>ECT °F</span>
        <span><i class="dot" style="background:var(--cyan)"></i>IAT °F</span>
      </span>
    </div>
    <canvas id="c_temp"></canvas>
  </div>
</section>

<script>
const MAX_PTS = 120;
let data = [];
let paused = false;

document.getElementById("pauseBtn").onclick = () => {
  paused = !paused;
  document.getElementById("pauseBtn").textContent = paused ? "Resume" : "Pause";
};
document.getElementById("clearBtn").onclick = () => { data = []; drawAll(); };
document.getElementById("csvBtn").onclick = () => { window.location = "/download.csv"; };

function drawChart(canvasId, series, opts) {
  const canvas = document.getElementById(canvasId);
  const dpr = window.devicePixelRatio || 1;
  const w = canvas.clientWidth, h = canvas.clientHeight;
  if (canvas.width !== w * dpr || canvas.height !== h * dpr) {
    canvas.width = w * dpr; canvas.height = h * dpr;
  }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);

  const padL = 42, padR = 10, padT = 12, padB = 20;
  const pw = w - padL - padR, ph = h - padT - padB;
  const pts = data.slice(-MAX_PTS);

  let yMin = opts.yMin, yMax = opts.yMax;
  if (opts.autoExpand) {
    for (const s of series) {
      for (const p of pts) {
        const v = p[s.key];
        if (v !== undefined && v !== null) {
          if (v < yMin) yMin = Math.floor(v - 5);
          if (v > yMax) yMax = Math.ceil(v + 5);
        }
      }
    }
  }
  const yToPx = v => padT + ph - ((v - yMin) / (yMax - yMin || 1)) * ph;

  // Grid lines
  ctx.strokeStyle = "#1f2733"; ctx.lineWidth = 1;
  ctx.fillStyle = "#7d8fa6"; ctx.font = "10px monospace"; ctx.textAlign = "right";
  const steps = 4;
  for (let i = 0; i <= steps; i++) {
    const val = yMin + (i / steps) * (yMax - yMin);
    const y = yToPx(val);
    ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(w - padR, y); ctx.stroke();
    ctx.fillText(val.toFixed(opts.dec ?? 0), padL - 5, y + 3);
  }

  // Reference lines (e.g., 750 RPM, 0% trim)
  if (opts.refs) {
    ctx.save(); ctx.setLineDash([4, 4]);
    for (const r of opts.refs) {
      if (r.val >= yMin && r.val <= yMax) {
        ctx.strokeStyle = r.color || "#3fb95055";
        const y = yToPx(r.val);
        ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(w - padR, y); ctx.stroke();
      }
    }
    ctx.restore();
  }

  if (pts.length === 0) return;

  // Time labels
  ctx.fillStyle = "#6e8098"; ctx.textAlign = "center";
  const firstT = pts[0].timestamp || "", lastT = pts[pts.length - 1].timestamp || "";
  ctx.textAlign = "left"; ctx.fillText(firstT, padL, h - 5);
  ctx.textAlign = "right"; ctx.fillText(lastT, w - padR, h - 5);

  // Series lines
  for (const s of series) {
    ctx.strokeStyle = s.color; ctx.lineWidth = s.width || 2;
    ctx.beginPath();
    let started = false;
    pts.forEach((p, idx) => {
      const v = p[s.key];
      if (v === undefined || v === null) return;
      const x = padL + (pts.length === 1 ? pw : (idx / (pts.length - 1)) * pw);
      const y = yToPx(v);
      if (!started) { ctx.moveTo(x, y); started = true; } else { ctx.lineTo(x, y); }
    });
    ctx.stroke();
  }
}

function updateKPIs(s) {
  const fmt = (v, u="", d=1) => (v === undefined || v === null) ? "--" : Number(v).toFixed(d) + u;
  document.getElementById("k_rpm").textContent = fmt(s.rpm, "", 0);
  document.getElementById("k_tps").textContent = fmt(s.tps, "%", 1);
  document.getElementById("k_timing").textContent = fmt(s.timing, "°", 1);
  document.getElementById("k_map").textContent = fmt(s.map_kpa, "", 0);
  document.getElementById("k_trim").textContent = s.total_ft !== undefined ? (s.total_ft >= 0 ? "+" : "") + s.total_ft.toFixed(1) + "%" : "--";
  document.getElementById("k_o2").textContent = (s.o2_b1s1 !== undefined ? s.o2_b1s1.toFixed(2) : "--") + " / " + (s.o2_b1s2 !== undefined ? s.o2_b1s2.toFixed(2) : "--");
  document.getElementById("k_ect").textContent = fmt(s.ect_f, "°F", 0);
  if (s.fuel_status) document.getElementById("fuelPill").textContent = "Fuel: " + s.fuel_status;
}

function drawAll() {
  drawChart("c_rpm", [{key:"rpm", color:"#3fb950"}], {yMin:0, yMax:2500, autoExpand:true, refs:[{val:750, color:"#3fb95088"}]});
  drawChart("c_tps_tim", [{key:"tps", color:"#f0883e"}, {key:"timing", color:"#bc8cff"}], {yMin:0, yMax:40, autoExpand:true, refs:[{val:14, color:"#f0883e66"}]});
  drawChart("c_map", [{key:"map_kpa", color:"#58a6ff"}], {yMin:15, yMax:105, refs:[{val:38, color:"#58a6ff66"}]});
  drawChart("c_trim", [{key:"stft", color:"#39c5cf"}, {key:"ltft", color:"#d29922"}, {key:"total_ft", color:"#ffffff", width:2.5}],
            {yMin:-25, yMax:25, autoExpand:true, refs:[{val:0, color:"#ffffff55"}, {val:10, color:"#f8514955"}, {val:-10, color:"#f8514955"}]});
  drawChart("c_o2", [{key:"o2_b1s1", color:"#d29922"}, {key:"o2_b1s2", color:"#58a6ff"}], {yMin:0, yMax:1.2, dec:1, refs:[{val:0.45, color:"#ffffff44"}]});
  drawChart("c_temp", [{key:"ect_f", color:"#f85149"}, {key:"iat_f", color:"#39c5cf"}], {yMin:40, yMax:230, autoExpand:true, refs:[{val:195, color:"#3fb95066"}, {val:215, color:"#f8514966"}]});
}

function applyMeta(m) {
  document.getElementById("statusPill").textContent = m.status || "Connected";
  if (m.fuel_status) document.getElementById("fuelPill").textContent = "Fuel: " + m.fuel_status;
  const allDtcs = [...(m.stored_dtcs || []), ...(m.pending_dtcs || []).map(c => c + " (pending)")];
  const dp = document.getElementById("dtcPill");
  dp.textContent = allDtcs.length ? "DTCs: " + allDtcs.join(", ") : "DTCs: None";
  dp.className = "pill" + (allDtcs.length ? " warn" : "");
}

fetch("/init").then(r => r.json()).then(init => {
  applyMeta(init.meta);
  data = init.history || [];
  if (data.length) updateKPIs(data[data.length - 1]);
  drawAll();
});

const es = new EventSource("/events");
es.addEventListener("meta", e => applyMeta(JSON.parse(e.data)));
es.addEventListener("sample", e => {
  const s = JSON.parse(e.data);
  if (!paused) {
    data.push(s);
    if (data.length > MAX_PTS * 3) data.shift();
    updateKPIs(s);
    drawAll();
  }
});
window.addEventListener("resize", drawAll);
</script>
</body>
</html>
"""


class DashboardHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return  # Keep terminal clean for Pico output

    def do_GET(self) -> None:
        if self.path == "/" or self.path.startswith("/?"):
            body = DASHBOARD_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/init":
            with STATE_LOCK:
                body = json.dumps({"meta": META, "history": HISTORY}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/download.csv":
            with STATE_LOCK:
                csv_path = META.get("csv_file", "")
            if csv_path and os.path.exists(csv_path):
                with open(csv_path, "rb") as f:
                    body = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "text/csv")
                self.send_header("Content-Disposition", f'attachment; filename="{os.path.basename(csv_path)}"')
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_error(404, "No CSV file recorded yet")
        elif self.path == "/events":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            q: "queue.Queue[str]" = queue.Queue(maxsize=100)
            with STATE_LOCK:
                CLIENTS.append(q)
            try:
                while True:
                    try:
                        msg = q.get(timeout=15)
                        self.wfile.write(msg.encode("utf-8"))
                        self.wfile.flush()
                    except queue.Empty:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            finally:
                with STATE_LOCK:
                    if q in CLIENTS:
                        CLIENTS.remove(q)
        else:
            self.send_error(404)


class ThreadedHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main() -> int:
    parser = argparse.ArgumentParser(description="1998 Jeep Cherokee XJ Live OBD-II Plotting Dashboard")
    parser.add_argument("--port", default="", help="Pico serial port (auto-detects macOS /dev/cu.usbmodem* or Linux /dev/ttyACM*)")
    parser.add_argument("--http-port", type=int, default=8765, help="Local web dashboard port (default: 8765)")
    parser.add_argument("--demo", action="store_true", help="Run with simulated 1998 Jeep XJ data to preview live charts")
    parser.add_argument("--replay", default="", help="Replay a previously saved CSV log file")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open browser")
    args = parser.parse_args()

    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    csv_path = os.path.join(SCRIPT_DIR, f"jeep_live_{ts}.csv")

    stop_evt = threading.Event()
    worker: Optional[threading.Thread] = None

    if args.replay:
        load_replay_csv(args.replay)
    elif args.demo:
        worker = threading.Thread(target=run_demo_thread, args=(csv_path, stop_evt), daemon=True)
        worker.start()
    else:
        worker = threading.Thread(target=run_live_pico_thread, args=(args.port, csv_path, stop_evt), daemon=True)
        worker.start()

    url = f"http://127.0.0.1:{args.http_port}"
    server = ThreadedHTTPServer(("127.0.0.1", args.http_port), DashboardHandler)
    print(f"Jeep XJ Live OBD-II Dashboard running at: {url}")
    if not args.replay:
        print(f"Saving CSV log to: {csv_path}")
    print("Press Ctrl+C to stop.\n")

    if not args.no_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping dashboard...")
    finally:
        stop_evt.set()
        server.shutdown()
        server.server_close()
        if worker:
            worker.join(timeout=2.0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
