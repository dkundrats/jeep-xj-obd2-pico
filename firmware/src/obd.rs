use core::fmt::Write;

use heapless::{String, Vec};

pub const DTC_PREFIX: [char; 4] = ['P', 'C', 'B', 'U'];

pub const LIVE_PIDS_PRIORITY: [u8; 14] = [
    0x03, // Fuel System Status
    0x0C, // Engine RPM
    0x05, // Coolant Temp (ECT)
    0x0B, // Intake Manifold Pressure (MAP)
    0x11, // Throttle Position (TPS)
    0x06, // Short Term Fuel Trim B1
    0x07, // Long Term Fuel Trim B1
    0x14, // Upstream O2 Sensor B1S1
    0x15, // Downstream O2 Sensor B1S2
    0x0E, // Timing Advance
    0x0F, // Intake Air Temp (IAT)
    0x04, // Calculated Engine Load
    0x0D, // Vehicle Speed
    0x42, // Control Module Voltage (if supported)
];

pub const FALLBACK_POLL_PIDS: [u8; 11] = [
    0x03, 0x0C, 0x05, 0x0B, 0x11, 0x06, 0x07, 0x14, 0x15, 0x0E, 0x0F,
];

/// A single validated ISO 9141-2 frame (max 12 bytes per spec; 32 gives generous headroom).
pub type Frame = Vec<u8, 32>;
/// Collection of response frames returned from a single OBD-II request.
pub type FrameList = Vec<Frame, 8>;
/// 5-character OBD-II trouble code (e.g. `"P0300"`).
pub type DtcCode = String<5>;

pub struct DecodedPid {
    pub label: &'static str,
    pub formatted: String<64>,
    pub numeric: Option<f32>,
}

