use super::*;

// Independent scheduling witness. Never share rolling sums with valvalia.
// Each Rust slot recomputes its own edges from the original source rows.
fn range(p: &Pair, lo: usize, hi: usize) -> Tables {
    std::array::from_fn(|side| {
        let mut cells = Vec::with_capacity(p.w * p.h);
        for y in 0..p.h {
            for x in 0..p.w {
                let mut hits = vec![];
                for (d, q) in p.centers(side, x, y) {
                    if (lo..hi).contains(&d) {
                        let src = p.samples(side, x, y);
                        let dst = p.samples(1 - side, q, y);
                        hits.push((src.zip(dst).map(|(a, b)| a.abs_diff(b) as usize).sum(), d));
                    }
                }
                cells.push(hits);
            }
        }
        cells
    })
}

pub fn scan(p: &Pair, slots: usize, reverse: bool) -> Tables {
    let mut replies = std::thread::scope(|scope| {
        let mut jobs = vec![];
        let mut first = 0;
        for slot in 0..slots {
            let lo = first;
            let hi = lo + (p.d + 1 - lo).div_ceil(slots - slot);
            jobs.push(scope.spawn(move || (slot, range(p, lo, hi))));
            first = hi;
        }
        jobs.into_iter()
            .map(|j| j.join().unwrap())
            .collect::<Vec<_>>()
    });
    if reverse {
        replies.reverse();
    }
    let mut seen = vec![false; slots];
    let mut joined: Tables = std::array::from_fn(|_| vec![vec![]; p.w * p.h]);
    for (slot, fragment) in replies {
        assert!(!seen[slot]);
        seen[slot] = true;
        for (all, part) in joined.iter_mut().zip(fragment) {
            for (cell, subset) in all.iter_mut().zip(part) {
                cell.extend(subset);
            }
        }
    }
    for cell in joined.iter_mut().flatten() {
        cell.sort_by_key(|entry| entry.1);
    }
    assert_eq!(joined, p.scan());
    joined
}
