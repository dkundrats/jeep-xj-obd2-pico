use core::fmt;

use embassy_rp::Peri;
use embassy_rp::gpio::{Level, Output};
use embassy_rp::peripherals::{PIN_0, PIN_1, UART0};
use embassy_rp::uart::{Blocking, Config as UartConfig, DataBits, Parity, StopBits, Uart};
use embassy_time::{Duration, Instant, Timer};
use embedded_hal_nb::serial::Read as NbRead;
use heapless::Vec;

use crate::console::Console;
use crate::obd::{FrameList, extract_valid_frames, hex_str};
use crate::uprintln;

/// ISO 9141-2 K-Line driver for Raspberry Pi Pico 2 (RP2350).
///
/// Owns `UART0`, `GP0` (TX), and `GP1` (RX) so it can cleanly switch `GP0`
/// between GPIO bit-banging (5-baud `0x33` wakeup) and 10,400-baud hardware
/// UART without peripheral ownership conflicts.
pub struct PicoKLine {
    uart_peri: Peri<'static, UART0>,
    tx_pin: Peri<'static, PIN_0>,
    rx_pin: Peri<'static, PIN_1>,
    debug: bool,
}

/// Active 10,400-baud UART session borrowed from [`PicoKLine`].
///
/// Keeping this alive across requests prevents re-initializing `UART0` (and
/// glitching the K-Line) between OBD-II commands. Dropping it releases `GP0`
/// so [`PicoKLine::send_5baud_0x33`] can run again on re-init.
pub struct KLineSession<'a> {
    uart: Uart<'a, Blocking>,
    debug: bool,
    pub key_bytes: (u8, u8),
}

impl PicoKLine {
    pub fn new(
        uart_peri: Peri<'static, UART0>,
        tx_pin: Peri<'static, PIN_0>,
        rx_pin: Peri<'static, PIN_1>,
        debug: bool,
    ) -> Self {
        Self {
            uart_peri,
            tx_pin,
            rx_pin,
            debug,
        }
    }

    pub fn set_debug(&mut self, debug: bool) {
        self.debug = debug;
    }

    /// Bit-bang `0x33` at exactly 5 baud (200 ms per bit, 8N1, LSB first) on GP0.
    pub async fn send_5baud_0x33(&mut self) {
        let mut tx = Output::new(self.tx_pin.reborrow(), Level::High);

        // W5: keep bus idle HIGH before init
        Timer::after_millis(350).await;

        // 0x33 = 0b0011_0011 -> Start(0), 1, 1, 0, 0, 1, 1, 0, 0, Stop(1)
        const BITS: [Level; 10] = [
            Level::Low,  // Start
            Level::High, // bit 0
            Level::High, // bit 1
            Level::Low,  // bit 2
            Level::Low,  // bit 3
            Level::High, // bit 4
            Level::High, // bit 5
            Level::Low,  // bit 6
            Level::Low,  // bit 7
            Level::High, // Stop
        ];

        let mut next_edge = Instant::now();
        for level in BITS {
            tx.set_level(level);
            next_edge += Duration::from_millis(200);
            Timer::at(next_edge).await;
        }
        tx.set_high();
    }

    /// Open hardware `UART0` at 10,400 baud 8N1 on GP0 (TX) / GP1 (RX).
    pub fn open_uart(&mut self) -> KLineSession<'_> {
        let mut cfg = UartConfig::default();
        cfg.baudrate = 10_400;
        cfg.data_bits = DataBits::DataBits8;
        cfg.stop_bits = StopBits::STOP1;
        cfg.parity = Parity::ParityNone;

        let uart = Uart::new_blocking(
            self.uart_peri.reborrow(),
            self.tx_pin.reborrow(),
            self.rx_pin.reborrow(),
            cfg,
        );
        let mut session = KLineSession {
            uart,
            debug: self.debug,
            key_bytes: (0, 0),
        };
        session.flush_rx();
        session
    }
}

