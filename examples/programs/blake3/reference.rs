// Independent caller for the upstream Rust reference. Read one message in
// full and pass it to update once, whatever piece size the record requests.
mod reference_impl;

use reference_impl::Hasher;
use std::io::{self, Read, Write};
use std::process::ExitCode;

fn run(mut input: impl Read, mut out: impl Write) -> io::Result<()> {
    let invalid = io::ErrorKind::InvalidData;
    loop {
        let mut header = [0; 10];
        if input.read(&mut header[..1])? == 0 {
            return Ok(());
        }
        input.read_exact(&mut header[1..])?;
        let [mode, size, a, b, c, d, e, f, g, h] = header;
        let step = u16::from_le_bytes([a, b]);
        let width = u16::from_le_bytes([c, d]) as usize;
        let len = u32::from_le_bytes([e, f, g, h]) as u64;
        if !(1..=4096).contains(&step) || width > 4096 {
            return Err(invalid.into());
        }

        let mut parameter = vec![0; size as usize];
        input.read_exact(&mut parameter)?;
        let mut hasher = match mode {
            0 if size == 0 => Hasher::new(),
            1 if size == 32 => Hasher::new_keyed(parameter.as_slice().try_into().unwrap()),
            2 => Hasher::new_derive_key(std::str::from_utf8(&parameter).map_err(|_| invalid)?),
            _ => return Err(invalid.into()),
        };
        let mut message = Vec::new();
        let read = input.by_ref().take(len).read_to_end(&mut message)?;
        if read as u64 != len {
            return Err(invalid.into());
        }
        hasher.update(&message);

        let mut digest = [0; 32];
        let mut extended = vec![0; width];
        hasher.finalize(&mut digest);
        hasher.finalize(&mut extended);
        out.write_all(&digest)?;
        out.write_all(&extended)?;
    }
}

fn main() -> ExitCode {
    match run(io::stdin().lock(), io::stdout().lock()) {
        Ok(()) => ExitCode::SUCCESS,
        Err(_) => {
            eprintln!("blake3: invalid or incomplete record");
            ExitCode::from(2)
        }
    }
}
