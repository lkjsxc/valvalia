// Share the product modules directly. Only process I/O and parallel dispatch differ.
#[path = "cache.vva"]
mod cache;
#[path = "eager.vva"]
mod eager;
#[path = "joined.vva"]
mod joined;
#[path = "metrics.vva"]
mod metrics;
#[path = "output.vva"]
mod output;
#[path = "owner.vva"]
mod owner;
mod parallel;
#[path = "rank.vva"]
mod rank;
#[path = "report.vva"]
mod report;
#[path = "rounds.vva"]
mod rounds;
#[path = "schedule.vva"]
mod schedule;
#[path = "search.vva"]
mod search;
#[path = "settlement.vva"]
mod settlement;
#[path = "verify.vva"]
mod verify;
#[path = "why.vva"]
mod why;
#[path = "worker.vva"]
mod worker;
#[path = "writer.vva"]
mod writer;
#[path = "model.vva"]
mod model;
#[path = "parse.vva"]
mod parse;
#[path = "scan.vva"]
mod scan;
#[path = "stream.vva"]
mod stream;

fn main() {
    use std::io::{Read, Write};
    let mut input = std::io::stdin().lock();
    let mut out = std::io::stdout().lock();
    let mut reader = stream::Stream::new();
    let mut block = [0u8; 4096];
    loop {
        match input.read(&mut block) {
            Ok(0) => break,
            Ok(n) => out.write_all(reader.feed(&block[..n]).as_bytes()).unwrap(),
            Err(_) => return out.write_all(b"error read\n").unwrap(),
        }
    }
    out.write_all(reader.finish().as_bytes()).unwrap();
}
