#![no_std]
#![no_main]

mod console;
mod kline;
mod obd;

use core::fmt::Write as _;

use embassy_executor::Spawner;
use embassy_rp::bind_interrupts;
use embassy_rp::peripherals::USB;
use embassy_rp::usb::{Driver, InterruptHandler as UsbInterruptHandler};
use embassy_time::Timer;
use embassy_usb::class::cdc_acm::{CdcAcmClass, State};
use embassy_usb::{Builder, Config, UsbDevice};
use heapless::{String, Vec};
use panic_halt as _;
use static_cell::StaticCell;

use crate::console::{Console, usb_rx_task};
use crate::kline::PicoKLine;
use crate::obd::{
    DtcCode, FALLBACK_POLL_PIDS, LIVE_PIDS_PRIORITY, decode_dtcs, decode_pid, dtc_code, hex_str,
};

bind_interrupts!(struct Irqs {
    USBCTRL_IRQ => UsbInterruptHandler<USB>;
});

#[embassy_executor::task]
async fn usb_task(mut usb: UsbDevice<'static, Driver<'static, USB>>) -> ! {
    usb.run().await
}

struct PidStat {
    pid: u8,
    label: &'static str,
    latest: String<64>,
    min: Option<f32>,
    max: Option<f32>,
}

async fn run_selftest(kline: &mut PicoKLine, console: &mut Console) {
    uprintln!(console);
    uprintln!(console, "=== Raspberry Pi Pico + Breadboard Desk Self-Test ===");
    uprintln!(console, "Make sure:");
    uprintln!(console, "  1) NO Jeep wires are connected");
    uprintln!(console, "  2) 2K resistor (30b -> Blue -) is temporarily pulled out");
    uprintln!(console, "  3) Temporary wire connects Left Red (+) 3.3V -> 24j");
    uprintln!(console);

    kline.set_debug(false);
    let mut session = kline.open_uart();

    let patterns: [&[u8]; 3] = [
        &[0x55],
        &[0xAA],
        &[0x68, 0x6A, 0xF1, 0x01, 0x0C, 0xD0],
    ];

    let mut all_ok = true;
    for pat in patterns {
        session.flush_rx();
        let mut rx: Vec<u8, 16> = Vec::new();
        for &b in pat {
            session.write_byte(b);
            let got: Vec<u8, 1> = session.read_exact(1, 50).await;
            let _ = rx.extend_from_slice(&got);
            Timer::after_millis(5).await;
        }
        let ok = rx.as_slice() == pat;
        let tx_hex = hex_str::<32>(pat);
        let rx_hex = hex_str::<32>(&rx);
        let status = if ok { "OK" } else { "MISMATCH" };
        uprintln!(console, "  TX: {tx_hex:20} -> RX: {rx_hex:20} [{status}]");
        if !ok {
            all_ok = false;
        }
    }

    uprintln!(console);
    if all_ok {
        uprintln!(console, "[PASS] Your breadboard wiring and Pico UART work perfectly!");
        uprintln!(console);
        uprintln!(console, "IMPORTANT BEFORE GOING TO THE JEEP:");
        uprintln!(console, "  1) REMOVE the temporary wire from Left Red (+) to 24j!");
        uprintln!(console, "  2) PLUG BACK IN the 2K resistor from 30b to Left Blue (-)!");
    } else {
        uprintln!(console, "[FAIL] RX did not match TX. Check:");
        uprintln!(console, "  - Both PN2222 transistors have FLAT side facing LEFT");
        uprintln!(
            console,
            "  - Temporary wire is in Left Red (+) -> 24j, and 2K resistor is pulled out"
        );
        uprintln!(
            console,
            "  - Wires 1a->21a, 2a->30a, 3a->Blue(-), 5j->Red(+), 24d->27d, 28d->28f, 30f->30e"
        );
    }
}

