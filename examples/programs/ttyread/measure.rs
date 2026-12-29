// Compile the timed kernel itself under rustc. The separate fixture witness
// in replay.rs still uses its own event loop.
#![allow(dead_code)]
#[path = "script.vva"] mod script;
#[path = "parse.vva"] mod parse;
#[path = "request.vva"] mod request;
#[path = "settings.vva"] mod settings;
#[path = "translate.vva"] mod translate;
#[path = "buffer.vva"] mod buffer;
#[path = "lines.vva"] mod lines;
#[path = "audit.vva"] mod audit;
#[path = "terminal.vva"] mod terminal;
#[path = "report.vva"] mod report;
#[path = "cost.vva"] mod cost;

fn main() {
    for arg in std::env::args().skip(1) {
        let s = parse::decode(arg.as_bytes()).unwrap_or_else(|e| panic!("{}", e.message()));
        for carry in [false, true] {
            let label = if carry { "carry" } else { "replay" };
            let start = std::time::Instant::now();
            let series = cost::measure(&s, carry);
            let elapsed = start.elapsed().as_nanos() as usize;
            print!("{}", cost::emit(&series, label, elapsed));
        }
        println!(".");
    }
}
