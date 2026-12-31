// Partition on the ordered set of all internal marker coordinates. Each
// resulting span has a single owner, determined by its right endpoint.
use super::{locate, Markers};

#[derive(Clone, Copy)]
pub struct Interval {
    pub device: u32,
    pub epoch: usize,
    pub lo: u64,
    pub stop_epoch: usize,
    pub hi: u64,
}

pub struct Part {
    pub lo: u64,
    pub hi: u64,
    pub time: Result<(i128, i128, usize), &'static str>,
}

pub fn boundary(s: &str) -> Result<u64, &'static str> {
    s.parse().ok().filter(|&n| n <= 1u64 << 63).ok_or("Range")
}

pub fn partition(q: Interval, index: Option<&Markers>) -> Result<Vec<Part>, &'static str> {
    if q.epoch != q.stop_epoch {
        return Err("reset");
    }
    if q.lo > q.hi {
        return Err("order");
    }
    let markers = index.ok_or("epoch")?;
    if q.lo == q.hi {
        return Ok(vec![]);
    }
    let mut cuts = vec![q.lo];
    if markers.len() >= 2 {
        cuts.extend(markers.range(q.lo + 1..q.hi).map(|(&x, _)| x));
    }
    cuts.push(q.hi);
    let mut parts = Vec::new();
    let mut covered = 0;
    for span in cuts.windows(2) {
        let (lo, hi) = (span[0], span[1]);
        assert!(lo < hi);
        let time = if markers.is_empty() {
            Err("unanchored")
        } else if markers.len() == 1 {
            Err("isolated")
        } else if hi <= *markers.keys().next().unwrap() {
            Err("before")
        } else if lo >= *markers.keys().next_back().unwrap() {
            Err("after")
        } else {
            let (a, _) = locate(markers, lo).unwrap();
            let (b, segment) = locate(markers, hi).unwrap();
            assert!(a <= b);
            Ok((a, b, segment))
        };
        covered += hi - lo;
        parts.push(Part { lo, hi, time });
    }
    assert_eq!(covered, q.hi - q.lo);
    Ok(parts)
}

pub fn report(i: usize, q: Interval, index: Option<&Markers>, limit: Option<(u64, u64)>) {
    let Interval {
        device,
        epoch,
        lo,
        stop_epoch,
        hi,
    } = q;
    let head = format!("i {i} {device} {epoch} {lo} {stop_epoch} {hi}");
    match partition(q, index) {
        Err(reason) => println!("{head} - {reason}"),
        Ok(parts) => {
            let flags = super::drift::flags(index.unwrap(), limit);
            println!("{head} {}", parts.len());
            for Part { lo, hi, time } in parts {
                match time {
                    Err(why) => println!("gap {lo} {hi} {why}"),
                    Ok((a, b, segment)) => {
                        let flag = if flags.contains(&segment) {
                            "drift"
                        } else {
                            "good"
                        };
                        println!("piece {lo} {hi} {a} {b} {segment} {flag}");
                    }
                }
            }
        }
    }
}
