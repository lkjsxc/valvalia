#[path = "audit.vva"]
mod audit;
mod passes;
#[path = "session.vva"]
mod session;
#[path = "teams.vva"]
mod teams;
// Compile the shared parser and scheduling rules as Rust.
#[path = "batch.vva"]
mod batch;
#[path = "clock.vva"]
mod clock;
#[path = "coverage.vva"]
mod coverage;
#[path = "edit.vva"]
mod edit;
#[path = "index.vva"]
mod index;
#[path = "inventory.vva"]
mod inventory;
#[path = "live.vva"]
mod live;
#[path = "metrics.vva"]
mod metrics;
#[path = "parse.vva"]
mod parse;
#[path = "protocol.vva"]
mod protocol;
#[path = "roster.vva"]
mod roster;
#[path = "round.vva"]
mod round;
#[path = "series.vva"]
mod series;
#[path = "transaction.vva"]
mod transaction;
#[path = "verdict.vva"]
mod verdict;
mod worker;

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
    let mut book = session::Session::new();
    for (index, line) in text.lines().enumerate() {
        print!("{}", book.command(line, index + 1));
    }
    print!("{}", book.finish());
}
