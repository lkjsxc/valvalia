// Compare nonnegative fractions. Cross multiplication normally suffices.
// When a checked product overflows use Euclidean quotients, reversing
// the comparison each time the two proper remainders are inverted.
use super::Markers;
use std::collections::BTreeSet;

fn exceeds(mut n: i128, mut d: i128, mut p: i128, mut q: i128) -> bool {
    if let (Some(lhs), Some(rhs)) = (n.checked_mul(q), p.checked_mul(d)) {
        return lhs > rhs;
    }
    loop {
        let (a, b) = (n / d, p / q);
        if a != b {
            return a > b;
        }
        let (r, s) = (n % d, p % q);
        if r == 0 || s == 0 {
            return r > s;
        }
        // r/d > s/q iff q/s > d/r.
        (n, d, p, q) = (q, s, d, r);
    }
}

pub fn flags(m: &Markers, limit: Option<(u64, u64)>) -> BTreeSet<usize> {
    let mut result = BTreeSet::new();
    let Some((p, q)) = limit else {
        return result;
    };
    let rates: Vec<_> = m
        .iter()
        .zip(m.iter().skip(1))
        .map(|((&x, &(a, _)), (&y, &(b, _)))| (b - a, i128::from(y - x)))
        .collect();
    for (i, pair) in rates.windows(2).enumerate() {
        let [(u, w), (v, z)] = [pair[0], pair[1]];
        let numerator = (u.checked_mul(z).unwrap() - v.checked_mul(w).unwrap()).abs();
        let denominator = w.checked_mul(z).unwrap();
        if exceeds(numerator, denominator, p.into(), q.into()) {
            result.insert(i + 2);
        }
    }
    result
}
