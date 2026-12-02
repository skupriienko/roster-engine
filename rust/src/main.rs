#![forbid(unsafe_code)]

use std::env;
use std::io::{self, BufRead, BufReader, Read, Write};
use std::process;

use roster_rs::handle_request_json;

const VERSION: &str = env!("CARGO_PKG_VERSION");

fn run_worker() -> io::Result<()> {
    let stdin = io::stdin();
    let stdout = io::stdout();
    let mut reader = BufReader::new(stdin.lock());
    let mut writer = stdout.lock();

    let mut header = String::new();
    loop {
        header.clear();
        let n = reader.read_line(&mut header)?;
        if n == 0 {
            // EOF
            break;
        }
        let trimmed = header.trim();
        if trimmed.is_empty() {
            continue;
        }
        let byte_len: usize = match trimmed.parse() {
            Ok(len) => len,
            Err(_) => {
                let err_resp = r#"{"ok":false,"error":"Invalid length prefix"}"#;
                write!(writer, "{}\n{}", err_resp.len(), err_resp)?;
                writer.flush()?;
                continue;
            }
        };

        let mut buf = vec![0u8; byte_len];
        if let Err(e) = reader.read_exact(&mut buf) {
            if e.kind() == io::ErrorKind::UnexpectedEof {
                break;
            }
            return Err(e);
        }

        let response = match std::str::from_utf8(&buf) {
            Ok(payload) => handle_request_json(payload),
            Err(_) => r#"{"ok":false,"error":"Invalid UTF-8 payload"}"#.to_string(),
        };

        let resp_bytes = response.as_bytes();
        write!(writer, "{}\n", resp_bytes.len())?;
        writer.write_all(resp_bytes)?;
        writer.flush()?;
    }

    Ok(())
}

fn main() {
    let args: Vec<String> = env::args().skip(1).collect();
    if args.iter().any(|a| a == "--version" || a == "-V") {
        println!("roster-rs {}", VERSION);
        return;
    }

    if args.iter().any(|a| a == "--worker") {
        if let Err(e) = run_worker() {
            eprintln!("roster-rs worker error: {}", e);
            process::exit(1);
        }
        return;
    }

    eprintln!("Usage: roster-rs [--worker | --version]");
    process::exit(2);
}
