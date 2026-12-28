mod channel;
mod timer;
// Compile the shared executor and task source with Rust's ownership and dispatch rules.
mod executor;
mod rounds;
mod wake;

fn main() {
    let stage: usize = std::env::args().nth(1).unwrap().parse().unwrap();
    print!("{}", rounds::demo());
    if stage >= 2 { print!("{}", wake::demo()); }
    if stage >= 3 { print!("{}", timer::demo()); }
    if stage >= 4 { print!("{}", channel::demo()); }
}
