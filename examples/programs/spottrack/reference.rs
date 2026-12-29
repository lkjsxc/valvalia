mod timing;
// Independent implementation. Use ordered maps to parse and sort in one pass.
use std::collections::BTreeMap;
use std::fmt::Write;
use std::io::{self, Read};

type Point = (i64, i64);
type Frame = BTreeMap<i64, Point>;
type Error = (usize, usize, &'static str);
type Report = Result<String, Error>;

fn parse(text: &str, row: usize) -> Result<Frame, Error> {
    if row > 32 {
        return Err((row, 1, "limit"));
    }
    let words: Vec<_> = text.split_whitespace().collect();
    let number = |i: usize| words[i].parse::<i64>().map_err(|_| (row, i + 1, "integer"));
    if words.is_empty() || number(0)? != row as i64 - 1 {
        return Err((row, 1, "sequence"));
    }
    if (words.len() - 1) % 3 != 0 {
        return Err((row, words.len() + 1, "triple"));
    }
    if words.len() > 19 {
        return Err((row, 20, "spots"));
    }
    let mut points = Frame::new();
    for i in (1..words.len()).step_by(3) {
        let tag = number(i)?;
        if points.contains_key(&tag) {
            return Err((row, i + 1, "duplicate"));
        }
        let coordinate = |i| {
            let n = number(i)?;
            if (-10000..=10000).contains(&n) {
                Ok(n)
            } else {
                Err((row, i + 1, "coordinate"))
            }
        };
        points.insert(tag, (coordinate(i + 1)?, coordinate(i + 2)?));
    }
    Ok(points)
}

fn request(line: &str) -> Report {
    let (head, submitted) = line
        .split_once('@')
        .map_or((line, None), |(h, log)| (h, Some(log)));
    let mut rows = head.split('|');
    let header: Vec<_> = rows.next().unwrap().split_whitespace().collect();
    let mut radius = 0i64;
    let grouped = header.len() == 5
        && matches!(
            header[0],
            "slots"
                | "commit"
                | "retry"
                | "parallel"
                | "shutdown"
                | "offers"
                | "journal"
                | "verify"
        );
    if grouped {
        let count = header[2].parse::<i64>().map_err(|_| (0, 3, "integer"))?;
        if !(1..=4).contains(&count) {
            return Err((0, 3, "slots"));
        }
        if !matches!(header[3], "blocks" | "alternate") {
            return Err((0, 4, "layout"));
        }
        if !matches!(header[4], "forward" | "reverse") {
            return Err((0, 5, "order"));
        }
    }
    if grouped
        || header.len() == 2
            && matches!(
                header[0],
                "edges" | "assign" | "paths" | "walk" | "audit" | "compact"
            )
    {
        radius = header[1].parse().map_err(|_| (0, 2, "integer"))?;
        if !(0..=100000).contains(&radius) {
            return Err((0, 2, "radius"));
        }
    } else if header != ["frames"] && header != ["predict"] {
        return Err((0, 1, "header"));
    }
    let frames = rows
        .enumerate()
        .map(|(i, row)| parse(row, i + 1))
        .collect::<Result<Vec<_>, _>>()?;
    if frames.is_empty() {
        return Err((1, 1, "sequence"));
    }
    let mut text = String::new();
    if submitted.is_some() && header[0] != "verify" {
        return Err((0, 1, "log_header"));
    }
    if matches!(header[0], "journal" | "verify") {
        let audit = follow(&frames, radius, &header)?;
        return journal(&frames, &header, submitted, audit);
    }
    if header == ["predict"] {
        return trace(&frames);
    }
    if header[0] == "edges" {
        return edges(&frames, radius);
    }
    if header[0] == "assign" {
        return assign(&frames, radius);
    }
    if grouped {
        return follow(&frames, radius, &header);
    }
    if header.len() == 2 {
        return follow(&frames, radius, &header);
    }
    let mut id = 0;
    for (n, frame) in frames.iter().enumerate() {
        writeln!(text, "frame {n} {}", frame.len()).unwrap();
        for (tag, (x, y)) in frame {
            id += 1;
            writeln!(text, "new {id} {tag} {x} {y}").unwrap();
        }
    }
    Ok(text)
}

fn main() {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input).unwrap();
    for line in input.lines() {
        if std::env::args().nth(1).as_deref() == Some("--speed") {
            timing::run(line);
            println!(".");
            continue;
        }
        match request(line) {
            Ok(report) => print!("{report}"),
            Err((r, c, reason)) => println!("error {r} {c} {reason}"),
        }
        println!(".");
    }
}
type History = Vec<(usize, i64, Point, i64)>;

