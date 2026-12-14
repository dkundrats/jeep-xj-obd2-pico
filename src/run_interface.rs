use std::fs::{self, OpenOptions};
use std::io::{self, Read, Write};
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::thread;
use std::time::Duration;

use clap::Parser;
use serialport::{ClearBuffer, SerialPort};

#[derive(Parser, Debug)]
#[command(version, about = "CLI Interface for Rust Pico")]
struct Args {
    #[arg(long)]
    port: Option<String>,
}
struct RawModeGuard;

impl RawModeGuard {
    fn enter() -> io::Result<Self> {
        crossterm::terminal::enable_raw_mode()?;
        Ok(Self)
    }
}

impl Drop for RawModeGuard {
    fn drop(&mut self) {
        let _ = crossterm::terminal::disable_raw_mode();
    }
}

fn find_pico_port(requested: Option<String>) -> Result<String, String> {
    if let Some(p) = requested {
        return Ok(p);
    }

    let prefixes = ["ttyACM", "ttyUSB", "cu.usbmodem"];
    let mut candidates: Vec<String> = fs::read_dir("/dev")
        .map_err(|e| format!("Failed to read /dev: {e}"))?
        .flatten()
        .filter_map(|entry| {
            let name = entry.file_name().into_string().ok()?;
            prefixes
                .iter()
                .any(|p| name.starts_with(p))
                .then(|| entry.path().to_string_lossy().into_owned())
        })
        .collect();

    candidates.sort();
    candidates.into_iter().next().ok_or_else(|| {
        "No Raspberry Pi Pico serial port found (/dev/ttyACM* or /dev/cu.usbmodem*).".into()
    })
}

fn open_serial(port_name: &str) -> serialport::Result<Box<dyn SerialPort>> {
    let mut port = serialport::new(port_name, 115_200)
        .timeout(Duration::from_millis(50))
        .open()?;
    let _ = port.write_data_terminal_ready(true);
    port.clear(ClearBuffer::All)?;
    Ok(port)
}

/// Replaces `interactive_console` (`select.select` -> reader thread + stdin loop)
fn interactive_console(
    mut port: Box<dyn SerialPort>,
    port_name: &str,
    log_path: &Path,
) -> io::Result<()> {
    println!("Connected to {port_name}");
    println!("Logging all output to: {}", log_path.display());
    println!("Tip: Press Ctrl-] anytime to exit.\n");

    let _raw = RawModeGuard::enter()?;
    let running = Arc::new(AtomicBool::new(true));

    // Background thread: Pico -> stdout + log file
    let mut reader = port.try_clone()?;
    let mut log_file = OpenOptions::new()
        .create(true)
        .append(true)
        .open(log_path)?;
    let reader_running = Arc::clone(&running);

    let reader_handle = thread::spawn(move || {
        let mut buf = [0u8; 1024];
        let mut stdout = io::stdout();
        while reader_running.load(Ordering::Relaxed) {
            match reader.read(&mut buf) {
                Ok(n) if n > 0 => {
                    let _ = stdout.write_all(&buf[..n]);
                    let _ = stdout.flush();
                    let _ = log_file.write_all(&buf[..n]);
                    let _ = log_file.flush();
                }
                Ok(_) => {}
                Err(e) if e.kind() == io::ErrorKind::TimedOut => {}
                Err(_) => break,
            }
        }
    });

    // Main thread: stdin -> Pico (exit on Ctrl-] = 0x1d)
    let mut stdin = io::stdin();
    let mut byte = [0u8; 1];
    let loop_result: io::Result<()> = loop {
        match stdin.read(&mut byte) {
            Ok(0) => break Ok(()),
            Ok(_) => {
                if byte[0] == 0x1d {
                    break Ok(());
                }
                let out = if byte[0] == b'\n' { b'\r' } else { byte[0] };
                if let Err(e) = port.write_all(&[out]).and_then(|()| port.flush()) {
                    break Err(e);
                }
            }
            Err(e) => break Err(e),
        }
    };

    running.store(false, Ordering::Relaxed);
    let _ = reader_handle.join();
    loop_result
}

pub fn run() -> ExitCode {
    let args = Args::parse();
    let base_dir = PathBuf::from("."); // or derive from `std::env::current_exe()`
    let log_file = base_dir.join("jeep_session_log.txt");

    let port_name = match find_pico_port(args.port) {
        Ok(p) => p,
        Err(msg) => {
            eprintln!("[ERROR] {msg}");
            return ExitCode::FAILURE;
        }
    };

    let port = match open_serial(&port_name) {
        Ok(p) => p,
        Err(e) if e.kind() == serialport::ErrorKind::Io(io::ErrorKind::PermissionDenied) => {
            eprintln!("[ERROR] Permission denied opening {port_name}: {e}");
            eprintln!("Try: sudo usermod -aG uucp $USER (or dialout), then log out and back in.");
            return ExitCode::FAILURE;
        }
        Err(e) => {
            eprintln!("[ERROR] Could not open {port_name}: {e}");
            return ExitCode::FAILURE;
        }
    };

    if let Err(e) = interactive_console(port, &port_name, &log_file) {
        eprintln!("[ERROR] Serial console error: {e}");
        return ExitCode::FAILURE;
    }

    ExitCode::SUCCESS
}
