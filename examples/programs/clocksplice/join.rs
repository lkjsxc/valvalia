// Cartesian witness. Track both sets of participating ordinals independently
// of the output cap. Save only the emitted pairs and one omitted pair.
use super::{device, Row};
use std::collections::BTreeSet;

#[derive(Clone, Copy)]
pub struct Join {
    pub left: u32,
    pub right: u32,
    pub tolerance: i128,
    pub limit: usize,
}

pub fn select(rows: &[Row], device: u32) -> Vec<(i128, usize)> {
    rows.iter()
        .filter_map(|&((t, d, n), _)| (d == device && t != i128::MAX).then_some((t, n)))
        .collect()
}

impl Join {
    pub fn parse(a: &str, b: &str, tol: &str, limit: &str) -> Result<Self, &'static str> {
        let left = device(a)?;
        let right = device(b)?;
        let tolerance: u64 = tol.parse().map_err(|_| "Range")?;
        let limit = limit.parse().map_err(|_| "Range")?;
        if left == right || tolerance > 8_000_000_000_000_000_000 || limit > 1024 {
            return Err("Range");
        }
        Ok(Self {
            left,
            right,
            tolerance: i128::from(tolerance),
            limit,
        })
    }

    pub fn report(self, request: usize, rows: &[Row]) {
        let Self {
            left,
            right,
            tolerance,
            limit,
        } = self;
        let first = select(rows, left);
        let second = select(rows, right);
        let mut seen = BTreeSet::new();
        let mut output = Vec::new();
        let mut total = 0usize;
        for &(t, i) in &first {
            for &(u, j) in &second {
                if (t - u).abs() <= tolerance {
                    if total <= limit {
                        output.push((i, j));
                    }
                    total += 1;
                    seen.extend([i, j]);
                }
            }
        }
        let missing = |events: &[(i128, usize)]| {
            events
                .iter()
                .map(|&(_, n)| n)
                .filter(|n| !seen.contains(n))
                .collect::<Vec<_>>()
        };
        let l = missing(&first);
        let r = missing(&second);
        let state = if total > limit {
            "truncated"
        } else {
            "complete"
        };
        let count = total.min(limit);
        println!(
            "j {request} {left} {right} {tolerance} {limit} {total} {count} {} {} {state}",
            l.len(),
            r.len()
        );
        for &(i, j) in output.iter().take(limit) {
            println!("match {i} {j}");
        }
        if let Some((i, j)) = output.get(limit) {
            println!("cut {i} {j}");
        }
        for (d, lost) in [(left, l), (right, r)] {
            for n in lost {
                println!("miss {d} {n}");
            }
        }
    }
}
