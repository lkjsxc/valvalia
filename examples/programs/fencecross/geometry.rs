use super::{Point, Yard};
use std::cmp::Ordering;
use std::fmt;

#[derive(Clone, Copy, Eq, PartialEq, Debug)]
pub struct Time(pub i128, pub i128);

pub fn q(mut n: i128, mut d: i128) -> Time {
    if d < 0 {
        n = -n;
        d = -d;
    }
    let (mut a, mut b) = (n.abs(), d);
    while b != 0 {
        (a, b) = (b, a % b);
    }
    Time(n / a, d / a)
}

impl Ord for Time {
    fn cmp(&self, t: &Self) -> Ordering {
        super::measure::COMPARISONS.with(|v| v.set(v.get() + 1));
        (self.0 * t.1).cmp(&(self.1 * t.0))
    }
}

impl PartialOrd for Time {
    fn partial_cmp(&self, t: &Self) -> Option<Ordering> {
        Some(self.cmp(t))
    }
}

impl fmt::Display for Time {
    fn fmt(&self, f: &mut fmt::Formatter) -> fmt::Result {
        write!(f, "{}/{}", self.0, self.1)
    }
}

pub fn tick(t: i64) -> Time {
    Time(t.into(), 1)
}

// Intersect with every supporting line, even when the edge itself is
// nowhere near the van. Classify each open cell by its midpoint.
pub fn spans(y: &Yard, a: Point, b: Point) -> Vec<(Time, Time)> {
    let mut cuts = vec![tick(a[0]), tick(b[0])];
    for (_, rect) in &y.bounds {
        for (i, &edge) in rect.iter().enumerate() {
            let k = 1 + i % 2;
            let delta = b[k] - a[k];
            if delta != 0 {
                let time = q(
                    (a[0] * delta + (edge - a[k]) * (b[0] - a[0])).into(),
                    delta.into(),
                );
                if tick(a[0]) < time && time < tick(b[0]) {
                    cuts.push(time);
                }
            }
        }
    }
    cuts.sort();
    cuts.dedup();
    let mut spans: Vec<(Time, Time)> = vec![];
    for pair in cuts.windows(2) {
        let (u, v) = (pair[0], pair[1]);
        let m = u.0 * v.1 + v.0 * u.1;
        let n = 2 * u.1 * v.1;
        let d = n * i128::from(b[0] - a[0]);
        let coord =
            |k: usize| i128::from(a[k]) * d + (m - i128::from(a[0]) * n) * i128::from(b[k] - a[k]);
        let (x, ypos) = (coord(1), coord(2));
        let mut inside = false;
        for (hole, rect) in &y.bounds {
            let [l, t, r, h] = rect.map(|v| i128::from(v) * d);
            if *hole {
                if l <= x && x <= r && t <= ypos && ypos <= h {
                    inside = false;
                    break;
                }
            } else if l < x && x < r && t < ypos && ypos < h {
                inside = true;
            }
        }
        if inside {
            if let Some(last) = spans.last_mut().filter(|prev| prev.1 == u) {
                last.1 = v;
            } else {
                spans.push((u, v));
            }
        }
    }
    spans
}