async fn run_jeep_diagnostic(
    kline: &mut PicoKLine,
    console: &mut Console,
    debug: bool,
    num_samples: u32,
) {
    uprintln!(console);
    uprintln!(console, "=== 1998 Jeep Cherokee (XJ) Diagnostic Reader ===");
    uprintln!(
        console,
        "Make sure the 2K resistor is plugged into 30b -> Blue (-) and Jeep key is ON!"
    );
    uprintln!(console);

    kline.set_debug(debug);
    console.drain_input();

    let mut key_bytes: (u8, u8) = (0, 0);
    let mut mil_summary: String<64> = String::new();
    let _ = mil_summary.push_str("Unavailable");
    let mut stored_dtcs: Vec<DtcCode, 16> = Vec::new();
    let mut pending_dtcs: Vec<DtcCode, 16> = Vec::new();
    let mut supported: Vec<u8, 96> = Vec::new();
    let mut poll_pids: Vec<u8, 16> = Vec::new();
    let mut stats: Vec<PidStat, 16> = Vec::new();
    let mut samples_taken: u32 = 0;
    let mut initial_done = false;
    let mut stopped_by_user = false;

    'outer: while samples_taken < num_samples && !stopped_by_user {
        let retries: u8 = if initial_done { 2 } else { 3 };
        let mut connected = false;

        for attempt in 1..=retries {
            if console.ctrl_c_pressed() {
                uprintln!(console);
                uprintln!(console, "Stopped by user.");
                if !initial_done {
                    return;
                }
                break 'outer;
            }

            uprintln!(
                console,
                "Initializing ISO 9141-2 (5-baud wakeup 0x33, attempt {attempt}/{retries})..."
            );
            kline.send_5baud_0x33().await;
            let mut session = kline.open_uart();

            if !session.handshake(console).await {
                drop(session);
                if attempt < retries {
                    Timer::after_millis(2500).await;
                }
                continue;
            }

            connected = true;
            key_bytes = session.key_bytes;

            // First connection: read MIL, Stored DTCs, Pending DTCs, and Supported PIDs
            if !initial_done {
                for f in session.request(console, &[0x01, 0x01]).await {
                    if f.len() >= 9
                        && f[3] == 0x41
                        && f[4] == 0x01
                        && let Some(dec) = decode_pid(0x01, &f[5..f.len() - 1])
                    {
                        mil_summary = dec.formatted;
                        break;
                    }
                }

                uprintln!(console, "Reading Stored Trouble Codes (Mode 03)...");
                stored_dtcs = decode_dtcs(&session.request(console, &[0x03]).await, 0x43);
                print_dtc_inline(console, "  Stored DTCs", &stored_dtcs).await;

                uprintln!(console, "Reading Pending Trouble Codes (Mode 07)...");
                pending_dtcs = decode_dtcs(&session.request(console, &[0x07]).await, 0x47);
                print_dtc_inline(console, "  Pending DTCs", &pending_dtcs).await;

                uprintln!(console, "Discovering supported live sensors...");
                supported = session.discover_supported_pids(console).await;
                poll_pids.clear();
                for &p in &LIVE_PIDS_PRIORITY {
                    if supported.contains(&p) {
                        let _ = poll_pids.push(p);
                    }
                }
                if poll_pids.is_empty() {
                    let _ = poll_pids.extend_from_slice(&FALLBACK_POLL_PIDS);
                }

                uprintln!(console);
                uprintln!(
                    console,
                    "Streaming {num_samples} live samples (press Ctrl+C anytime to print summary)..."
                );
                uprintln!(console);
                initial_done = true;
            }

            // Live polling loop while this UART session stays healthy
            let mut lost_pcm = false;
            while samples_taken < num_samples {
                if console.ctrl_c_pressed() {
                    uprintln!(console);
                    uprintln!(console, "Stopped by user.");
                    stopped_by_user = true;
                    break;
                }

                samples_taken += 1;
                let mut got_any = false;
                uprintln!(console, "--- Sample #{samples_taken} ---");

                for &pid in &poll_pids {
                    if console.ctrl_c_pressed() {
                        uprintln!(console);
                        uprintln!(console, "Stopped by user.");
                        stopped_by_user = true;
                        break;
                    }

                    for f in session.request(console, &[0x01, pid]).await {
                        if f.len() >= 6
                            && f[3] == 0x41
                            && f[4] == pid
                            && let Some(dec) = decode_pid(pid, &f[5..f.len() - 1])
                        {
                            got_any = true;
                            uprintln!(console, "  {:25}: {}", dec.label, dec.formatted);
                            update_pid_stat(&mut stats, pid, dec.label, dec.formatted, dec.numeric);
                            break;
                        }
                    }
                }

                if stopped_by_user {
                    break;
                }

                if !got_any {
                    uprintln!(console, "  [WARN] Lost PCM reply, re-initializing...");
                    lost_pcm = true;
                    break;
                }
            }

            // Exit the retry loop: either we finished, user hit Ctrl-C, or we're
            // re-entering `'outer` to re-initialize after `session` drops.
            if !lost_pcm {
                break 'outer;
            }
            break;
        }

        if !connected {
            if !initial_done {
                uprintln!(console);
                uprintln!(console, "Could not connect to Jeep PCM.");
                uprintln!(
                    console,
                    "Check: (1) Ignition key ON, (2) Jeep Pin 16 has +12V, (3) Desk Self-Test passed."
                );
                return;
            }
            // Lost connection during live streaming and reconnect failed: print partial report
            break;
        }
    }

    // --- Print Diagnostic Report ---
    uprintln!(console);
    uprintln!(
        console,
        "===================================================================="
    );
    uprintln!(
        console,
        "1998 JEEP CHEROKEE (XJ) OBD-II DIAGNOSTIC REPORT (COPY/PASTE THIS)"
    );
    uprintln!(
        console,
        "Protocol : ISO 9141-2 (Key Bytes: 0x{:02X} 0x{:02X})",
        key_bytes.0,
        key_bytes.1
    );
    uprintln!(console, "MIL Info : {mil_summary}");
    uprintln!(
        console,
        "===================================================================="
    );

    uprintln!(console);
    uprintln!(console, "--- STORED TROUBLE CODES (Mode 03) ---");
    print_dtc_report(console, &stored_dtcs).await;

    uprintln!(console);
    uprintln!(console, "--- PENDING TROUBLE CODES (Mode 07) ---");
    print_dtc_report(console, &pending_dtcs).await;

    uprintln!(console);
    uprintln!(console, "--- LIVE SENSOR SNAPSHOT ({samples_taken} samples) ---");
    for &pid in &poll_pids {
        if let Some(st) = stats.iter().find(|s| s.pid == pid) {
            if let (Some(mn), Some(mx)) = (st.min, st.max)
                && pid != 0x03
            {
                uprintln!(
                    console,
                    "  {:25}: {}  [min={mn:.2}, max={mx:.2}]",
                    st.label,
                    st.latest
                );
            } else {
                uprintln!(console, "  {:25}: {}", st.label, st.latest);
            }
        }
    }

    uprintln!(console);
    let mut sup_line: String<256> = String::new();
    let _ = sup_line.push_str("Supported PIDs: ");
    for (i, &p) in supported.iter().enumerate() {
        if i > 0 {
            let _ = sup_line.push_str(", ");
        }
        let _ = write!(sup_line, "0x{p:02X}");
    }
    console.writeln(&sup_line).await;
    uprintln!(
        console,
        "===================================================================="
    );
}

