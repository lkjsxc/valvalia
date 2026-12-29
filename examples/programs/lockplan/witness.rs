#[path="metrics.vva"] mod metrics;
#[path="eager.vva"] mod eager;
#[path="settlement.vva"] mod settlement;
#[path="schedule.vva"] mod schedule;
#[path="cache.vva"] mod cache;
#[path="rounds.vva"] mod rounds;
#[path="worker.vva"] mod worker;
#[path="writer.vva"] mod writer;
#[path="report.vva"] mod report;
#[path="why.vva"] mod why;
#[path="rank.vva"] mod rank;
#[path="output.vva"] mod output;
#[path="search.vva"] mod search;
#[path="owner.vva"] mod owner;
#[path="verify.vva"] mod verify;
// Keep the exact same data structures and algorithms under rustc.
#[path="model.vva"] mod model;
#[path="scan.vva"] mod scan;
#[path="parse.vva"] mod parse;
#[path="stream.vva"] mod stream;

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