/// Common 1998 Jeep Cherokee XJ / Chrysler JTEC Trouble Codes.
pub fn dtc_code(code: &str) -> Option<&'static str> {
    match code {
        "P0107" => Some("MAP Sensor Voltage Too Low"),
        "P0108" => Some("MAP Sensor Voltage Too High"),
        "P0112" => Some("Intake Air Temp (IAT) Sensor Voltage Low"),
        "P0113" => Some("Intake Air Temp (IAT) Sensor Voltage High"),
        "P0117" => Some("Engine Coolant Temp (ECT) Sensor Voltage Low"),
        "P0118" => Some("Engine Coolant Temp (ECT) Sensor Voltage High"),
        "P0121" => Some("TPS Voltage Does Not Agree With MAP"),
        "P0122" => Some("Throttle Position Sensor (TPS) Voltage Low"),
        "P0123" => Some("Throttle Position Sensor (TPS) Voltage High"),
        "P0125" => Some("Insufficient Coolant Temp for Closed Loop"),
        "P0131" => Some("O2 Sensor 1/1 (Upstream) Shorted to Ground"),
        "P0132" => Some("O2 Sensor 1/1 (Upstream) Shorted to Voltage"),
        "P0133" => Some("O2 Sensor 1/1 (Upstream) Slow Response"),
        "P0134" => Some("O2 Sensor 1/1 (Upstream) No Activity"),
        "P0135" => Some("O2 Sensor 1/1 (Upstream) Heater Failure"),
        "P0137" => Some("O2 Sensor 1/2 (Downstream) Shorted to Ground"),
        "P0138" => Some("O2 Sensor 1/2 (Downstream) Shorted to Voltage"),
        "P0140" => Some("O2 Sensor 1/2 (Downstream) No Activity"),
        "P0141" => Some("O2 Sensor 1/2 (Downstream) Heater Failure"),
        "P0171" => Some("Fuel System 1/1 Lean"),
        "P0172" => Some("Fuel System 1/1 Rich"),
        "P0201" => Some("Injector #1 Control Circuit"),
        "P0202" => Some("Injector #2 Control Circuit"),
        "P0203" => Some("Injector #3 Control Circuit"),
        "P0204" => Some("Injector #4 Control Circuit"),
        "P0205" => Some("Injector #5 Control Circuit"),
        "P0206" => Some("Injector #6 Control Circuit"),
        "P0300" => Some("Multiple Cylinder Misfire Detected"),
        "P0301" => Some("Cylinder #1 Misfire Detected"),
        "P0302" => Some("Cylinder #2 Misfire Detected"),
        "P0303" => Some("Cylinder #3 Misfire Detected"),
        "P0304" => Some("Cylinder #4 Misfire Detected"),
        "P0305" => Some("Cylinder #5 Misfire Detected"),
        "P0306" => Some("Cylinder #6 Misfire Detected"),
        "P0320" => Some("No Crank Reference Signal at PCM (CKP Sensor)"),
        "P0340" => Some("No Cam Signal at PCM (CMP / Distributor Pickup)"),
        "P0351" => Some("Ignition Coil #1 Primary Circuit"),
        "P0420" => Some("Catalyst Efficiency Below Threshold"),
        "P0441" => Some("EVAP Purge Flow Monitor Failure"),
        "P0442" => Some("EVAP Small Leak Detected"),
        "P0443" => Some("EVAP Purge Solenoid Circuit"),
        "P0455" => Some("EVAP Large Leak Detected"),
        "P0500" => Some("No Vehicle Speed Sensor (VSS) Signal"),
        "P0505" => Some("Idle Air Control (IAC) Motor Circuits"),
        "P0700" => Some("Transmission Control System (TCM Requested MIL)"),
        "P0705" => Some("Transmission Range Sensor (NSS) Circuit"),
        "P0715" => Some("Input Speed Sensor Circuit"),
        "P0720" => Some("Output Speed Sensor Circuit"),
        "P0740" => Some("Torque Converter Clutch (TCC) Out of Range"),
        "P0751" => Some("Overdrive / Shift Solenoid A Performance"),
        "P0753" => Some("Transmission 3-4 / Shift Solenoid Circuit"),
        "P1281" => Some("Engine Is Cold Too Long (Thermostat / ECT)"),
        "P1282" => Some("Fuel Pump Relay Control Circuit"),
        "P1294" => Some("Target Idle Not Reached (Vacuum Leak / IAC)"),
        "P1296" => Some("No 5 Volts to MAP Sensor"),
        "P1297" => Some("No Change in MAP From Start to Run"),
        "P1388" => Some("Auto Shutdown (ASD) Relay Control Circuit"),
        "P1389" => Some("No ASD Relay Output Voltage at PCM"),
        "P1391" => Some("Intermittent Loss of CMP or CKP Signal (Classic XJ!)"),
        "P1489" => Some("High Speed Fan Control Relay Circuit"),
        "P1490" => Some("Low Speed Fan Control Relay Circuit"),
        "P1491" => Some("Radiator Fan Control Relay Circuit"),
        "P1494" => Some("Leak Detection Pump (LDP) Switch / Fault"),
        "P1495" => Some("Leak Detection Pump (LDP) Solenoid Circuit"),
        "P1496" => Some("5-Volt Supply Output Too Low (Shorted Sensor)"),
        "P1594" => Some("Charging System Voltage Too High"),
        "P1682" => Some("Charging System Voltage Too Low"),
        "P1694" => Some("No CCD Bus Messages Received From PCM"),
        "P1698" => Some("No CCD Bus Messages Received From TCM"),
        _ => None,
    }
}

/// Format bytes as space-separated uppercase hex (or `"(none)"` if empty).
pub fn hex_str<const N: usize>(data: &[u8]) -> String<N> {
    let mut out = String::new();
    if data.is_empty() {
        let _ = out.push_str("(none)");
        return out;
    }
    for (i, b) in data.iter().enumerate() {
        if i > 0 {
            let _ = out.push(' ');
        }
        let _ = write!(out, "{b:02X}");
    }
    out
}

/// Extract one or more checksum-validated ISO 9141-2 frames (`0x48 0x6B ...`) from a raw byte chunk.
pub fn extract_valid_frames(raw: &[u8]) -> FrameList {
    let mut frames = FrameList::new();
    let mut i = 0;
    let n = raw.len();

    while i + 5 <= n {
        if raw[i] == 0x48 && raw[i + 1] == 0x6B {
            let mut found = false;
            for end in (i + 5)..=n {
                let cand = &raw[i..end];
                let sum = cand[..cand.len() - 1]
                    .iter()
                    .fold(0u8, |acc, &b| acc.wrapping_add(b));
                if sum == cand[cand.len() - 1]
                    && (end == n || (end + 2 <= n && raw[end] == 0x48 && raw[end + 1] == 0x6B))
                {
                    let mut frame = Frame::new();
                    if frame.extend_from_slice(cand).is_ok() {
                        let _ = frames.push(frame);
                    }
                    i = end;
                    found = true;
                    break;
                }
            }
            if found {
                continue;
            }
        }
        i += 1;
    }
    frames
}

