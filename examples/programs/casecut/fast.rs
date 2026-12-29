// Direct two-pass reference for the compact transcript.
use std::collections::HashMap;
use std::fmt::Write as _;
use std::io::{self, BufRead, Write};

fn judge(left: &[u8], right: &[u8]) -> u8 {
    let mut a = false;
    let mut fallback = 0;
    for &b in left.iter().chain(right) {
        match b {
            b'A' => a = true,
            b'C' if a => return b'X',
            b'B' => fallback = b'Y',
            _ => (),
        }
    }
    fallback
}

fn direct(data: &[u8], cuts: &[(usize, usize)]) -> Vec<u8> {
    cuts.iter()
        .map(|&(lo, hi)| judge(&data[..lo], &data[hi..]))
        .collect()
}

fn run(data: Vec<u8>, unique: bool, parallel: bool) -> String {
    let mut trace = String::new();
    let target = judge(&data, &[]);
    assert_eq!(target, b'X');
    let mut buf = data;
    let mut offsets = (0..buf.len()).collect::<Vec<_>>();
    let (mut trials, mut queries, mut commits, mut copied) = (1, 1, 0, 0);
    let mut round = 0;
    for unit in ["line", "byte"] {
        let mut g = 2;
        while !buf.is_empty() {
            round += 1;
            let mut pos = vec![0];
            for (i, &b) in buf.iter().enumerate() {
                if unit == "byte" || b == 10 || i + 1 == buf.len() {
                    pos.push(i + 1);
                }
            }
            let n = pos.len() - 1;
            g = g.min(n);
            let mut seen = HashMap::new();
            let mut selected = Vec::new();
            let mut indices = Vec::new();
            for i in 0..g {
                let (lo, hi) = (pos[i * n / g], pos[(i + 1) * n / g]);
                let j = if unique {
                    *seen
                        .entry([&buf[..lo], &buf[hi..]].concat())
                        .or_insert(selected.len())
                } else {
                    selected.len()
                };
                if j == selected.len() {
                    selected.push((lo, hi));
                }
                indices.push(j);
            }
            trials += g;
            queries += selected.len();
            let answers = if parallel {
                scoped(&buf, &selected)
            } else {
                direct(&buf, &selected)
            };
            if let Some(i) = indices.iter().position(|&j| answers[j] == target) {
                let (lo, hi) = selected[indices[i]];
                writeln!(trace, "cut 1 {round} {} {unit} {g} {lo} {hi} fail X", i + 1).unwrap();
                buf = [&buf[..lo], &buf[hi..]].concat();
                offsets = [&offsets[..lo], &offsets[hi..]].concat();
                copied += buf.len();
                commits += 1;
                g = 2;
            } else {
                writeln!(trace, "miss 1 {round} {unit} {g}").unwrap();
                if g == n {
                    break;
                }
                g = (g * 2).min(n);
            }
        }
    }
    let origins = offsets
        .iter()
        .map(|i| i.to_string())
        .collect::<Vec<_>>()
        .join(",");
    writeln!(trace, "done 1 {} {origins}", super::hex(&buf)).unwrap();
    writeln!(trace, "stats 1 {trials} {queries} {commits} {copied}").unwrap();
    trace
}

fn scoped(data: &[u8], cuts: &[(usize, usize)]) -> Vec<u8> {
    std::thread::scope(|scope| {
        let mut workers = vec![];
        for i in 0..4 {
            let chunk = &cuts[i * cuts.len() / 4..(i + 1) * cuts.len() / 4];
            workers.push(scope.spawn(move || direct(data, chunk)));
        }
        workers
            .into_iter()
            .flat_map(|worker| worker.join().unwrap())
            .collect()
    })
}

pub fn serve(parallel: bool) {
    for row in io::stdin().lock().lines().map(Result::unwrap) {
        if row == "builtin 0 -" {
            println!("skip 0 pass");
        } else {
            let parts: Vec<_> = row.split(' ').collect();
            let raw = parts[4];
            let data = (0..raw.len())
                .step_by(2)
                .map(|i| u8::from_str_radix(&raw[i..i + 2], 16).unwrap())
                .collect();
            print!("{}", run(data, parts[1] == "unique", parallel));
        }
        io::stdout().flush().unwrap();
    }
}
