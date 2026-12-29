// Standalone comparison for well-formed commands, using only the Rust library.
use std::io::{self, BufRead};

fn decode(s: &str) -> Vec<u8> {
    if s == "-" {
        return vec![];
    }
    (0..s.len())
        .step_by(2)
        .map(|i| u8::from_str_radix(&s[i..i + 2], 16).unwrap())
        .collect()
}

fn hex(bytes: &[u8]) -> String {
    if bytes.is_empty() {
        return "-".into();
    }
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

fn pack(cols: usize, width: usize, mut data: Vec<u8>) {
    let len = data.len();
    let rows = len.div_ceil(cols * width);
    data.resize(rows * cols * width, 0);
    println!("G {rows} {cols} {width} {len}");
    let mut file = vec![];
    for (i, block) in data.chunks_exact(width).enumerate() {
        let word = hex(block);
        println!("D {} {} {word}", i / cols, i % cols);
        file.extend(decode(&word));
    }
    file.truncate(len);
    assert_eq!(file, data[..len]);
    for (kind, count) in [('R', rows), ('C', cols)] {
        for line in 0..count {
            let blocks = data.chunks_exact(width).enumerate().filter(|(i, _)| {
                if kind == 'R' {
                    i / cols == line
                } else {
                    i % cols == line
                }
            });
            let mut sum = vec![0; width];
            for (_, block) in blocks {
                for (byte, add) in sum.iter_mut().zip(block) {
                    *byte ^= add;
                }
            }
            println!("{kind} {line} {}", hex(&sum));
        }
    }
    println!(".");
}

#[derive(Clone)]
struct Frame {
    rows: usize,
    cols: usize,
    width: usize,
    length: usize,
    cells: Vec<Option<Vec<u8>>>,
    checks: Vec<Vec<u8>>,
}

fn num(s: &str) -> usize {
    s.parse().unwrap()
}

impl Frame {
    fn new(header: &[&str]) -> Self {
        let (rows, cols, width, length) = (
            num(header[1]),
            num(header[2]),
            num(header[3]),
            num(header[4]),
        );
        Self {
            rows,
            cols,
            width,
            length,
            cells: vec![None; rows * cols],
            checks: vec![vec![]; rows + cols],
        }
    }

    fn read(&mut self, record: &str) {
        let w: Vec<_> = record.split_whitespace().collect();
        match w[0] {
            "R" => self.checks[num(w[1])] = decode(w[2]),
            "C" => self.checks[self.rows + num(w[1])] = decode(w[2]),
            "D" => {
                if w[3] != "?" {
                    self.cells[num(w[1]) * self.cols + num(w[2])] = Some(decode(w[3]));
                }
            }
            _ => panic!(),
        }
    }

    fn scan(&self, id: usize) -> (Vec<usize>, Vec<u8>) {
        let (begin, stride, size) = if id < self.rows {
            (id * self.cols, 1, self.cols)
        } else {
            (id - self.rows, self.cols, self.rows)
        };
        let mut unknown = vec![];
        let mut value = self.checks[id].clone();
        for j in 0..size {
            let pos = begin + j * stride;
            if let Some(data) = &self.cells[pos] {
                for (byte, add) in value.iter_mut().zip(data) {
                    *byte ^= add;
                }
            } else {
                unknown.push(pos);
            }
        }
        (unknown, value)
    }

    fn label(&self, line: usize) -> String {
        if line < self.rows {
            format!("R {line}")
        } else {
            format!("C {}", line - self.rows)
        }
    }

    fn publish(&self) {
        let mut unknown = String::new();
        for (i, cell) in self.cells.iter().enumerate() {
            if cell.is_none() {
                unknown += &format!(" {} {}", i / self.cols, i % self.cols);
            }
        }
        if unknown.is_empty() {
            let data: Vec<u8> = self.cells.iter().flatten().flatten().copied().collect();
            println!("file {}", hex(&data[..self.length]));
        } else {
            println!("missing{unknown}");
        }
    }

    fn lines(&self, workers: usize) -> Vec<Vec<Line>> {
        let mut slots = vec![vec![]; workers];
        for id in 0..self.checks.len() {
            let (missing, value) = self.scan(id);
            slots[id % workers].push(Line { id, missing, value });
        }
        slots
    }

    fn solve(&mut self, workers: usize, fresh: bool, trace: bool) -> Result<Work, String> {
        let mut known = self.cells.iter().flatten().count();
        let mut work = Work {
            xored: 2 * known * self.width,
            ..Work::default()
        };
        let mut slots = self.lines(workers);
        for round in 1..=self.cells.len() + 1 {
            work.rounds = round;
            if trace {
                println!("round {round}");
            }
            let mut messages = inspect(&slots);
            messages.sort_by_key(|m| m.0);
            let mut error = None;
            let mut groups = std::collections::BTreeMap::<usize, Vec<Vec<u8>>>::new();
            work.traffic += 56 * workers;
            for (id, proposal) in messages {
                if let Some((pos, value)) = proposal {
                    work.offers += 1;
                    work.traffic += 32;
                    if trace {
                        println!(
                            "offer {} {} {} {}",
                            self.label(id),
                            pos / self.cols,
                            pos % self.cols,
                            hex(&value)
                        );
                    }
                    groups.entry(pos).or_default().push(value);
                } else if error.is_none() {
                    error = Some(format!("bad {}", self.label(id)));
                }
            }
            if let Some(e) = error {
                return Err(e);
            }
            if groups.is_empty() {
                return Ok(work);
            }
            for (&i, values) in &groups {
                if values.iter().any(|v| v != &values[0]) {
                    return Err(format!("conflict {} {}", i / self.cols, i % self.cols));
                }
                if values[0]
                    .iter()
                    .skip(self.length.saturating_sub(i * self.width))
                    .any(|&b| b != 0)
                {
                    return Err(format!("padding {} {}", i / self.cols, i % self.cols));
                }
            }
            known += groups.len();
            work.puts += groups.len();
            for (&i, values) in &groups {
                if trace {
                    println!(
                        "put {} {} {}",
                        i / self.cols,
                        i % self.cols,
                        hex(&values[0])
                    );
                }
                self.cells[i] = Some(values[0].clone());
            }
            if fresh {
                slots = self.lines(workers);
                work.xored += 2 * known * self.width;
            } else {
                work.traffic += workers * 56 + groups.len() * 96;
                work.xored += 2 * groups.len() * self.width;
                let mut deliveries = vec![vec![]; workers];
                for (&i, values) in &groups {
                    for line in [i / self.cols, self.rows + i % self.cols] {
                        deliveries[line % workers].push((line, i, values[0].clone()));
                    }
                }
                std::thread::scope(|scope| {
                    for (slot, updates) in slots.iter_mut().zip(deliveries) {
                        let update = move || {
                            for (id, i, bytes) in updates {
                                let line = &mut slot[id / workers];
                                let k = line.missing.iter().position(|&x| x == i).unwrap();
                                line.missing.swap_remove(k);
                                for (b, add) in line.value.iter_mut().zip(bytes) {
                                    *b ^= add;
                                }
                            }
                        };
                        if workers == 1 {
                            update();
                        } else {
                            scope.spawn(update);
                        }
                    }
                });
            }
        }
        unreachable!()
    }
}

#[derive(Default)]
struct Work {
    xored: usize,
    offers: usize,
    puts: usize,
    rounds: usize,
    traffic: usize,
}

#[derive(Clone)]
struct Line {
    id: usize,
    missing: Vec<usize>,
    value: Vec<u8>,
}

type Note = (usize, Option<(usize, Vec<u8>)>);

fn inspect(slots: &[Vec<Line>]) -> Vec<Note> {
    let visit = |lines: &[Line]| -> Vec<Note> {
        lines
            .iter()
            .filter_map(|line| match line.missing.as_slice() {
                [] if line.value.iter().any(|&b| b != 0) => Some((line.id, None)),
                [i] => Some((line.id, Some((*i, line.value.clone())))),
                _ => None,
            })
            .collect()
    };
    if slots.len() == 1 {
        return visit(&slots[0]);
    }
    std::thread::scope(|s| {
        let jobs: Vec<_> = slots
            .iter()
            .map(|lines| s.spawn(move || visit(lines)))
            .collect();
        jobs.into_iter()
            .flat_map(|job| job.join().unwrap())
            .collect()
    })
}

fn main() {
    let option = std::env::args().nth(1).unwrap_or_default();
    let timed = option == "timed";
    let mut lines = io::stdin().lock().lines().map(Result::unwrap);
    while let Some(line) = lines.next() {
        let words: Vec<_> = line.split_whitespace().collect();
        if words[0] == "P" {
            pack(num(words[1]), num(words[2]), decode(words[3]));
            continue;
        }
        let mut frame = Frame::new(&words);
        for record in lines.by_ref().take_while(|l| l != ".") {
            frame.read(&record);
        }
        let workers = words.get(6).map_or(1, |s| num(s));
        let paths = if timed {
            vec![true, false]
        } else {
            vec![option != "keep"]
        };
        for fresh in paths {
            let mut trial = frame.clone();
            let start = std::time::Instant::now();
            let result = trial.solve(workers, fresh, words.get(5) == Some(&"trace"));
            let elapsed = start.elapsed().as_nanos();
            match result {
                Err(e) => println!("{e}"),
                Ok(w) => {
                    if timed {
                        println!("{} {elapsed}", if fresh { "fresh" } else { "keep" });
                        println!(
                            "work {} {} {} {} {}",
                            w.xored, w.offers, w.puts, w.rounds, w.traffic
                        );
                    }
                    trial.publish();
                }
            }
        }
    }
}