fn update_pid_stat(
    stats: &mut Vec<PidStat, 16>,
    pid: u8,
    label: &'static str,
    formatted: String<64>,
    numeric: Option<f32>,
) {
    if let Some(st) = stats.iter_mut().find(|s| s.pid == pid) {
        st.latest = formatted;
        if let Some(val) = numeric {
            st.min = Some(st.min.map_or(val, |m| if val < m { val } else { m }));
            st.max = Some(st.max.map_or(val, |m| if val > m { val } else { m }));
        }
    } else {
        let _ = stats.push(PidStat {
            pid,
            label,
            latest: formatted,
            min: numeric,
            max: numeric,
        });
    }
}

async fn print_dtc_inline(console: &mut Console, heading: &str, dtcs: &[DtcCode]) {
    if dtcs.is_empty() {
        uprintln!(console, "{heading}: None");
        return;
    }
    let mut line: String<160> = String::new();
    let _ = write!(line, "{heading}: ");
    for (i, c) in dtcs.iter().enumerate() {
        if i > 0 {
            let _ = line.push_str(", ");
        }
        let _ = line.push_str(c);
    }
    console.writeln(&line).await;
}

async fn print_dtc_report(console: &mut Console, dtcs: &[DtcCode]) {
    if dtcs.is_empty() {
        uprintln!(console, "  None");
        return;
    }
    for code in dtcs {
        let desc = dtc_code(code).unwrap_or("Standard OBD-II DTC");
        uprintln!(console, "  {code} : {desc}");
    }
}

