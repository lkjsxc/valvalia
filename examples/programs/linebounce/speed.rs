// The Rust control uses persistent per-core tables. A fresh sweep starts
// from cold maps at each new endpoint. Scoped threads own whole layouts.
use super::{parse, Trace};
use std::collections::BTreeMap;
use std::time::Instant;

#[derive(Default)]
struct Resident {
    dirty: bool,
    fields: Vec<(usize, usize, usize, usize)>,
}

#[derive(Default)]
struct Stats {
    hits: usize,
    transfers: usize,
    yes: usize,
    no: usize,
    runs: usize,
    records: usize,
}

fn replay(t: &Trace, layout: usize, variant: usize) -> [usize; 10] {
    let mut tables: Vec<BTreeMap<usize, Resident>> =
        (0..t.cores).map(|_| BTreeMap::new()).collect();
    let mut stats = Stats::default();
    let mut lookups = 0;
    let mut invalidations = 0;
    for cut in 1..=t.events.len() {
        let start = if variant >= 2 {
            for table in &mut tables {
                table.clear();
            }
            stats = Stats::default();
            0
        } else {
            cut - 1
        };
        for i in start..cut {
            let (core, write, field) = t.events[i];
            let line = if layout == 0 {
                t.fields[field].1 / t.width
            } else {
                field
            };
            lookups += 1;
            for (v, table) in tables.iter_mut().enumerate() {
                if core == v {
                    continue;
                }
                if let Some(other) = table.get_mut(&line) {
                    stats.transfers += usize::from(std::mem::take(&mut other.dirty));
                    if write {
                        invalidations += 1;
                        if other.fields.iter().any(|r| r.0 == field) {
                            stats.yes += 1;
                        } else {
                            stats.no += 1;
                        }
                        table.remove(&line);
                    }
                }
            }
            let resident = tables[core].entry(line).or_default();
            resident.dirty |= write;
            stats.hits += usize::from(!resident.fields.is_empty());
            let repeat = resident.fields.last().is_some_and(|r| r.0 == field);
            stats.runs += usize::from(!repeat);
            if repeat && variant % 2 != 0 {
                let last = resident.fields.last_mut().unwrap();
                last.2 = i;
                last.3 += 1;
            } else {
                resident.fields.push((field, i, i, 1));
                stats.records += 1;
            }
        }
    }
    [
        lookups,
        invalidations,
        lookups + invalidations,
        tables.iter().map(BTreeMap::len).sum(),
        stats.records,
        stats.runs,
        stats.hits,
        stats.transfers,
        stats.yes,
        stats.no,
    ]
}

pub fn measure() {
    for (i, line) in include_str!("fixtures/speed.in").lines().enumerate() {
        let t = parse(line).unwrap();
        for variant in 0..4 {
            let now = Instant::now();
            let (a, b) = std::thread::scope(|scope| {
                let worker = scope.spawn(|| replay(&t, 1, variant));
                (replay(&t, 0, variant), worker.join().unwrap())
            });
            let ns = now.elapsed().as_nanos();
            print!("{i} {variant}");
            for (x, y) in a.iter().zip(b) {
                print!(" {}", x + y);
            }
            println!(" {ns}");
        }
    }
}
