// Standalone benchmark twin. Only accepts the complete logs generated
// by speed.py, with good fronts and a possible jam on each back.
use std::fmt::Write;
use std::io::{self, Read};
use std::time::Instant;

#[derive(Clone, Copy, Default)]
struct Sheet {
    key: [usize; 3],
    front: [usize; 2],
    back: [usize; 2],
}

fn prepare(pages: usize, copies: usize, limit: usize) -> Vec<Sheet> {
    let mut leaves = Vec::new();
    for c in 1..=copies {
        for (s, start) in (0..pages).step_by(limit * 4).enumerate() {
            let end = (start + limit * 4).min(pages);
            assert_eq!((end - start) % 4, 0);
            for d in 0..(end - start) / 4 {
                let l = start + 1 + d * 2;
                let r = end - d * 2;
                leaves.push(Sheet {
                    key: [c, s + 1, d + 1],
                    front: [r, l],
                    back: [l + 1, r - 1],
                });
            }
        }
    }
    leaves
}

fn simulate(fields: &[&str]) -> String {
    let nums: Vec<usize> = fields[2..7].iter().map(|s| s.parse().unwrap()).collect();
    let [job, n, copies, limit, tray] = nums[..] else {
        unreachable!()
    };
    let mut records = fields[7..].chunks_exact(4);
    let rebuild = fields[0] == "rebuild";
    let start = Instant::now();
    let mut book = prepare(n, copies, limit);
    let count = book.len();
    let mut out = format!("job {job} replay {n} {copies} {limit} {tray} {count}\n");
    let mut filed = vec![None; count];
    let (mut serial, mut jams, mut passes, mut pairs) = (0, 0, 0, 2 * count);
    while filed.iter().any(Option::is_none) {
        let mut stack = Vec::new();
        for i in (0..count).filter(|&i| filed[i].is_none()).take(tray) {
            serial += 1;
            let [c, s, d] = book[i].key;
            let [l, r] = book[i].front;
            let e = records.next().unwrap();
            assert_eq!(e[0], "ok");
            assert_eq!(e[2].parse::<usize>().unwrap(), serial);
            assert_eq!(e[3], "F");
            writeln!(out, "ok {serial} {c} {s} {d} F {l} {r}").unwrap();
            stack.push((serial, i, book[i].front));
        }
        passes += 2;
        while let Some((id, i, front)) = stack.pop() {
            let [c, s, d] = book[i].key;
            let [l, r] = book[i].back;
            let e = records.next().unwrap();
            assert_eq!(e[2].parse::<usize>().unwrap(), id);
            assert_eq!(e[3], "B");
            writeln!(out, "{} {id} {c} {s} {d} B {l} {r}", e[0]).unwrap();
            if e[0] == "jam" {
                jams += 1;
                if rebuild {
                    book = std::hint::black_box(prepare(n, copies, limit));
                    pairs += 2 * count;
                }
            } else {
                filed[i] = Some([front[0], front[1], l, r]);
            }
        }
    }
    assert!(records.next().is_none());
    writeln!(out, "complete\npaper {serial} 0 {count} {jams}").unwrap();
    for (copy, leaves) in filed.chunks(n / 4).enumerate() {
        write!(out, "read {}", copy + 1).unwrap();
        for part in leaves.chunks(limit) {
            for x in part {
                let [_, a, b, _] = x.unwrap();
                write!(out, " {a} {b}").unwrap();
            }
            for x in part.iter().rev() {
                let [d, _, _, c] = x.unwrap();
                write!(out, " {c} {d}").unwrap();
            }
        }
        out.push('\n');
    }
    let bytes = passes * 96 + serial * 364;
    writeln!(
        out,
        "fold ok\nstats {pairs} {serial} {jams} {passes} {bytes}"
    )
    .unwrap();
    format!("ns {}\n{out}", start.elapsed().as_nanos())
}

fn main() {
    let mut sets = String::new();
    io::stdin().read_to_string(&mut sets).unwrap();
    for line in sets.lines() {
        print!("{}", simulate(&line.split_whitespace().collect::<Vec<_>>()));
    }
}
