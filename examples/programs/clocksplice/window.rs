// Full scan for each window. The page is selected only after determining
// the row order, independently of the streaming program's skip logic.
use super::{drift, join, locate, partition, tick, Markers, Request, Row};
use std::collections::{BTreeMap, BTreeSet};
use std::io::Write;
use std::process::{Command, Stdio};

type Key = (u32, usize);
type Source = (Key, u64, usize);

pub struct Window {
    lo: i128,
    hi: i128,
    query: join::Join,
    cursor: String,
}

fn hex(bytes: &[u8]) -> String {
    let mut child = Command::new("/usr/bin/sha256sum")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    child.stdin.take().unwrap().write_all(bytes).unwrap();
    let result = child.wait_with_output().unwrap();
    assert!(result.status.success());
    let digest = std::str::from_utf8(&result.stdout)
        .unwrap()
        .split_whitespace()
        .next()
        .unwrap();
    assert!(digest.len() == 64 && digest.bytes().all(|b| b.is_ascii_hexdigit()));
    digest.to_owned()
}

impl Window {
    pub fn parse(fields: &[&str]) -> Result<Self, &'static str> {
        let ["W", low, high, a, b, tolerance, size, cursor] = fields else {
            return Err("Syntax");
        };
        let lo = tick(low)?;
        let hi = tick(high)?;
        let query = join::Join::parse(a, b, tolerance, size)?;
        if lo > hi || query.limit == 0 {
            return Err("Range");
        }
        Ok(Self {
            lo,
            hi,
            query,
            cursor: cursor.to_string(),
        })
    }

    fn token(&self, id: u64, digest: &str, index: usize) -> String {
        let join::Join {
            left,
            right,
            tolerance,
            limit,
        } = self.query;
        let record = format!(
            "clocksplice-1 {id} {digest} {} {} {left} {right} {tolerance} {limit} {index}",
            self.lo, self.hi
        );
        format!("{index}:{}", hex(record.as_bytes()))
    }

    fn offset(&self, id: u64, digest: &str) -> Option<usize> {
        if self.cursor == "-" {
            return Some(0);
        }
        let index = self.cursor.split_once(':')?.0.parse::<usize>().ok()?;
        if index == 0
            || index % self.query.limit != 0
            || self.cursor != self.token(id, digest, index)
        {
            return None;
        }
        Some(index)
    }
}

pub fn report(
    windows: &[Window],
    id: u64,
    body: &[u8],
    anchors: &BTreeMap<Key, Markers>,
    events: &[Source],
    rows: &[Row],
    requests: &[Request],
    limit: Option<(u64, u64)>,
) {
    let digest = hex(body);
    let flags: BTreeMap<Key, BTreeSet<usize>> = anchors
        .iter()
        .map(|(&key, m)| (key, drift::flags(m, limit)))
        .collect();
    let quality = |key: Key, s| {
        if flags[&key].contains(&s) {
            "drift"
        } else {
            "good"
        }
    };
    for (i, w) in windows.iter().enumerate() {
        let Some(start) = w.offset(id, &digest) else {
            println!("w {i} invalid");
            continue;
        };
        let range = w.lo..w.hi;
        let mut output = Vec::new();
        for &((t, d, n), _) in rows {
            if range.contains(&t) {
                let (key @ (_, e), x, _) = events[n];
                let (clock, s) = locate(&anchors[&key], x).unwrap();
                assert_eq!(clock, t);
                let flag = quality(key, s);
                output.push(format!("event {d} {n} {e} {x} {t} {s} {flag}"));
            }
        }
        for (j, request) in requests.iter().enumerate() {
            match *request {
                Request::Point(d, e, x) => {
                    let key = (d, e);
                    if let Some((t, s)) = anchors.get(&key).and_then(|m| locate(m, x).ok()) {
                        if range.contains(&t) {
                            let flag = quality(key, s);
                            output.push(format!("point {j} {d} {e} {x} {t} {s} {flag}"));
                        }
                    }
                }
                Request::Interval(q) => {
                    let key = (q.device, q.epoch);
                    if let Ok(parts) = partition::partition(q, anchors.get(&key)) {
                        for part in parts {
                            if let Ok((a, b, s)) = part.time {
                                let (low, high) = (a.max(w.lo), b.min(w.hi));
                                if low < high {
                                    let flag = quality(key, s);
                                    output.push(format!(
                                        "interval {j} {} {} {s} {low} {high} {flag}",
                                        q.device, q.epoch
                                    ));
                                }
                            }
                        }
                    }
                }
                _ => {}
            }
        }
        for (&key, segments) in &flags {
            let (d, e) = key;
            for &s in segments {
                let &(t, _) = anchors[&key].values().nth(s - 1).unwrap();
                if range.contains(&t) {
                    output.push(format!("flag {d} {e} {s} {t}"));
                }
            }
        }
        let right = join::select(rows, w.query.right);
        for (t, a) in join::select(rows, w.query.left) {
            if range.contains(&t) {
                for &(u, b) in &right {
                    if (t - u).abs() <= w.query.tolerance {
                        output.push(format!("pair {a} {b}"));
                    }
                }
            }
        }
        if start != 0 && start >= output.len() {
            println!("w {i} invalid");
            continue;
        }
        let end = output.len().min(start + w.query.limit);
        let next = if end < output.len() {
            w.token(id, &digest, end)
        } else {
            "end".to_owned()
        };
        println!("w {i} {start} {} {next}", end - start);
        for row in &output[start..end] {
            println!("{row}");
        }
    }
}
