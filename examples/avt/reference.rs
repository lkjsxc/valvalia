// Compile beside the four unmodified files from the pinned avt tree.
extern crate alloc;
mod ansi;
mod charset;
mod color;

use ansi::{Function, Parser};
use std::io::{self, Read};

fn feed(parser: &mut Parser, text: &str) {
    use Function::*;
    for op in parser.feed(text) {
        match op {
            Print(s) => println!("Print {s}"),
            Sgr(ops) => println!("Sgr {:?}", ops.as_slice()),
            Sm(modes) => println!("Sm {:?}", modes.as_slice()),
            Rm(modes) => println!("Rm {:?}", modes.as_slice()),
            Decset(modes) => println!("Decset {:?}", modes.as_slice()),
            Decrst(modes) => println!("Decrst {:?}", modes.as_slice()),
            Decrsps(p) => println!("Decrsps {} {} {} {}", p.row, p.col, p.origin_mode, p.pending_wrap),
            Osc(ansi::OscOp::ShellIntegration(marker)) => println!("Osc {marker:?}"),
            _ => println!("{op:?}"),
        }
    }
    println!(".");
}

fn main() {
    let mut bytes = Vec::new();
    io::stdin().read_to_end(&mut bytes).unwrap();
    let mut parser = Parser::new();
    let mut start = 0;
    for (i, &b) in bytes.iter().enumerate() {
        if b >= 0xfd {
            feed(&mut parser, std::str::from_utf8(&bytes[start..i]).unwrap());
            if b == 0xfe {
                let saved = parser.dump();
                parser = Parser::new();
                assert!(parser.feed(&saved).next().is_none());
            } else if b == 0xfd {
                parser = Parser::new();
            }
            start = i + 1;
        }
    }
    if start < bytes.len() {
        feed(&mut parser, std::str::from_utf8(&bytes[start..]).unwrap());
    }
}
