mod passes;
// Compile the shared parser and scheduling rules as Rust.
#[path = "metrics.vva"] mod metrics;
#[path = "transaction.vva"] mod transaction;
#[path = "inventory.vva"] mod inventory;
#[path = "round.vva"] mod round;
mod worker;
#[path = "protocol.vva"] mod protocol;
#[path = "batch.vva"] mod batch;
#[path = "index.vva"] mod index;
#[path = "live.vva"] mod live;
#[path = "edit.vva"] mod edit;
#[path = "coverage.vva"] mod coverage;
#[path = "series.vva"] mod series;
#[path = "clock.vva"] mod clock;
#[path = "parse.vva"] mod parse;
#[path = "roster.vva"] mod roster;

use std::io::{self, Read};

fn main() {
    let mut bytes = Vec::new();
    io::stdin().take(262145).read_to_end(&mut bytes).unwrap();
    if bytes.len() > 262144 {
        println!("error input-limit");
        return;
    }
    let Ok(text) = std::str::from_utf8(&bytes) else {
        println!("error encoding");
        return;
    };
    let mut book = roster::Book::new();
    for (index, line) in text.lines().enumerate() {
        print!("{}", book.command(line, index + 1));
    }
    print!("{}", book.finish());
}