fn forecast(path: &History, now: usize) -> Point {
    let &(t, _, (x, y), _) = path.last().unwrap();
    let (s, _, (a, b), _) = path
        .iter()
        .rev()
        .nth(1)
        .copied()
        .unwrap_or((t, 0, (x, y), 0));
    let extend = |v: i64, u: i64| {
        2 * (v + (v - u) * (now - t) as i64)
            - if t - s == 2 {
                (v - u) * (now - t) as i64
            } else {
                0
            }
    };
    (extend(x, a), extend(y, b))
}

fn frac(n: i64, d: i64) -> String {
    let g = (1..=d).rev().find(|i| d % i == 0 && n % i == 0).unwrap();
    format!("{}/{}", n / g, d / g)
}

fn trace(frames: &[Frame]) -> Report {
    let mut path = History::new();
    let mut text = String::new();
    for (n, frame) in frames.iter().enumerate() {
        if frame.len() > 1 {
            return Err((n + 1, 5, "single"));
        }
        if let Some(last) = path.last() {
            if n - last.0 > 2 {
                return Err((n + 1, 1, "closed"));
            }
            let (x, y) = forecast(&path, n);
            writeln!(text, "predict {n} 1 {} {}", frac(x, 2), frac(y, 2)).unwrap();
        }
        if let Some((&tag, &point)) = frame.first_key_value() {
            path.push((n, tag, point, 0));
        }
    }
    Ok(text)
}

fn cost((x, y): Point, (a, b): Point) -> i64 {
    (x - 2 * a).pow(2) + (y - 2 * b).pow(2)
}

fn edges(frames: &[Frame], r: i64) -> Report {
    let n = frames.len() - 1;
    trace(&frames[..n])?;
    let path: History = frames[..n]
        .iter()
        .enumerate()
        .filter_map(|(i, f)| f.first_key_value().map(|(&k, &p)| (i, k, p, 0)))
        .collect();
    if n - path.last().ok_or((n + 1, 1, "history"))?.0 > 2 {
        return Err((n + 1, 1, "closed"));
    }
    let p = forecast(&path, n);
    let mut text = format!("predict {n} 1 {} {}\n", frac(p.0, 2), frac(p.1, 2));
    let mut pairs: Vec<_> = frames[n]
        .iter()
        .map(|(&tag, &pt)| (cost(p, pt), tag))
        .collect();
    pairs.sort();
    for (c, k) in pairs {
        if c <= (2 * r).pow(2) {
            writeln!(text, "allow 1 {k} {}", frac(c, 4)).unwrap();
        }
    }
    Ok(text)
}

// Search by track, with a memo for equivalent suffixes. The first
// optimum survives because traversal visits actual tags before misses.
#[derive(Clone, Default)]
struct Answer {
    choices: Vec<Option<(i64, i64)>>,
    hits: usize,
    cost: i64,
}

fn search(predictions: &[Point], frame: &Frame, r: i64) -> Answer {
    struct Search {
        edges: Vec<Vec<(usize, i64, i64)>>,
        cache: BTreeMap<(usize, usize), Answer>,
    }
    impl Search {
        fn visit(&mut self, i: usize, used: usize) -> Answer {
            if i == self.edges.len() {
                return Answer::default();
            }
            if let Some(answer) = self.cache.get(&(i, used)) {
                return answer.clone();
            }
            let mut best = None;
            for item in self.edges[i].clone().into_iter().map(Some).chain([None]) {
                let bit = item.map_or(0, |(j, _, _)| 1 << j);
                if bit & used != 0 {
                    continue;
                }
                let mut suffix = self.visit(i + 1, used | bit);
                suffix.choices.insert(0, item.map(|(_, tag, c)| (tag, c)));
                if let Some((_, _, c)) = item {
                    suffix.hits += 1;
                    suffix.cost += c;
                }
                if best
                    .as_ref()
                    .is_none_or(|a: &Answer| (suffix.hits, -suffix.cost) > (a.hits, -a.cost))
                {
                    best = Some(suffix);
                }
            }
            let answer = best.unwrap();
            self.cache.insert((i, used), answer.clone());
            answer
        }
    }
    let edges = predictions
        .iter()
        .map(|&p| {
            frame
                .iter()
                .enumerate()
                .filter_map(|(j, (&tag, &pt))| {
                    let c = cost(p, pt);
                    (c <= 4 * r * r).then_some((j, tag, c))
                })
                .collect()
        })
        .collect();
    Search {
        edges,
        cache: BTreeMap::new(),
    }
    .visit(0, 0)
}

