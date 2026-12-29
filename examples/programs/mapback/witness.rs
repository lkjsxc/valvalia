#![allow(dead_code)]
#[path = "input.vva"] mod input;
#[path = "error.vva"] mod error;
use error::{fail, Fault};
use input::Reader;
use std::io::{self, Read};

fn request(data: &[u8]) -> Result<String, Fault> {
    let mut r = Reader { data, at: 1 };
    match data.first() {
        Some(b'I') => input::describe(&mut r),
        Some(b'N') => {
            let text = r.text(64)?;
            r.number(text.len())?;
            r.end()?;
            let mut i = 0;
            let n = number(text.as_bytes(), &mut i)?;
            if i != text.len() { return Err(fail("extra", i)); }
            Ok(format!("number {n}\n"))
        }
        _ => Err(fail("command", 0)),
    }
}

fn main() {
    let mut batch = Vec::new();
    io::stdin().read_to_end(&mut batch).unwrap();
    for data in batch.split_inclusive(|&c| c == b'\n') {
        match request(data.strip_suffix(b"\n").unwrap_or(data)) {
            Ok(reply) => print!("{reply}"),
            Err(e) => println!("error {} {}", e.kind, e.at),
        }
        println!(".");
    }
}

fn number(s: &[u8], i: &mut usize) -> Result<i64, Fault> {
    let alphabet = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let start = *i;
    let mut x = 0i64;
    for shift in (0..=20).step_by(5) {
        let c = s.get(*i).ok_or_else(|| fail("unfinished", *i))?;
        let d = alphabet.iter().position(|a| a == c).ok_or_else(|| fail("digit", *i))?;
        x |= ((d & 31) as i64) << shift;
        if x >> 1 > 1000000 || (shift == 20 && d >= 32) { return Err(fail("range", *i)); }
        if d == 0 && *i > start { return Err(fail("long", *i)); }
        *i += 1;
        if d < 32 {
            if x == 1 { return Err(fail("negative-zero", start)); }
            return Ok(if x & 1 == 0 { x >> 1 } else { -(x >> 1) });
        }
    }
    unreachable!()
}
