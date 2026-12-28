// Compile the shared executor and task source with Rust's ownership and dispatch rules.
mod executor;
mod rounds;

fn main() {
    print!("{}", rounds::demo());
}
