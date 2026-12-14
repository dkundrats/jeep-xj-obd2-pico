use core::fmt::{self, Write as _};

use embassy_rp::peripherals::USB;
use embassy_rp::usb::Driver;
use embassy_sync::blocking_mutex::raw::CriticalSectionRawMutex;
use embassy_sync::channel::Channel;
use embassy_usb::class::cdc_acm::{Receiver, Sender};
use heapless::String;

/// Incoming USB serial keystrokes from the host terminal.
pub static USB_RX_CHANNEL: Channel<CriticalSectionRawMutex, u8, 32> = Channel::new();

#[embassy_executor::task]
pub async fn usb_rx_task(mut rx: Receiver<'static, Driver<'static, USB>>) -> ! {
    let mut buf = [0u8; 64];
    loop {
        rx.wait_connection().await;
        while let Ok(n) = rx.read_packet(&mut buf).await {
            for &byte in &buf[..n] {
                // Drop oldest if buffer is full so Ctrl-C is never blocked
                if USB_RX_CHANNEL.try_send(byte).is_err() {
                    let _ = USB_RX_CHANNEL.try_receive();
                    let _ = USB_RX_CHANNEL.try_send(byte);
                }
            }
        }
    }
}

/// Ergonomic USB CDC serial console for writing lines and reading menu keys.
pub struct Console {
    tx: Sender<'static, Driver<'static, USB>>,
}

impl Console {
    pub fn new(tx: Sender<'static, Driver<'static, USB>>) -> Self {
        Self { tx }
    }

    pub async fn wait_connection(&mut self) {
        self.tx.wait_connection().await;
    }

    /// Write raw text over USB CDC in 64-byte packets.
    pub async fn write_str(&mut self, text: &str) {
        let bytes = text.as_bytes();
        if bytes.is_empty() {
            return;
        }
        for chunk in bytes.chunks(64) {
            if self.tx.write_packet(chunk).await.is_err() {
                return;
            }
        }
        // Send a zero-length packet if length is an exact multiple of 64 bytes
        // so the host USB stack flushes immediately.
        if bytes.len().is_multiple_of(64) {
            let _ = self.tx.write_packet(&[]).await;
        }
    }

    /// Write a line ending with `\r\n` (required when host terminal is in raw mode).
    pub async fn writeln(&mut self, text: &str) {
        self.write_str(text).await;
        self.write_str("\r\n").await;
    }

    /// Format arguments into a stack buffer and write with `\r\n`.
    pub async fn write_fmt_line(&mut self, args: fmt::Arguments<'_>) {
        let mut buf: String<256> = String::new();
        let _ = buf.write_fmt(args);
        self.writeln(&buf).await;
    }

    /// Discard any queued keystrokes before starting an operation.
    pub fn drain_input(&self) {
        while USB_RX_CHANNEL.try_receive().is_ok() {}
    }

    /// Non-blocking check for Ctrl-C (`0x03`) pressed in the host terminal.
    pub fn ctrl_c_pressed(&self) -> bool {
        while let Ok(b) = USB_RX_CHANNEL.try_receive() {
            if b == 0x03 {
                return true;
            }
        }
        false
    }

    /// Wait for a single non-whitespace menu key and echo it back.
    pub async fn read_menu_key(&mut self) -> u8 {
        loop {
            let b = USB_RX_CHANNEL.receive().await;
            if matches!(b, b'\r' | b'\n' | b' ' | b'\t') {
                continue;
            }
            if b.is_ascii_graphic() {
                let s = [b];
                if let Ok(ch) = core::str::from_utf8(&s) {
                    self.writeln(ch).await;
                }
            }
            return b.to_ascii_lowercase();
        }
    }
}

/// Format and print a line over USB serial with `\r\n`.
#[macro_export]
macro_rules! uprintln {
    ($console:expr) => {
        $console.writeln("").await
    };
    ($console:expr, $($arg:tt)*) => {
        $console.write_fmt_line(format_args!($($arg)*)).await
    };
}
