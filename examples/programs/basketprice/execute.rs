use crate::basket::{Basket, Catalogue};
use crate::ledger::Count;
use crate::offers::Offers;
use crate::worker::Worker;

pub fn joined(
    slots: &mut [Worker],
    baskets: &[Basket],
    cat: &Catalogue,
    offers: &Offers,
    counts: &[Count],
) {
    std::thread::scope(|scope| {
        for slot in slots {
            scope.spawn(move || slot.step(baskets, cat, offers, counts));
        }
    });
}
