#![allow(dead_code)]
use std::os::unix::ffi::OsStrExt;
#[path = "script.vva"] mod script;
#[path = "parse.vva"] mod parse;

mod replay;
fn main() {
    let scripts: Vec<_> = std::env::args_os().skip(1).collect();
    if scripts.is_empty() || scripts.len() > 1024 {
        println!("error 0 count");
        return;
    }
    for input in scripts {
        let text = match parse::decode(input.as_bytes()) {
            Err(e) => e.message(),
            Ok(s) if s.op == "decode" => script::dump(&s),
            Ok(s) => replay::run(&s),
        };
        if text.len() > script::MAX_OUTPUT {
            println!("error 0 output");
        } else {
            print!("{text}");
        }
        println!(".");
    }
}
