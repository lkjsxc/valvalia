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
