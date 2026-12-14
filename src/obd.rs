const TX_PIN_NUM: u8 = 0; // GP0 (Physical Pin 1)
const RX_PIN_NUM: u8 = 1; // GP1 (Physical Pin 2)
const DTC_PREFIX: [char; 4] = ['P', 'C', 'B', 'U'];

const LIVE_PIDS_PRIORITY: [u32; 14] = [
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

fn dtc_code(code: &str) -> Option<&'static str> {
    match code {
        // Common 1998 Jeep Cherokee XJ / Chrysler JTEC Trouble Codes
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
    }
}

fn hex_str(data: &[u8]) -> String {
    if data.is_empty() {
        return "(none)".into();
    }
    data.iter()
        .map(|b| format!("{b:02X}"))
        .collect::<Vec<_>>()
        .join(" ")
}
struct PickKLine<U> {
    /// ISO 9141-2 K-Line driver for Raspberry Pi Pico / Pico 2.
    debug: bool,
    uart: Option<U>,
    key_bytes: (u8, u8),
}

impl<U> PickKLine<U> {
    fn log(&self, msg: &str) {
        if self.debug {
            println!("[DEBUG]: {msg}");
        }
    }
}