/// Decode OBD-II trouble codes from Mode `0x43` (stored) or `0x47` (pending) response frames.
pub fn decode_dtcs(frames: &[Frame], expected_mode: u8) -> Vec<DtcCode, 16> {
    let mut codes: Vec<DtcCode, 16> = Vec::new();
    for f in frames {
        if f.len() < 6 || f[3] != expected_mode {
            continue;
        }
        let data = &f[4..f.len() - 1];
        for &[b1, b2] in data.as_chunks::<2>().0 {
            if b1 == 0 && b2 == 0 {
                continue;
            }
            let prefix = DTC_PREFIX[((b1 >> 6) & 0x03) as usize];
            let d1 = (b1 >> 4) & 0x03;
            let d2 = b1 & 0x0F;
            let d3 = (b2 >> 4) & 0x0F;
            let d4 = b2 & 0x0F;
            let mut code = DtcCode::new();
            let _ = write!(code, "{prefix}{d1}{d2:X}{d3:X}{d4:X}");
            if !codes.iter().any(|c| c == &code) {
                let _ = codes.push(code);
            }
        }
    }
    codes
}

fn decode_fuel_status(val: u8) -> String<40> {
    let mut s = String::new();
    match val {
        0x01 => {
            let _ = s.push_str("Open Loop (Cold)");
        }
        0x02 => {
            let _ = s.push_str("Closed Loop (Using O2 Sensor)");
        }
        0x04 => {
            let _ = s.push_str("Open Loop (Load / Decel Cut)");
        }
        0x08 => {
            let _ = s.push_str("Open Loop (System Failure)");
        }
        0x10 => {
            let _ = s.push_str("Closed Loop (O2 Feedback Fault)");
        }
        _ => {
            let _ = write!(s, "Unknown (0x{val:02X})");
        }
    }
    s
}

/// Round `val` to `decimals` places without needing `libm`.
fn round_to(val: f32, scale: f32) -> f32 {
    let scaled = val * scale;
    let rounded = if scaled >= 0.0 {
        (scaled + 0.5) as i32 as f32
    } else {
        (scaled - 0.5) as i32 as f32
    };
    rounded / scale
}

