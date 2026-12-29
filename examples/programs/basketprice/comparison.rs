// Rust witness for the shared source subset.
#[path = "command.vva"] mod command;
#[path = "mailbox.vva"] mod mailbox;
#[path = "quote.vva"] mod quote;
#[path = "coupons.vva"] mod coupons;
mod execute;
#[path = "lanes.vva"] mod lanes;
#[path = "candidates.vva"] mod candidates;
#[path = "audit.vva"] mod audit;
#[path = "journal.vva"] mod journal;
#[path = "worker.vva"] mod worker;
#[path = "memo.vva"] mod memo;
#[path = "batch.vva"] mod batch;
#[path = "ledger.vva"] mod ledger;
#[path = "ticket.rs"] mod ticket;
#[path = "receipt.vva"] mod receipt;
#[path = "search.vva"] mod search;
#[path = "owned.rs"] mod rule;
#[path = "offers.vva"] mod offers;
#[path = "input.vva"] mod input;
#[path = "basket.vva"] mod basket;
#[path = "shop.vva"] mod shop;
use std::io::{self, Read};

fn main() {
    let mut bytes = Vec::new();
    io::stdin().take(65537).read_to_end(&mut bytes).unwrap();
    if bytes.len() > 65536 {
        println!("error 0 0 size");
    } else if let Ok(text) = std::str::from_utf8(&bytes) {
        print!("{}", shop::run(text));
    } else {
        println!("error 0 0 utf8");
    }
}