fn assign(frames: &[Frame], r: i64) -> Report {
    if frames.len() != 2 {
        return Err((0, 1, "two"));
    }
    let predictions: Vec<_> = frames[0].values().map(|&(x, y)| (2 * x, 2 * y)).collect();
    let result = search(&predictions, &frames[1], r);
    let mut text = String::new();
    let mut left = frames[1].clone();
    for (i, item) in result.choices.into_iter().enumerate() {
        if let Some((k, c)) = item {
            writeln!(text, "match {} {k} {}", i + 1, frac(c, 4)).unwrap();
            left.remove(&k);
        } else {
            writeln!(text, "miss {}", i + 1).unwrap();
        }
    }
    for (i, k) in left.keys().enumerate() {
        writeln!(text, "birth {} {k}", predictions.len() + i + 1).unwrap();
    }
    Ok(text)
}

#[derive(Default, Clone)]
struct Track {
    path: History,
    gaps: Vec<usize>,
    missed: usize,
}

fn follow(frames: &[Frame], r: i64, header: &[&str]) -> Report {
    let mode = if header.len() == 5 {
        "audit"
    } else {
        header[0]
    };
    let mut tracks: Vec<Track> = Vec::new();
    let mut text = String::new();
    for (n, frame) in frames.iter().enumerate() {
        let mut active: Vec<_> = tracks
            .iter_mut()
            .enumerate()
            .filter(|(_, t)| t.missed < 2)
            .collect();
        let predictions: Vec<_> = active.iter().map(|(_, t)| forecast(&t.path, n)).collect();
        let mut result = search(&predictions, frame, r);
        if matches!(
            header[0],
            "parallel" | "shutdown" | "offers" | "journal" | "verify"
        ) {
            let count: usize = header[2].parse().unwrap();
            let mut groups = vec![Vec::new(); count];
            for (rank, (id, _)) in active.iter().enumerate() {
                let group = if header[3] == "blocks" { id / 2 } else { *id };
                groups[group % count].push(rank);
            }
            let (other, _, _) = timing::grouped(
                &predictions,
                frame,
                r,
                &groups,
                header[4] == "reverse",
                |slot, offers| {
                    if header[0] != "offers" {
                        return;
                    }
                    let ranks = &groups[slot];
                    let mask = |tags: &std::collections::BTreeSet<i64>| -> usize {
                        frame
                            .keys()
                            .enumerate()
                            .map(|(j, k)| usize::from(tags.contains(k)) << j)
                            .sum()
                    };
                    let mut by_mask: Vec<_> = offers.iter().collect();
                    by_mask.sort_by_key(|(tags, _)| mask(tags));
                    writeln!(text, "sheet {n} {slot} {}", offers.len()).unwrap();
                    for (tags, actions) in by_mask {
                        let selected = ranks
                            .iter()
                            .all(|&rank| result.choices[rank] == actions[rank]);
                        let kind = if selected { "selected" } else { "option" };
                        let total = actions.iter().flatten().map(|(_, cost)| *cost).sum();
                        writeln!(
                            text,
                            "{kind} {} {} {}",
                            mask(tags),
                            frac(total, 4),
                            ranks.len()
                        )
                        .unwrap();
                        for &rank in ranks {
                            let id = active[rank].0 + 1;
                            if let Some((tag, c)) = actions[rank] {
                                writeln!(text, "take {id} {tag} {}", frac(c, 4)).unwrap();
                            } else {
                                writeln!(text, "skip {id}").unwrap();
                            }
                        }
                    }
                },
            );
            assert_eq!(other.choices, result.choices);
            result = other;
        }
        let mut left = frame.clone();
        let full = mode == "audit";
        let mut retired = 0;
        let missed = active.len() - result.hits;
        if full {
            writeln!(text, "frame {n}").unwrap();
            for ((i, _), &p) in active.iter().zip(&predictions) {
                writeln!(
                    text,
                    "predict {n} {} {} {}",
                    i + 1,
                    frac(p.0, 2),
                    frac(p.1, 2)
                )
                .unwrap();
                let mut pairs: Vec<_> = frame.iter().map(|(&k, &pt)| (cost(p, pt), k)).collect();
                pairs.sort();
                for (c, k) in pairs {
                    if c <= 4 * r * r {
                        writeln!(text, "allow {} {k} {}", i + 1, frac(c, 4)).unwrap();
                    }
                }
            }
        }
        for ((i, t), choice) in active.drain(..).zip(result.choices) {
            match choice {
                Some((tag, c)) => {
                    if full {
                        writeln!(text, "match {} {tag} {}", i + 1, frac(c, 4)).unwrap();
                    }
                    let point = left.remove(&tag).unwrap();
                    t.path.push((n, tag, point, c));
                    t.missed = 0;
                }
                None => {
                    t.missed += 1;
                    t.gaps.push(n);
                    if full {
                        writeln!(text, "miss {}", i + 1).unwrap();
                    }
                    if t.missed == 2 {
                        retired += 1;
                        if full {
                            writeln!(text, "close {}", i + 1).unwrap();
                        }
                    }
                }
            }
        }
        let born = left.len();
        for (k, p) in left {
            if full {
                writeln!(text, "birth {} {k}", tracks.len() + 1).unwrap();
            }
            tracks.push(Track {
                path: vec![(n, k, p, 0)],
                ..Track::default()
            });
        }
        if full || mode == "compact" {
            writeln!(
                text,
                "total {n} {} {born} {missed} {retired} {}",
                result.hits,
                frac(result.cost, 4)
            )
            .unwrap();
        }
    }
    for (i, t) in tracks.iter().enumerate() {
        let last = t.path.last().unwrap().0;
        let state = if t.missed == 2 { "closed" } else { "live" };
        let total = frac(t.path.iter().map(|s| s.3).sum(), 4);
        writeln!(
            text,
            "path {} {state} {last} {} {} {total}",
            i + 1,
            t.path.len(),
            t.gaps.len()
        )
        .unwrap();
        let mut log = BTreeMap::new();
        for &(f, k, (x, y), c) in &t.path {
            log.insert(f, format!("at {f} {k} {x} {y} {}", frac(c, 4)));
        }
        for f in &t.gaps {
            log.insert(*f, format!("gap {f}"));
        }
        for line in log.values() {
            writeln!(text, "{line}").unwrap();
        }
    }
    if header[0] == "shutdown" {
        let live: Vec<_> = tracks
            .iter()
            .enumerate()
            .filter(|(_, t)| t.missed < 2)
            .collect();
        writeln!(text, "live {}", live.len()).unwrap();
        for (id, t) in live {
            let (n, k, (x, y), _) = t.path.last().unwrap();
            writeln!(text, "last {} {n} {k} {x} {y} {}", id + 1, t.missed).unwrap();
        }
    }
    Ok(text)
}