/// Decode a Mode 01 OBD-II PID payload into label, formatted text, and optional numeric value.
pub fn decode_pid(pid: u8, data: &[u8]) -> Option<DecodedPid> {
    let &a = data.first()?;
    let b = data.get(1).copied().unwrap_or(0);
    let mut formatted: String<64> = String::new();

    match pid {
        0x01 => {
            let mil = if (a & 0x80) != 0 { "ON" } else { "OFF" };
            let count = a & 0x7F;
            let _ = write!(formatted, "MIL {mil} ({count} stored DTCs)");
            Some(DecodedPid {
                label: "MIL / DTC Count",
                formatted,
                numeric: Some(f32::from(count)),
            })
        }
        0x03 => {
            let status = decode_fuel_status(a);
            let _ = formatted.push_str(&status);
            Some(DecodedPid {
                label: "Fuel System Status",
                formatted,
                numeric: Some(f32::from(a)),
            })
        }
        0x04 => {
            let v = f32::from(a) * 100.0 / 255.0;
            let _ = write!(formatted, "{v:.1} %");
            Some(DecodedPid {
                label: "Engine Load",
                formatted,
                numeric: Some(round_to(v, 10.0)),
            })
        }
        0x05 => {
            let c = i16::from(a) - 40;
            let f = f32::from(c) * 9.0 / 5.0 + 32.0;
            let _ = write!(formatted, "{c} C ({f:.0} F)");
            Some(DecodedPid {
                label: "Coolant Temp (ECT)",
                formatted,
                numeric: Some(f32::from(c)),
            })
        }
        0x06 => {
            let v = (f32::from(a) - 128.0) * 100.0 / 128.0;
            let _ = write!(formatted, "{v:+.1} %");
            Some(DecodedPid {
                label: "Short Term Fuel Trim B1",
                formatted,
                numeric: Some(round_to(v, 10.0)),
            })
        }
        0x07 => {
            let v = (f32::from(a) - 128.0) * 100.0 / 128.0;
            let _ = write!(formatted, "{v:+.1} %");
            Some(DecodedPid {
                label: "Long Term Fuel Trim B1",
                formatted,
                numeric: Some(round_to(v, 10.0)),
            })
        }
        0x0B => {
            let inhg = f32::from(a) * 0.2953;
            let _ = write!(formatted, "{a} kPa ({inhg:.1} inHg)");
            Some(DecodedPid {
                label: "Intake Manifold (MAP)",
                formatted,
                numeric: Some(f32::from(a)),
            })
        }
        0x0C if data.len() >= 2 => {
            let rpm = f32::from(u16::from_be_bytes([a, b])) / 4.0;
            let _ = write!(formatted, "{rpm:.0} rpm");
            Some(DecodedPid {
                label: "Engine RPM",
                formatted,
                numeric: Some(round_to(rpm, 10.0)),
            })
        }
        0x0D => {
            let mph = f32::from(a) * 0.621_371;
            let _ = write!(formatted, "{a} km/h ({mph:.1} mph)");
            Some(DecodedPid {
                label: "Vehicle Speed",
                formatted,
                numeric: Some(f32::from(a)),
            })
        }
        0x0E => {
            let deg = f32::from(a) / 2.0 - 64.0;
            let _ = write!(formatted, "{deg:+.1} deg BTDC");
            Some(DecodedPid {
                label: "Timing Advance",
                formatted,
                numeric: Some(round_to(deg, 10.0)),
            })
        }
        0x0F => {
            let c = i16::from(a) - 40;
            let f = f32::from(c) * 9.0 / 5.0 + 32.0;
            let _ = write!(formatted, "{c} C ({f:.0} F)");
            Some(DecodedPid {
                label: "Intake Air Temp (IAT)",
                formatted,
                numeric: Some(f32::from(c)),
            })
        }
        0x11 => {
            let v = f32::from(a) * 100.0 / 255.0;
            let _ = write!(formatted, "{v:.1} %");
            Some(DecodedPid {
                label: "Throttle Position (TPS)",
                formatted,
                numeric: Some(round_to(v, 10.0)),
            })
        }
        0x14 if data.len() >= 2 => {
            let v = f32::from(a) / 200.0;
            if b == 0xFF {
                let _ = write!(formatted, "{v:.3} V (STFT N/A)");
            } else {
                let stft = (f32::from(b) - 128.0) * 100.0 / 128.0;
                let _ = write!(formatted, "{v:.3} V (STFT {stft:+.1}%)");
            }
            Some(DecodedPid {
                label: "O2 B1S1 (Upstream)",
                formatted,
                numeric: Some(round_to(v, 1000.0)),
            })
        }
        0x15 if data.len() >= 2 => {
            let v = f32::from(a) / 200.0;
            if b == 0xFF {
                let _ = write!(formatted, "{v:.3} V (STFT N/A)");
            } else {
                let stft = (f32::from(b) - 128.0) * 100.0 / 128.0;
                let _ = write!(formatted, "{v:.3} V (STFT {stft:+.1}%)");
            }
            Some(DecodedPid {
                label: "O2 B1S2 (Downstream)",
                formatted,
                numeric: Some(round_to(v, 1000.0)),
            })
        }
        0x42 if data.len() >= 2 => {
            let v = f32::from(u16::from_be_bytes([a, b])) / 1000.0;
            let _ = write!(formatted, "{v:.2} V");
            Some(DecodedPid {
                label: "PCM Battery Voltage",
                formatted,
                numeric: Some(round_to(v, 100.0)),
            })
        }
        _ => {
            let hex = hex_str::<64>(data);
            let _ = formatted.push_str(&hex);
            Some(DecodedPid {
                label: "Raw PID",
                formatted,
                numeric: None,
            })
        }
    }
}
