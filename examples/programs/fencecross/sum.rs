// Compute the common denominator of *endpoints* first. It divides
// lcm(1..=1000). Decimal arithmetic here has just small divisors.
use super::geometry::Time;
use std::collections::BTreeMap;

#[derive(Clone)]
struct Decimal(Vec<i128>);

impl Decimal {
    fn add_scaled(&mut self, other: &Self, scale: i128) {
        if self.0.len() < other.0.len() {
            self.0.resize(other.0.len(), 0);
        }
        for (a, b) in self.0.iter_mut().zip(&other.0) {
            *a += b * scale;
        }
        let mut c = 0;
        for d in &mut self.0 {
            let s = *d + c;
            *d = s % 10;
            c = s / 10;
        }
        while c > 0 {
            self.0.push(c % 10);
            c /= 10;
        }
    }

    fn divmod(&self, d: i128) -> (Self, i128) {
        let mut result = self.clone();
        let mut r = 0;
        for digit in result.0.iter_mut().rev() {
            let v = r * 10 + *digit;
            *digit = v / d;
            r = v % d;
        }
        while result.0.len() > 1 && result.0.last() == Some(&0) {
            result.0.pop();
        }
        (result, r)
    }

    fn text(&self) -> String {
        self.0.iter().rev().map(ToString::to_string).collect()
    }
}

pub fn sum(durations: &[Time]) -> String {
    let mut factors = BTreeMap::new();
    for Time(_, d) in durations {
        let mut rest = *d;
        let mut p = 2;
        while rest > 1 {
            if p * p > rest {
                p = rest;
            }
            let mut n = 0usize;
            while rest % p == 0 {
                n += 1;
                rest /= p;
            }
            if n > 0 {
                let e = factors.entry(p).or_insert(0);
                *e = (*e).max(n);
            }
            p += 1;
        }
    }
    let mut den = Decimal(vec![1]);
    for (&p, &n) in &factors {
        for _ in 0..n {
            den.add_scaled(&den.clone(), p - 1);
        }
    }
    let mut num = Decimal(vec![0]);
    for &Time(n, d) in durations {
        num.add_scaled(&den.divmod(d).0, n);
    }
    for (p, n) in factors {
        for _ in 0..n {
            let (v, left) = num.divmod(p);
            if left != 0 {
                break;
            }
            num = v;
            den = den.divmod(p).0;
        }
    }
    format!("{}/{}", num.text(), den.text())
}
