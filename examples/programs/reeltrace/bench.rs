//! Rust timing control over exactly the benchmark's two logical inventories.
//! Keep both source and destination orders resident, including empty slots.
use std::hint::black_box;
use std::time::Instant;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Row {
    start: usize,
    end: usize,
    lo: usize,
    hi: usize,
    master: usize,
    slot: usize,
    reverse: bool,
}

#[derive(Clone)]
struct Table {
    sources: Vec<Row>,
    bins: Vec<(usize, Vec<Row>)>,
    masters: Vec<(usize, usize)>,
}

impl Table {
    fn new(fragmented: bool) -> Self {
        let n = if fragmented { 1 } else { 1_000_000_000_000 };
        let mut bins = vec![(0, vec![]); if fragmented { 63 } else { 32 }];
        let mut sources = vec![];
        let mut masters = vec![];
        if fragmented {
            masters.push((0, 32));
        }
        for i in 0..32 {
            let (master, lo, slot) = if fragmented {
                (0, i, (2 * i + 1).min(62))
            } else {
                masters.push((i, n));
                (i, 0, i)
            };
            let row = Row {
                start: 0,
                end: n,
                lo,
                hi: lo + n,
                master,
                slot,
                reverse: false,
            };
            bins[slot] = (slot, vec![row]);
            sources.push(row);
        }
        Self {
            sources,
            bins,
            masters,
        }
    }

    fn select(&self, m: usize, x: usize, y: usize, indexed: bool, width: usize) -> Vec<Row> {
        let mut out = vec![];
        let mut push = |mut r: Row| {
            if r.master == m && r.lo < y && x < r.hi {
                r.start += x.saturating_sub(r.lo);
                r.end -= r.hi.saturating_sub(y);
                r.lo = r.lo.max(x);
                r.hi = r.hi.min(y);
                out.push(r);
            }
        };
        if indexed {
            let k = self.sources.partition_point(|r| (r.master, r.hi) <= (m, x));
            for r in self.sources[k..].iter().take(width) {
                if r.master != m || r.lo >= y {
                    break;
                }
                push(*r);
            }
        } else {
            for (_, rows) in &self.bins {
                for row in rows {
                    push(*row);
                }
            }
            out.sort_by_key(|r| r.lo);
        }
        out
    }

    fn drain(&self, end: usize, stats: &mut Stats) {
        let mut x = 0;
        while x < end {
            let page = self.select(0, x, end, true, 4);
            stats.pages += 1;
            stats.runs += page.len();
            stats.add(&page);
            x = page.last().unwrap().hi;
        }
    }
}

#[derive(Default)]
struct Stats {
    pages: usize,
    runs: usize,
    bytes: usize,
    total: usize,
}

impl Stats {
    fn add(&mut self, rows: &[Row]) {
        for r in rows {
            let v = r.start + 3 * r.end + 7 * r.lo + 11 * r.hi + 13 * r.master + 17 * r.slot;
            self.total = (self.total * 131 + v) % 1_000_000_007;
        }
    }
}

fn main() {
    for (name, short) in [("fragments", true), ("long", false)] {
        let inventory = Table::new(short);
        let table = black_box(&inventory);
        let end = if short { 32 } else { 1_000_000_000_000 };
        let probe = |i: usize, index| {
            let (m, x, y) = if short {
                (0, i, i + 1)
            } else {
                (i, end - 2, end)
            };
            table.select(m, x, y, index, usize::MAX)
        };
        for i in 0..32 {
            assert_eq!(probe(i, true), probe(i, false));
        }
        for mode in ["scan", "index", "copy", "share"] {
            let mut stats = Stats::default();
            let rounds;
            let start = Instant::now();
            if matches!(mode, "scan" | "index") {
                rounds = 64;
                for i in 0..rounds {
                    let rows = probe(black_box(i % 32), mode == "index");
                    stats.runs += if mode == "index" {
                        rows.len()
                    } else {
                        table.sources.len()
                    };
                    stats.add(&rows);
                }
            } else {
                rounds = 4;
                let size =
                    16 * table.masters.len() + 25 * table.bins.len() + 82 * table.sources.len();
                stats.bytes = if mode == "copy" { size * 2 } else { size };
                for _ in 0..rounds {
                    let saved = black_box(table.clone());
                    let other = (mode == "copy").then(|| black_box(table.clone()));
                    saved.drain(end, &mut stats);
                    other.as_ref().unwrap_or(&saved).drain(end, &mut stats);
                }
            }
            let elapsed = start.elapsed().as_nanos();
            println!(
                "{name} {mode} {rounds} {} {} {} {} {elapsed}",
                stats.runs, stats.bytes, stats.pages, stats.total
            );
        }
    }
}