// Read decisions back from the finished Rust audit. A closing miss
// contributes a single x record, even though the audit uses two lines.
fn journal(frames: &[Frame], header: &[&str], supplied: Option<&str>, audit: String) -> Report {
    let mut entries: Vec<Vec<(&str, &str)>> = Vec::new();
    for line in audit.lines() {
        let words: Vec<_> = line.split_whitespace().collect();
        if let ["frame", n] = &words[..] {
            entries.push(vec![(n, "log_frame")]);
            continue;
        }
        let row = entries.last_mut().unwrap();
        match &words[..] {
            ["match", id, tag, cost] => row.extend([
                ("t", "log_change"),
                (id, "log_id"),
                (tag, "log_tag"),
                (cost, "log_cost"),
            ]),
            ["birth", id, tag] => {
                row.extend([("b", "log_change"), (id, "log_id"), (tag, "log_tag")])
            }
            ["miss", id] => row.extend([("m", "log_change"), (id, "log_id")]),
            ["close", id] => {
                assert_eq!(row.pop().unwrap().0, *id);
                assert_eq!(row.pop().unwrap().0, "m");
                row.extend([("x", "log_change"), (id, "log_id")]);
            }
            _ => (),
        }
    }
    if header[0] == "verify" {
        let rows: Vec<_> = supplied.ok_or((0, 1, "log_missing"))?.split('|').collect();
        if rows.len() < frames.len() {
            return Err((rows.len() + 1, 1, "log_short"));
        }
        if rows.len() > frames.len() {
            return Err((frames.len() + 1, 1, "log_long"));
        }
        for (i, (row, wanted)) in rows.iter().zip(&entries).enumerate() {
            let mut fields = row.split_whitespace();
            for (j, &(value, kind)) in wanted.iter().enumerate() {
                if fields.next() != Some(value) {
                    return Err((i + 1, j + 1, kind));
                }
            }
            if fields.next().is_some() {
                return Err((i + 1, wanted.len() + 1, "log_extra"));
            }
        }
        return Ok(audit);
    }
    let mut line = format!(
        "verify {} {} {} {}",
        header[1].parse::<i64>().unwrap(),
        header[2].parse::<usize>().unwrap(),
        header[3],
        header[4]
    );
    for (i, row) in frames.iter().enumerate() {
        write!(line, "|{i}").unwrap();
        for (tag, (x, y)) in row {
            write!(line, " {tag} {x} {y}").unwrap();
        }
    }
    let log = entries
        .into_iter()
        .map(|row| row.into_iter().map(|e| e.0).collect::<Vec<_>>().join(" "))
        .collect::<Vec<_>>()
        .join("|");
    Ok(format!("{line}@{log}\n{audit}"))
}