async fn print_menu(console: &mut Console) {
    uprintln!(console);
    uprintln!(console, "===========================================");
    uprintln!(console, " 1998 Jeep Cherokee XJ -- Pico OBD-II");
    uprintln!(console, "===========================================");
    uprintln!(console, "  1) Desk Self-Test (BEFORE connecting Jeep)");
    uprintln!(console, "  2) Read Jeep Codes + Live Data (10 samples)");
    uprintln!(console, "  3) Read Jeep Codes + Live Data (Debug Hex)");
    uprintln!(console, "  4) Continuous Live Stream (until Ctrl+C)");
    uprintln!(console, "  q) Reprint Menu");
    console.write_str("\r\nSelect option [1/2/3/4/q]: ").await;
}

#[embassy_executor::main]
async fn main(spawner: Spawner) {
    let p = embassy_rp::init(Default::default());

    // USB CDC ACM serial (appears as /dev/ttyACM* on host)
    let driver = Driver::new(p.USB, Irqs);

    let mut config = Config::new(0x2e8a, 0x000a);
    config.manufacturer = Some("Jeep XJ OBD");
    config.product = Some("Pico ISO 9141-2 Reader");
    config.serial_number = Some("JEEP-XJ-98");
    config.max_power = 100;
    config.max_packet_size_0 = 64;

    static CONFIG_DESC: StaticCell<[u8; 256]> = StaticCell::new();
    static BOS_DESC: StaticCell<[u8; 256]> = StaticCell::new();
    static CONTROL_BUF: StaticCell<[u8; 64]> = StaticCell::new();
    static CDC_STATE: StaticCell<State> = StaticCell::new();

    let mut builder = Builder::new(
        driver,
        config,
        CONFIG_DESC.init([0; 256]),
        BOS_DESC.init([0; 256]),
        &mut [],
        CONTROL_BUF.init([0; 64]),
    );

    let serial = CdcAcmClass::new(&mut builder, CDC_STATE.init(State::new()), 64);
    let usb = builder.build();
    let (usb_tx, usb_rx) = serial.split();

    spawner.spawn(usb_task(usb).unwrap());
    spawner.spawn(usb_rx_task(usb_rx).unwrap());

    let mut console = Console::new(usb_tx);

    // ISO 9141-2 K-Line on UART0: GP0 (Pin 1, TX) & GP1 (Pin 2, RX)
    let mut kline = PicoKLine::new(p.UART0, p.PIN_0, p.PIN_1, false);

    loop {
        // Wait until host CLI opens /dev/ttyACM* and asserts DTR
        console.wait_connection().await;
        Timer::after_millis(100).await;
        console.drain_input();

        print_menu(&mut console).await;
        let choice = console.read_menu_key().await;

        match choice {
            b'1' => run_selftest(&mut kline, &mut console).await,
            b'2' => run_jeep_diagnostic(&mut kline, &mut console, false, 10).await,
            b'3' => run_jeep_diagnostic(&mut kline, &mut console, true, 5).await,
            b'4' => run_jeep_diagnostic(&mut kline, &mut console, false, 999_999).await,
            b'q' => uprintln!(console, "Bye! (Press Ctrl-] in host CLI to disconnect.)"),
            _ => uprintln!(console, "Invalid option. Enter 1, 2, 3, 4, or q."),
        }
    }
}
