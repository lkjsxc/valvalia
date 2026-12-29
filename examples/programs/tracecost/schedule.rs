// Rust witness for generated, syntactically valid schedules.
use super::{Answer, Heat, Symbols, change, symbol};
use std::{collections::VecDeque, fmt::Write, sync::Arc, thread};

struct Batch {
    id: usize,
    version: usize,
    symbols: Arc<Symbols>,
    samples: Vec<(usize, u32, u32, Vec<u32>)>,
}

type Record = (usize, usize, u32, u32, Vec<String>);

#[derive(Default)]
struct State {
    version: usize,
    table: Arc<Symbols>,
    readers: [VecDeque<Batch>; 2],
    records: Vec<Record>,
    log: String,
    track: bool,
    private: bool,
    measure: bool,
    copies: [Option<Arc<Symbols>>; 2],
    copied: usize,
    peak: usize,
}

fn resolve(batch: Batch) -> (usize, usize, Vec<Record>) {
    let mut rows = Vec::new();
    for (seq, tid, weight, stack) in batch.samples {
        let names = stack.into_iter().map(|pc| symbol(&batch.symbols, pc)).collect();
        rows.push((seq, batch.version, tid, weight, names));
    }
    (batch.id, batch.version, rows)
}

impl State {
    fn observe(&mut self) {
        if !self.track { return; }
        let mut unique = std::collections::HashMap::new();
        for table in std::iter::once(&self.table).chain(self.copies.iter().flatten())
            .chain(self.readers.iter().flatten().map(|b| &b.symbols)) {
            unique.entry(Arc::as_ptr(table)).or_insert_with(|| payload(table));
        }
        self.peak = self.peak.max(unique.values().sum());
        let mut ids = std::collections::BTreeSet::from([self.version]);
        ids.extend(self.readers.iter().flatten().map(|batch| batch.version));
        self.log.push_str("live");
        for id in ids { write!(self.log, " {id}").unwrap(); }
        self.log.push('\n');
    }

    fn snapshot(&mut self, worker: usize) -> Arc<Symbols> {
        if !self.private { return self.table.clone(); }
        let copy = self.copies[worker].get_or_insert_with(|| {
            self.copied += payload(&self.table);
            Arc::new((*self.table).clone())
        });
        Arc::clone(copy)
    }

    fn drain(&mut self, limits: [usize; 2]) {
        thread::scope(|scope| {
            let jobs: Vec<_> = self.readers.iter_mut().zip(limits).map(|(queue, n)| {
                scope.spawn(move || {
                    let count = queue.len().min(n);
                    queue.drain(..count).map(resolve).collect::<Vec<_>>()
                })
            }).collect();
            for (worker, job) in jobs.into_iter().enumerate() {
                for (id, v, rows) in job.join().unwrap() {
                    writeln!(self.log, "done {id} {worker} {v}").unwrap();
                    self.records.extend(rows);
                }
            }
        });
    }

    fn finish(mut self) -> String {
        self.drain([usize::MAX; 2]);
        self.observe();
        if self.track { self.log.push_str("live\n"); }
        if self.measure {
            writeln!(self.log, "cost {} {} {}", self.copied, self.peak, self.version + 1).unwrap();
        }
        self.records.sort_by_key(|row| row.0);
        let mut heat = Heat::default();
        for (seq, version, tid, weight, names) in self.records {
            writeln!(self.log, "frame {seq} {version} {tid} {weight} {}", names.join(" ")).unwrap();
            heat.hit(&names, u64::from(weight));
        }
        self.log + &heat.report()
    }
}

fn payload(table: &Symbols) -> usize {
    table.values().map(|(_, name)| name.len()).sum()
}

pub fn replay(body: &str, mode: &str) -> Answer<String> {
    let mut state = State {
        track: mode != "replay",
        private: mode == "private",
        measure: matches!(mode, "shared" | "private"),
        ..State::default()
    };
    let mut seq = 0;
    let mut batch_id = 0;
    let mut lines = body.lines().enumerate();
    while let Some((i, line)) = lines.next() {
        let mut fields = line.split_ascii_whitespace();
        let command = fields.next().unwrap();
        match command {
            "run" | "thread" => continue,
            "map" => {
                let mut edits = Vec::new();
                while let Some(op) = fields.next() {
                    let lo = fields.next().unwrap().parse().unwrap();
                    let load = if op == "+" {
                        Some((fields.next().unwrap().parse().unwrap(), fields.next().unwrap().into()))
                    } else { None };
                    edits.push((lo, load));
                }
                let next = change(&state.table, edits).map_err(|e| format!("error {} 1 {e}\n", i+1))?;
                state.copies = [None, None];
                state.table = Arc::new(next);
                state.version += 1;
            }
            "enqueue" => {
                let worker: usize = fields.next().unwrap().parse().unwrap();
                let count: usize = fields.next().unwrap().parse().unwrap();
                let mut samples = Vec::new();
                for _ in 0..count {
                    let (_, text) = lines.next().unwrap();
                    let words: Vec<u32> = text.split_ascii_whitespace().skip(1)
                        .map(|w| w.parse().unwrap()).collect();
                    samples.push((seq, words[0], words[1], words[3..].to_owned()));
                    seq += 1;
                }
                let symbols = state.snapshot(worker);
                state.readers[worker].push_back(Batch {
                    id: batch_id, version: state.version, symbols, samples,
                });
                batch_id += 1;
            }
            "cancel" => {
                let id: usize = fields.next().unwrap().parse().unwrap();
                let Some((worker, at)) = state.readers.iter().enumerate().find_map(|(w, q)| {
                    q.iter().position(|b| b.id == id).map(|at| (w, at))
                }) else { return Err(format!("error {} 1 pending\n", i+1)); };
                let batch = state.readers[worker].remove(at).unwrap();
                writeln!(state.log, "cancel {id} {worker} {}", batch.version).unwrap();
            }
            "drain" => state.drain(std::array::from_fn(|_| fields.next().unwrap().parse().unwrap())),
            _ => panic!("bad witness command: {command}"),
        }
        state.observe();
    }
    Ok(state.finish())
}
