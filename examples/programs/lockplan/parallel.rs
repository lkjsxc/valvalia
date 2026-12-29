// Rust counterpart of the one joined pass. No worker survives the scope.
use crate::model::Range;
use crate::search::Index;
use crate::worker::Slot;

pub fn advance(slots: &mut [Slot], list: &Index, table: &[Vec<Range>]) {
    std::thread::scope(|scope| {
        for slot in slots {
            scope.spawn(move || slot.advance(list, table));
        }
    });
}
