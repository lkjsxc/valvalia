use std::hint::black_box;
use std::time::Instant;

const R: usize = 256;
const S: usize = 257;
#[derive(Clone, Copy)]
struct Report {
    at: usize,
    index: usize,
    next: usize,
}

struct Scenario {
    ids: Vec<usize>,
    reports: Vec<Report>,
}

fn build(n: usize, step: usize, rounds: usize) -> Scenario {
    let mut reports = vec![];
    let mut push = |index, next| {
        reports.push(Report {
            at: reports.len() + 2,
            index,
            next,
        })
    };
    for _ in 0..rounds {
        for i in 0..n {
            push(i, S);
            push(i, S);
        }
        for i in 0..n {
            push(i, R);
        }
    }
    for i in (0..n).rev() {
        push(i, (i * 7 + 3) % 256);
    }
    Scenario {
        ids: (1..=n).map(|i| i * step).collect(),
        reports,
    }
}

#[derive(Default)]
struct Row {
    visits: usize,
    saved: usize,
    bytes: usize,
    queries: Vec<usize>,
}

fn code(r: usize, live: usize) -> usize {
    if r > 0 {
        R
    } else if live > 0 {
        S
    } else {
        0
    }
}

fn play(input: &Scenario, incremental: bool, row: &mut Row) {
    let mut states = vec![R; input.ids.len()];
    let mut retained = Vec::with_capacity(input.reports.len());
    let mut replies = Vec::with_capacity(7 * input.reports.len());
    let mut r = states.len();
    let mut live = states.len();
    let mut changed = 1;
    let mut release = 0;
    let mut first = 0;
    for &report in &input.reports {
        let Report { at, index, next } = report;
        let old = states[index];
        row.visits += 1;
        for x in [at, old, next] {
            replies.extend_from_slice(&(x as u16).to_le_bytes());
        }
        replies.push(u8::from(old == next));
        let was = code(r, live);
        states[index] = next;
        if !incremental {
            r = 0;
            live = 0;
            for &x in &states {
                if x == R {
                    r += 1;
                }
                if x >= R {
                    live += 1;
                }
            }
            row.visits += states.len();
        } else if old != next {
            if old == R {
                r -= 1;
            }
            if next == R {
                r += 1;
            }
            if next < R {
                live -= 1;
            }
        }
        if was != code(r, live) {
            changed = at;
        }
        if !incremental || old != next {
            retained.push(report);
        }
        if r == 0 && release == 0 {
            release = at;
        }
        if first == 0 {
            row.visits += 1;
            let last = *states.last().unwrap();
            if (if last < R { 0 } else { last }) != code(r, live) {
                first = at;
            }
        }
        if (at - 1) % 16 == 0 || at == input.reports.len() + 1 {
            row.visits += 1;
            row.queries
                .extend([r, live, changed, release, first, *states.last().unwrap()]);
        }
    }
    row.bytes += black_box(replies).len();
    row.saved += black_box(retained).len();
}

fn main() {
    let cases = [
        vec![build(32, 1, 1)],
        vec![build(8, 1, 5)],
        (0..16).map(|i| build(1 + i % 3, 1, 0)).collect(),
        vec![build(16, 4, 2)],
    ];
    for inputs in cases {
        for mode in 0..2 {
            let start = Instant::now();
            let mut row = Row::default();
            for input in &inputs {
                play(input, mode == 1, &mut row);
            }
            let elapsed = start.elapsed().as_nanos();
            println!(
                "{mode} {} {} {} {:?} {elapsed}",
                row.visits, row.saved, row.bytes, row.queries
            );
        }
    }
}
