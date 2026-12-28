mod channel;
mod cleanup;
mod join;
mod limiter;
mod load;
mod manual;
mod parent;
mod race;
mod retry;
mod scenario;
mod select;
mod service;
mod shutdown;
mod timer;
// Compile the shared executor and task source with Rust's ownership and dispatch rules.
mod executor;
mod rounds;
mod wake;

fn main() {
    if std::env::args().nth(1).unwrap() == "load" {
        let args: Vec<String> = std::env::args().collect();
        print!(
            "{}",
            load::run(&args[2], args[3].parse().unwrap(), args[4].parse().unwrap())
        );
        return;
    }
    if std::env::args().nth(1).unwrap() == "service" {
        let text = std::fs::read_to_string(std::env::args().nth(2).unwrap()).unwrap();
        print!("{}", service::run(&text));
        return;
    }
    let stage: usize = std::env::args().nth(1).unwrap().parse().unwrap();
    print!("{}", rounds::demo());
    if stage >= 2 {
        print!("{}", wake::demo());
    }
    if stage >= 3 {
        print!("{}", timer::demo());
    }
    if stage >= 4 {
        print!("{}", channel::demo());
    }
    if stage >= 5 {
        print!("{}", join::demo());
    }
    if stage >= 6 {
        print!("{}", race::demo());
    }
    if stage >= 7 {
        print!("{}", retry::demo());
    }
    if stage >= 8 {
        print!("{}", cleanup::demo());
    }
    if stage >= 8 {
        print!("{}", shutdown::demo());
    }
    if stage >= 9 {
        print!("{}", manual::demo());
    }
}
