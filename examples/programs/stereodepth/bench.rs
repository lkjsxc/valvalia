use super::*;
use std::time::Instant;

// Keep all incident scores in Rust for comparison with the scoped search.
// Report reserved top-two and audit payload sizes in the common wire model.
#[derive(PartialEq)]
struct Product {
    scores: Tables,
    differences: usize,
    additions: usize,
    removals: usize,
    retained: usize,
}

impl Product {
    fn edge(&mut self, left: usize, d: usize, cost: usize) {
        self.scores[0][left].push((cost, d));
        self.scores[1][left - d].push((cost, d));
    }
}

fn compute(p: &Pair, variant: usize) -> Product {
    let mut result = Product {
        scores: std::array::from_fn(|_| vec![vec![]; p.w * p.h]),
        differences: 0,
        additions: 0,
        removals: 0,
        retained: 0,
    };
    let side = 2 * p.r + 1;
    if variant == 0 {
        for y in 0..p.h {
            for x in 0..p.w {
                for (cost, d) in p.scores(0, x, y) {
                    result.edge(y * p.w + x, d, cost);
                    result.differences += side * side;
                    result.additions += side * side;
                }
            }
        }
        return result;
    }
    for d in 0..=p.d {
        let width = p.w - d;
        if width < side {
            continue;
        }
        let count = width - side + 1;
        let mut ring = vec![vec![0; count]; side];
        let mut totals = vec![0; count];
        result.retained += (side + 1) * count * 8;
        for y in 0..p.h {
            let sample =
                |k: usize| p.images[0][y * p.w + k + d].abs_diff(p.images[1][y * p.w + k]) as usize;
            result.differences += width;
            let row = &mut ring[y % side];
            if p.r == 0 && variant == 1 {
                for k in 0..count {
                    row[k] = sample(k);
                    totals[k] = row[k];
                }
            } else {
                let diff: Vec<usize> = (0..width).map(sample).collect();
                let mut horizontal = diff[..side].iter().sum::<usize>();
                for k in 0..count {
                    if k > 0 {
                        horizontal = horizontal - diff[k - 1] + diff[k + side - 1];
                    }
                    if y >= side {
                        totals[k] -= row[k];
                    }
                    totals[k] += horizontal;
                    row[k] = horizontal;
                }
                result.additions += width + count;
                result.removals += count - 1 + if y >= side { count } else { 0 };
            }
            if y + 1 >= side {
                for (k, &cost) in totals.iter().enumerate() {
                    result.edge((y - p.r) * p.w + d + k + p.r, d, cost);
                }
            }
        }
    }
    result
}

pub fn describe(p: &Pair, variant: usize, out: &mut String, profile: bool) {
    let a = compute(p, variant);
    if profile {
        out.push_str("ns");
        for _ in 0..3 {
            let start = Instant::now();
            let b = compute(std::hint::black_box(p), variant);
            let ns = start.elapsed().as_nanos();
            assert!(a == b);
            write!(out, " {ns}").unwrap();
        }
        out.push('\n');
    }
    assert_eq!(a.scores, p.scan());
    let mut n = 0;
    let mut total = 0;
    let mut weight = 0;
    for (i, entries) in a.scores[0].iter().enumerate() {
        for &(cost, d) in entries {
            n += 1;
            total += cost;
            weight += (i * (p.d + 1) + d + 1) * (cost + 1);
        }
    }
    writeln!(out, "work {} {} {}", a.differences, a.additions, a.removals).unwrap();
    writeln!(
        out,
        "bytes {} {} {}",
        a.retained,
        p.w * p.h * 64,
        p.w * p.h * (p.d + 1) * 8
    )
    .unwrap();
    writeln!(out, "scores {n} {total} {weight}").unwrap();
    if profile {
        p.report(&a.scores, out);
    }
}
