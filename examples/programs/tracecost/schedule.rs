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
        self.records.sort_by_key(|row| row.0);
        let mut heat = Heat::default();
        for (seq, version, tid, weight, names) in self.records {
            writeln!(self.log, "frame {seq} {version} {tid} {weight} {}", names.join(" ")).unwrap();
            heat.hit(&names, u64::from(weight));
        }
        self.log + &heat.report()
    }
}

pub fn replay(body: &str) -> Answer<String> {
    let mut state = State::default();
    let mut seq = 0;
    let mut batch_id = 0;
    let mut lines = body.lines().enumerate();
    while let Some((i, line)) = lines.next() {
        let mut fields = line.split_ascii_whitespace();
        let command = fields.next().unwrap();
        match command {
            "run" | "thread" => (),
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
                state.readers[worker].push_back(Batch {
                    id: batch_id, version: state.version, symbols: state.table.clone(), samples,
                });
                batch_id += 1;
            }
            "drain" => state.drain(std::array::from_fn(|_| fields.next().unwrap().parse().unwrap())),
            _ => panic!("bad witness command: {command}"),
        }
    }
    Ok(state.finish())
}