impl KLineSession<'_> {
    async fn log(&self, console: &mut Console, args: fmt::Arguments<'_>) {
        if self.debug {
            uprintln!(console, "[DEBUG] {args}");
        }
    }

    /// Drain any unread bytes sitting in the RP2350 hardware RX FIFO.
    pub fn flush_rx(&mut self) {
        while let Ok(_) | Err(nb::Error::Other(_)) = NbRead::read(&mut self.uart) {}
    }

    /// Transmit a single byte and wait for the TX shift register to finish.
    pub fn write_byte(&mut self, byte: u8) {
        let _ = self.uart.blocking_write(&[byte]);
        let _ = self.uart.blocking_flush();
    }

    /// Read up to `count` bytes, giving up after `timeout_ms`.
    pub async fn read_exact<const N: usize>(&mut self, count: usize, timeout_ms: u64) -> Vec<u8, N> {
        let target = count.min(N);
        let mut out = Vec::new();
        let deadline = Instant::now() + Duration::from_millis(timeout_ms);

        while out.len() < target && Instant::now() < deadline {
            match NbRead::read(&mut self.uart) {
                Ok(b) => {
                    let _ = out.push(b);
                }
                Err(nb::Error::Other(_)) => {
                    // Ignore transient framing/break noise on K-Line
                }
                Err(nb::Error::WouldBlock) => {
                    Timer::after_millis(1).await;
                }
            }
        }
        out
    }

    /// Wait up to `first_timeout_ms` for the first byte, then keep reading
    /// until `inter_byte_ms` of bus silence.
    pub async fn read_frame_chunk(
        &mut self,
        first_timeout_ms: u64,
        inter_byte_ms: u64,
    ) -> Vec<u8, 128> {
        let mut out = Vec::new();
        let first_deadline = Instant::now() + Duration::from_millis(first_timeout_ms);

        // Wait for first byte
        while Instant::now() < first_deadline {
            match NbRead::read(&mut self.uart) {
                Ok(b) => {
                    let _ = out.push(b);
                    break;
                }
                Err(nb::Error::Other(_)) => {}
                Err(nb::Error::WouldBlock) => {
                    Timer::after_millis(1).await;
                }
            }
        }
        if out.is_empty() {
            return out;
        }

        // Read until `inter_byte_ms` of silence
        let mut last_rx = Instant::now();
        let silence = Duration::from_millis(inter_byte_ms);
        while Instant::now().saturating_duration_since(last_rx) < silence && !out.is_full() {
            match NbRead::read(&mut self.uart) {
                Ok(b) => {
                    let _ = out.push(b);
                    last_rx = Instant::now();
                }
                Err(nb::Error::Other(_)) => {}
                Err(nb::Error::WouldBlock) => {
                    Timer::after_millis(1).await;
                }
            }
        }
        out
    }

    /// Complete the ISO 9141-2 handshake immediately after `send_5baud_0x33()`.
    pub async fn handshake(&mut self, console: &mut Console) -> bool {
        Timer::after_millis(5).await;
        self.flush_rx();

        // Wait for sync byte 0x55 (W1 = 60..300 ms; skip stray 0x00)
        let mut sync_ok = false;
        let deadline = Instant::now() + Duration::from_millis(600);
        while Instant::now() < deadline {
            let rem_ms = deadline
                .saturating_duration_since(Instant::now())
                .as_millis()
                .max(10);
            let b: Vec<u8, 1> = self.read_exact(1, rem_ms).await;
            let Some(&byte) = b.first() else {
                break;
            };
            self.log(console, format_args!("Init RX byte: 0x{byte:02X}"))
                .await;
            if byte == 0x55 {
                sync_ok = true;
                break;
            }
        }

        if !sync_ok {
            uprintln!(
                console,
                "  No 0x55 sync byte from PCM (check ignition key ON & wiring)."
            );
            return false;
        }

        let kw: Vec<u8, 2> = self.read_exact(2, 150).await;
        if kw.len() < 2 {
            let kw_hex = hex_str::<16>(&kw);
            uprintln!(console, "  Got 0x55 sync, but incomplete key bytes: {kw_hex}");
            return false;
        }

        let (kw1, kw2) = (kw[0], kw[1]);
        self.key_bytes = (kw1, kw2);
        self.log(
            console,
            format_args!("Sync 0x55, KW1=0x{kw1:02X}, KW2=0x{kw2:02X}"),
        )
        .await;

        // W4: wait 30 ms, send inverted KW2
        Timer::after_millis(30).await;
        let inv_kw2 = !kw2;
        self.log(console, format_args!("TX ~KW2 = 0x{inv_kw2:02X}"))
            .await;
        self.write_byte(inv_kw2);

        // Consume half-duplex local echo
        let echo: Vec<u8, 1> = self.read_exact(1, 50).await;
        let echo_hex = hex_str::<16>(&echo);
        self.log(console, format_args!("Echo ~KW2: {echo_hex}"))
            .await;

        // Expect ~0x33 == 0xCC from Jeep PCM
        let ack: Vec<u8, 1> = self.read_exact(1, 200).await;
        let ack_hex = hex_str::<16>(&ack);
        self.log(console, format_args!("ECU ack: {ack_hex}")).await;

        if ack.first() == Some(&0xCC) {
            uprintln!(
                console,
                "  Connected to 1998 Jeep PCM! (Key Bytes: 0x{kw1:02X} 0x{kw2:02X})"
            );
            Timer::after_millis(60).await; // P3 delay
            true
        } else {
            uprintln!(
                console,
                "  Handshake incomplete (expected 0xCC, got {ack_hex})."
            );
            false
        }
    }

    /// Send an ISO 9141-2 OBD-II request and return all checksum-validated ECU response frames.
    pub async fn request(&mut self, console: &mut Console, payload: &[u8]) -> FrameList {
        // Frame: [0x68, 0x6A, 0xF1, ...payload, checksum]
        let mut raw_req: Vec<u8, 16> = Vec::new();
        let _ = raw_req.extend_from_slice(&[0x68, 0x6A, 0xF1]);
        let _ = raw_req.extend_from_slice(payload);
        let checksum = raw_req.iter().fold(0u8, |acc, &b| acc.wrapping_add(b));
        let _ = raw_req.push(checksum);

        let tx_hex = hex_str::<64>(&raw_req);
        self.log(console, format_args!("TX: {tx_hex}")).await;

        self.flush_rx();

        // Transmit byte-by-byte with 5 ms P4 spacing (required by Chrysler JTEC PCMs)
        for (idx, &b) in raw_req.iter().enumerate() {
            self.write_byte(b);
            let echo: Vec<u8, 1> = self.read_exact(1, 30).await;
            if echo.first() != Some(&b) {
                let echo_hex = hex_str::<16>(&echo);
                self.log(
                    console,
                    format_args!("  Echo mismatch at {idx}: sent 0x{b:02X}, got {echo_hex}"),
                )
                .await;
            }
            if idx + 1 < raw_req.len() {
                Timer::after_millis(5).await;
            }
        }

        let mut responses = FrameList::new();
        loop {
            let first_timeout = if responses.is_empty() { 350 } else { 120 };
            let chunk = self.read_frame_chunk(first_timeout, 30).await;
            if chunk.is_empty() {
                break;
            }
            let rx_hex = hex_str::<192>(&chunk);
            self.log(console, format_args!("RX raw: {rx_hex}")).await;

            for frame in extract_valid_frames(&chunk) {
                if responses.push(frame).is_err() {
                    break;
                }
            }
        }

        Timer::after_millis(60).await; // P3 inter-message delay
        responses
    }

    /// Query Mode 01 supported PID bitmasks (0x00, 0x20, 0x40).
    pub async fn discover_supported_pids(&mut self, console: &mut Console) -> Vec<u8, 96> {
        let mut supported = Vec::new();
        for base in [0x00u8, 0x20, 0x40] {
            let frames = self.request(console, &[0x01, base]).await;
            let mut mask: u32 = 0;
            for f in &frames {
                if f.len() >= 10 && f[3] == 0x41 && f[4] == base {
                    mask |= u32::from_be_bytes([f[5], f[6], f[7], f[8]]);
                }
            }
            if mask == 0 {
                break;
            }
            for bit in 1u8..=32 {
                if (mask & (1u32 << (32 - bit))) != 0 {
                    let _ = supported.push(base + bit);
                }
            }
            if (mask & 1) == 0 {
                break;
            }
        }
        supported
    }
}
