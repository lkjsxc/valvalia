use super::geometry::{q, tick, Time};
use super::{Point, Route};

struct Visit {
    start: Time,
    end: Time,
    cause: &'static str,
}

fn duration(a: Time, b: Time) -> Time {
    q(b.0 * a.1 - a.0 * b.1, a.1 * b.1)
}

fn visits(r: &Route, zone: usize, points: &[Point]) -> Vec<Visit> {
    let mut v: Vec<Visit> = vec![];
    let map = super::measure::ByLeft::new(&r.yards[zone], r.mode == "index");
    for p in points.windows(2) {
        if p[1][0] - p[0][0] > r.gap {
            if let Some(last) = v.last_mut().filter(|z| z.end == tick(p[0][0])) {
                last.cause = "gap";
            }
            continue;
        }
        for (start, end) in map.spans(p[0], p[1]) {
            if let Some(last) = v.last_mut().filter(|z| z.end == start) {
                last.end = end;
            } else {
                v.push(Visit {
                    start,
                    end,
                    cause: "left",
                });
            }
        }
    }
    if let (Some(p), Some(last)) = (points.last(), v.last_mut()) {
        if last.end == tick(p[0]) {
            last.cause = "finish";
        }
    }
    v
}

// Recompute both halves from the entire corrected prefix in a scope.
// Workers return owned rows. The caller always merges in original map order.
fn groups(r: &Route, points: &[Point]) -> Vec<Vec<Visit>> {
    let count = r.yards.len();
    let collect = |lo: usize, hi: usize| {
        (lo..hi).map(|i| visits(r, i, points)).collect::<Vec<_>>()
    };
    if !matches!(r.mode.as_str(), "pair" | "reverse" | "audit") {
        return collect(0, count);
    }
    let split = count.div_ceil(2);
    std::thread::scope(|s| {
        let left = s.spawn(|| (0, collect(0, split)));
        let right = (1, collect(split, count));
        let mut slots = [None, None];
        let mut replies = [left.join().unwrap(), right];
        if r.mode != "pair" {
            replies.reverse();
        }
        for (i, result) in replies {
            assert!(slots[i].replace(result).is_none());
        }
        slots.into_iter().flat_map(Option::unwrap).collect()
    })
}

fn prefix(r: &Route, points: &[Point], done: bool) -> Vec<String> {
    let mut opens = vec![];
    let mut out = vec![];
    let mut events = vec![];
    let mut summaries = vec![];
    for w in points.windows(2).filter(|w| w[1][0] - w[0][0] > r.gap) {
        out.push(format!("gap {} {}", w[0][0], w[1][0]));
    }
    for (yard, rows) in r.yards.iter().zip(groups(r, points)) {
        if done && !matches!(r.mode.as_str(), "visits" | "trace") {
            let durations: Vec<_> = rows.iter().map(|v| duration(v.start, v.end)).collect();
            let mut counts = vec![0; r.bins.len() + 1];
            for &d in &durations {
                counts[r.bins.partition_point(|b| tick(*b) <= d)] += 1;
            }
            let count = durations.iter().filter(|d| **d >= tick(r.dwell)).count();
            let longest = durations
                .iter()
                .enumerate()
                .rev()
                .max_by_key(|(_, d)| *d)
                .map(|(j, t)| format!("{} {t}", rows[j].start))
                .unwrap_or_else(|| "- -".into());
            let bins = counts
                .iter()
                .map(ToString::to_string)
                .collect::<Vec<_>>()
                .join(" ");
            summaries.push(format!(
                "total {} {} {count} {longest} {bins}",
                yard.name,
                super::sum::sum(&durations)
            ));
        }
        for v in rows {
            if r.mode != "visits" {
                events.push((v.start, &yard.name, 0));
                let hit = Time(v.start.0 + i128::from(r.dwell) * v.start.1, v.start.1);
                if hit <= v.end {
                    events.push((hit, &yard.name, 1));
                }
                if v.cause == "finish" && !done {
                    opens.push(format!(
                        "open {} {} {}",
                        yard.name,
                        v.start,
                        (hit <= v.end) as usize
                    ));
                    continue;
                }
                events.push((v.end, &yard.name, 2));
            }
            out.push(format!(
                "visit {} {} {} {} {}",
                yard.name,
                v.start,
                v.end,
                duration(v.start, v.end),
                v.cause
            ));
        }
    }
    events.sort();
    for (t, name, kind) in events {
        if !done && t >= tick(points.last().unwrap()[0]) {
            continue;
        }
        out.push(format!(
            "event {t} {name} {}",
            ["entry", "threshold", "exit"][kind]
        ));
    }
    out.extend(summaries);
    out.extend(opens);
    out
}

pub fn trace(r: &Route, points: &[Point]) -> String {
    let out = prefix(r, points, true);
    if out.is_empty() {
        "empty".into()
    } else {
        out.join("|")
    }
}

pub fn stream(r: &Route) -> String {
    let mut points = r.points.clone();
    let mut history = std::collections::HashSet::new();
    let mut out = vec![];
    for (i, &n) in r.cuts.iter().chain([r.points.len()].iter()).enumerate() {
        let done = i == r.cuts.len();
        out.push(if done {
            "finish".to_owned()
        } else {
            format!("batch {n}")
        });
        for record in prefix(r, &points[..n], done) {
            if record.starts_with("open ") || history.insert(record.clone()) {
                out.push(record);
            }
        }
        if !done {
            if let Some(p) = r.fixes[i] {
                if let Some(old) = points[..n].iter_mut().find(|x| x[0] == p[0]) {
                    *old = p;
                    out.push(format!("replace {}", p[0]));
                    history.clear();
                    for row in prefix(r, &points[..n], false) {
                        if !row.starts_with("open ") {
                            history.insert(row.clone());
                        }
                        out.push(row);
                    }
                } else {
                    out.push(format!("rejected {}", p[0]));
                }
            }
        }
    }
    out.join("|")
}
