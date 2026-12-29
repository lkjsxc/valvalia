// Independent comparison, including the malformed requests in the fixture set.
mod benchmark;
use std::fmt::Write;
use std::io::{self, BufRead};

struct Input {
    h: [usize; 13],
    grids: Vec<Vec<u8>>,
}

type Problem = (usize, &'static str);

fn parse(line: &[u8]) -> Result<Input, Problem> {
    let mut words = line.split(|b| *b == b' ').filter(|s| !s.is_empty());
    let mut take = |i, min, max| {
        let mut num = 0usize;
        for &b in words.next().ok_or((i, "short"))? {
            if !b.is_ascii_digit() {
                return Err((i, "digit"));
            }
            num = num * 10 + usize::from(b - b'0');
            if num > max {
                return Err((i, "range"));
            }
        }
        if num < min {
            return Err((i, "range"));
        }
        Ok(num)
    };
    let mut h = [0; 13];
    for (i, (lo, mut hi)) in [
        (1, 13),
        (1, 64),
        (1, 64),
        (0, 8),
        (1, 64),
        (0, 255),
        (1, 64),
        (0, 0),
        (0, 0),
        (1, 4),
        (0, 1),
        (0, 11),
        (0, 0),
    ]
    .into_iter()
    .enumerate()
    {
        match i {
            7 => hi = h[1] - 1,
            8 => hi = h[2] - 1,
            12 => hi = h[6],
            _ => (),
        }
        h[i] = take(i, lo, hi)?;
        if i == 0 && (h[0] == 11 || h[0] == 12) {
            return Err((0, "mode"));
        }
        if i == 11
            && h[11] > 0
            && (h[0] < 10
                || h[6] < 2
                || h[11] == 1 && h[2] <= 2 * h[3] + 2
                || h[11] == 7 && h[6] <= h[4]
                || h[11] == 8 && h[6] < 3)
        {
            return Err((11, "scenario"));
        }
        if i == 3 && h[1].min(h[2]) <= 2 * h[3] {
            return Err((3, "interior"));
        }
    }
    let [_, w, y, r, _, _, n, ..] = h;
    if (n - 1) * (2 * r + 1).pow(2) * (w - 2 * r) * (y - 2 * r) > 2_000_000 {
        return Err((6, "work"));
    }
    let mut grids = Vec::new();
    for g in 0..n + 3 {
        let mut grid = Vec::new();
        for i in 0..w * y {
            grid.push(take(13 + g * w * y + i, 0, 255)? as u8);
        }
        grids.push(grid);
    }
    if words.next().is_some() {
        return Err((13 + (n + 3) * w * y, "extra"));
    }
    Ok(Input { h, grids })
}

fn answer(input: Input) -> String {
    let Input { h, grids } = input;
    let [_, w, y, r, win, t, n, ..] = h;
    if h[0] > 1 {
        return observe(h, grids);
    }
    let mut out = format!("grid {w} {y} {r} {win} {t} {n}\n");
    for (i, a) in grids.iter().enumerate() {
        if i < 3 {
            writeln!(out, "dark {i} {a:?}").unwrap();
        } else {
            writeln!(out, "raw {} {a:?}", i - 3).unwrap();
        }
    }
    out
}

fn observe(h: [usize; 13], grids: Vec<Vec<u8>>) -> String {
    let dark: Vec<_> = (0..h[1] * h[2])
        .map(|k| {
            let mut triple = [grids[0][k], grids[1][k], grids[2][k]];
            triple.sort();
            triple[1]
        })
        .collect();
    let signal: Vec<Vec<u8>> = grids[3..]
        .iter()
        .map(|g| {
            g.iter()
                .zip(&dark)
                .map(|(v, b)| v.saturating_sub(*b))
                .collect()
        })
        .collect();
    if std::env::args().nth(1).as_deref() == Some("--bench") {
        return std::thread::scope(|scope| {
            scope.spawn(|| benchmark::time(h, &signal)).join().unwrap()
        });
    }
    if h[0] >= 3 {
        return stack(h, &grids[3..], &dark, &signal);
    }
    let mut out = format!("background {dark:?}\n");
    for (i, a) in signal.iter().enumerate() {
        writeln!(out, "signal {i} {a:?}").unwrap();
    }
    out
}

type Winner = (usize, i32, i32, i32);

fn search(h: &[usize; 13], first: &[u8], next: &[u8]) -> Vec<Winner> {
    partition(h, first, next, 0, 1)
}

fn partition(h: &[usize; 13], first: &[u8], next: &[u8], slot: usize, slots: usize) -> Vec<Winner> {
    let w = h[1] as i32;
    let r = h[3] as i32;
    let mut options = vec![];
    for dx in -r..=r {
        for dy in -r..=r {
            if ((dx + r) * (2 * r + 1) + dy + r) as usize % slots != slot {
                continue;
            }
            let mut score = 0usize;
            for y in r..h[2] as i32 - r {
                for x in r..w - r {
                    let a = first[(y * w + x) as usize];
                    let b = next[((y + dy) * w + x + dx) as usize];
                    score = score.checked_add(a.abs_diff(b) as usize).unwrap();
                }
            }
            options.push((score, dx.abs() + dy.abs(), dy, dx));
        }
    }
    options
}

fn stack(h: [usize; 13], raw: &[Vec<u8>], dark: &[u8], signal: &[Vec<u8>]) -> String {
    let w = h[1];
    let mut history = Vec::new();
    let mut out = String::new();
    for (n, image) in signal.iter().enumerate() {
        let (score, _, dy, dx) = if n == 0 {
            (0, 0, 0, 0)
        } else {
            let choices: Vec<_> = std::thread::scope(|scope| {
                let jobs: Vec<_> = (0..h[9])
                    .map(|slot| scope.spawn(move || partition(&h, &signal[0], image, slot, h[9])))
                    .collect();
                jobs.into_iter()
                    .flat_map(|job| job.join().unwrap())
                    .collect()
            });
            if h[0] == 8 {
                let r = h[3] as i32;
                for slot in 0..h[9] {
                    let best = choices
                        .iter()
                        .filter(|(_, _, dy, dx)| {
                            (((dy + r) * (r * 2 + 1) + dx + r) as usize) % h[9] == slot
                        })
                        .min();
                    if let Some((v, _, b, a)) = best {
                        writeln!(out, "group {n} {slot} {a} {b} {v}").unwrap();
                    } else {
                        writeln!(out, "group {n} {slot} idle").unwrap();
                    }
                }
            }
            *choices.iter().min().unwrap()
        };
        // The numerical reference always rebuilds. Expect one protocol
        // diagnostic at the chosen arrival before its successful retry.
        if h[11] != 0
            && n == match h[11] {
                7 => h[4],
                8 => 2,
                _ => 1,
            }
        {
            let (phase, reason) = match h[11] {
                1 => ("search", "rows"),
                2 => ("stack", "missing"),
                3 => ("stack", "winner"),
                4 => ("stack", "run"),
                5 => ("stack", "frame"),
                6 => ("stack", "phase"),
                7 => ("stack", "departure"),
                8 => ("search", "frame"),
                9 => ("stack", "rows"),
                10 => ("search", "phase"),
                11 => ("search", "run"),
                _ => unreachable!(),
            };
            writeln!(out, "retry {n} {phase} {} {reason}", h[9] - 1).unwrap();
        }
        writeln!(out, "shift {n} {dx} {dy} {score}").unwrap();
        if h[0] < 4 {
            continue;
        }
        let aligned: Vec<_> = (0..image.len())
            .map(|k| {
                let x = (k % w) as i32 + dx;
                let y = (k / w) as i32 + dy;
                if (0..w as i32).contains(&x) && (0..h[2] as i32).contains(&y) {
                    let j = y as usize * w + x as usize;
                    Some((j, image[j]))
                } else {
                    None
                }
            })
            .collect();
        if h[0] == 4 || h[0] >= 9 {
            sources(&mut out, n, w, &aligned);
        }
        if h[0] >= 5 {
            history.push(aligned);
            let start = (n + 1).saturating_sub(h[4]);
            for k in 0..image.len() {
                let readings: Vec<_> = (start..=n)
                    .filter_map(|i| history[i][k].map(|(_, v)| (i, v as usize)))
                    .collect();
                let mut values: Vec<_> = readings.iter().map(|r| r.1).collect();
                values.sort();
                write!(out, "pixel {n} {} {} ", k % w, k / w).unwrap();
                let audit = |out: &mut String, ids: &[usize]| {
                    if h[0] < 7 || k != h[8] * w + h[7] {
                        return;
                    }
                    for i in start..=n {
                        write!(out, "audit {n} {i} ").unwrap();
                        if let Some((j, b)) = history[i][k] {
                            let decision = if ids.contains(&i) { "reject" } else { "keep" };
                            writeln!(
                                out,
                                "{} {} {} {} {b} {decision}",
                                j % w,
                                j / w,
                                raw[i][j],
                                dark[j]
                            )
                            .unwrap();
                        } else {
                            writeln!(out, "- absent").unwrap();
                        }
                    }
                };
                if values.is_empty() {
                    writeln!(out, "- 0 0 []").unwrap();
                    audit(&mut out, &[]);
                    continue;
                }
                let mid = values[(values.len() - 1) / 2];
                let (kept, bad): (Vec<_>, Vec<_>) = readings
                    .into_iter()
                    .partition(|r| r.1.abs_diff(mid) <= h[5]);
                let ids: Vec<_> = bad.iter().map(|r| r.0).collect();
                let mean = kept.iter().map(|r| r.1).sum::<usize>() / kept.len();
                writeln!(out, "{mean} {} {} {ids:?}", values.len(), kept.len()).unwrap();
                audit(&mut out, &ids);
            }
        }
    }
    out
}

fn sources(out: &mut String, n: usize, w: usize, aligned: &[Option<(usize, u8)>]) {
    for (k, v) in aligned.iter().enumerate() {
        write!(out, "source {n} {} {} ", k % w, k / w).unwrap();
        if let Some((j, b)) = v {
            writeln!(out, "{} {} {b}", j % w, j / w).unwrap();
        } else {
            writeln!(out, "-").unwrap();
        }
    }
}

fn main() {
    for row in io::stdin().lock().split(b'\n') {
        let line = row.unwrap();
        if line.len() > 1_200_000 {
            println!("error line long");
        } else {
            match parse(&line) {
                Ok(input) => print!("{}", answer(input)),
                Err((at, why)) => println!("error {at} {why}"),
            }
        }
        println!(".");
    }
}
