// Independent OBJ reader. Keep the witness on the same external wire format.
use std::fmt::Write;
use std::io::{self, Read};
type P = [i64; 3];
type Tri = [usize; 3];
type Error = (usize, &'static str);
type Model = (Vec<P>, Vec<(usize, Tri)>);
fn parse(source: &str) -> Result<Model, Error> {
    let mut points: Vec<P> = vec![];
    let mut triangles = vec![];
    for (line, raw) in source.lines().enumerate() {
        let n = line + 1;
        let fields: Vec<_> = raw.split('#').next().unwrap().split_whitespace().collect();
        if fields.is_empty() {
            continue;
        }
        if !matches!(fields[0], "v" | "f") {
            return Err((n, "record"));
        }
        if fields.len() != 4 {
            return Err((n, "arity"));
        }
        let number = |i: usize| fields[i].parse::<i64>().map_err(|_| (n, "integer"));
        match fields[0] {
            "v" => {
                if points.len() >= 512 {
                    return Err((n, "vertex-limit"));
                }
                let mut p = [0; 3];
                for i in 0..3 {
                    p[i] = number(i + 1)?;
                    if !(-64..=64).contains(&p[i]) {
                        return Err((n, "coordinate"));
                    }
                }
                points.push(p);
            }
            _ => {
                if triangles.len() >= 1024 {
                    return Err((n, "face-limit"));
                }
                let mut idx = [0; 3];
                for i in 0..3 {
                    let id = number(i + 1)?;
                    if !(1..=points.len() as i64).contains(&id) {
                        return Err((n, "reference"));
                    }
                    idx[i] = id as usize - 1;
                }
                let mut sorted = idx;
                sorted.sort();
                if sorted.windows(2).any(|w| w[0] == w[1]) {
                    return Err((n, "repeated-index"));
                }
                let [a, b, c] = idx.map(|i| points[i]);
                let area = (0..3).any(|i| {
                    let j = (i + 1) % 3;
                    a[i] * (b[j] - c[j]) + b[i] * (c[j] - a[j]) + c[i] * (a[j] - b[j]) != 0
                });
                if !area {
                    return Err((n, "zero-area"));
                }
                triangles.push((n, idx));
            }
        }
    }
    if triangles.is_empty() {
        return Err((0, "no-faces"));
    }
    Ok((points, triangles))
}
fn request(block: &str) -> Result<String, Error> {
    let (command, source) = block.split_once('\n').ok_or((0, "header"))?;
    let words = command.split_whitespace().collect::<Vec<_>>();
    let (fields, budget) = match words.as_slice() {
        [mode, _, _, limit] if matches!(*mode, "parallel" | "reverse" | "serial") => (
            &words[..3],
            limit.parse::<usize>().map_err(|_| (0, "budget"))?,
        ),
        fields => (fields, 1024),
    };
    let [mode, k, count] = fields else {
        return Err((0, "header"));
    };
    let k = k.parse::<i64>().map_err(|_| (0, "layers"))?;
    let count = count.parse::<i64>().map_err(|_| (0, "layers"))?;
    if !(-64..64).contains(&k) || !(1..=64).contains(&count) || k + count > 64 {
        return Err((0, "layers"));
    }
    let (p, f) = parse(source)?;
    if matches!(*mode, "parallel" | "reverse" | "serial") {
        return Ok(scoped(&p, &f, k..k + count, *mode, budget));
    }
    if matches!(*mode, "full" | "incremental") {
        return Ok(workload(&p, &f, k..k + count, *mode == "incremental"));
    }
    if *mode == "route" {
        return Ok((k..k + count).map(|z| route(&p, &f, z)).collect());
    }
    if *mode == "segments" {
        return Ok(sections(&p, &f, k..k + count));
    }
    if *mode != "model" {
        return Err((0, "mode"));
    }
    let mut out = format!("model {} {}\n", p.len(), f.len());
    for [x, y, z] in p {
        writeln!(out, "v {x} {y} {z}").unwrap()
    }
    for (n, [i, j, k]) in f {
        writeln!(out, "f {n} {} {} {}", i + 1, j + 1, k + 1).unwrap()
    }
    Ok(out)
}
fn main() {
    let mut s = String::new();
    io::stdin().read_to_string(&mut s).unwrap();
    for block in s.split("\n%%\n") {
        match request(block) {
            Ok(text) => print!("{text}"),
            Err((n, msg)) => println!("error {n} {msg}"),
        }
        println!(".");
    }
}
#[derive(Clone, Copy, PartialEq, Eq, Hash)]
struct Q(i64, i64);
impl Q {
    fn new(a: i64, b: i64) -> Self {
        let (mut x, mut y) = (a.abs(), b.abs());
        while y != 0 {
            (x, y) = (y, x % y)
        }
        Q(a / b.signum() / x, b.abs() / x)
    }
}
impl std::fmt::Display for Q {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{}", self.0)?;
        if self.1 != 1 {
            write!(f, "/{}", self.1)?
        }
        Ok(())
    }
}
type Point = (Q, Q);
fn cut(points: &[P], tri: Tri, k: i64) -> Option<[Point; 2]> {
    let mut ends = Vec::new();
    for i in 0..3 {
        let (a, b) = (points[tri[i]], points[tri[(i + 1) % 3]]);
        let (za, zb) = (2 * a[2] - 2 * k - 1, 2 * b[2] - 2 * k - 1);
        if za.signum() != zb.signum() {
            let axis = |j: usize| Q::new(a[j] * zb - b[j] * za, zb - za);
            ends.push((axis(0), axis(1)));
        }
    }
    ends.try_into().ok()
}
fn sections(p: &[P], f: &[(usize, Tri)], heights: std::ops::Range<i64>) -> String {
    let mut out = String::new();
    for k in heights {
        let mut hits = std::collections::HashSet::new();
        let mut rows = String::new();
        for (i, (_, face)) in f.iter().enumerate() {
            if let Some([a, b]) = cut(p, *face, k) {
                hits.extend([a, b]);
                writeln!(rows, "segment {} {},{} {},{}", i + 1, a.0, a.1, b.0, b.1).unwrap();
            }
        }
        writeln!(out, "layer {k} {}", hits.len()).unwrap();
        out += &rows;
    }
    out
}

impl Ord for Q {
    fn cmp(&self, other: &Self) -> std::cmp::Ordering {
        (self.0 * other.1).cmp(&(self.1 * other.0))
    }
}
impl PartialOrd for Q {
    fn partial_cmp(&self, other: &Self) -> Option<std::cmp::Ordering> {
        Some(self.cmp(other))
    }
}
impl std::ops::Sub for Q {
    type Output = Self;
    fn sub(self, b: Self) -> Self {
        Self::new(self.0 * b.1 - self.1 * b.0, self.1 * b.1)
    }
}
fn lerp(a: Point, b: Point, y: Q) -> Q {
    let dx = b.0 - a.0;
    let dy = b.1 - a.1;
    let m = y - a.1;
    let delta = Q::new(dx.0 * m.0 * dy.1, dx.1 * m.1 * dy.0);
    let a = a.0;
    Q::new(a.0 * delta.1 + delta.0 * a.1, a.1 * delta.1)
}

fn route(p: &[P], faces: &[(usize, Tri)], k: i64) -> String {
    use std::collections::BTreeMap;
    let mut graph: BTreeMap<Point, Vec<Point>> = BTreeMap::new();
    let mut rows: BTreeMap<i64, Vec<Q>> = BTreeMap::new();
    for (_, face) in faces {
        if let Some([a, b]) = cut(p, *face, k) {
            graph.entry(a).or_default().push(b);
            graph.entry(b).or_default().push(a);
            for j in -64..64 {
                let y = Q(2 * j + 1, 2);
                if (a.1 <= y) != (b.1 <= y) {
                    rows.entry(j).or_default().push(lerp(a, b, y));
                }
            }
        }
    }
    let mut text = format!("layer {k}\n");
    while let Some((a, adj)) = graph.pop_first() {
        let mut next = *adj.iter().min().unwrap();
        let mut prev = a;
        write!(text, "loop {},{}", a.0, a.1).unwrap();
        while next != a {
            write!(text, " {},{}", next.0, next.1).unwrap();
            let pair = graph.remove(&next).unwrap();
            (prev, next) = (next, *pair.iter().find(|x| **x != prev).unwrap());
        }
        writeln!(text, " {},{}", a.0, a.1).unwrap();
    }
    let mut end = None;
    for (j, mut xs) in rows {
        xs.sort();
        assert_eq!(xs.len() % 2, 0);
        let y = Q(j * 2 + 1, 2);
        if j % 2 != 0 {
            xs.reverse()
        }
        let mut spans: Vec<(Q, Q)> = vec![];
        for pair in xs.chunks_exact(2) {
            let (a, b) = (pair[0], pair[1]);
            if a == b {
                continue;
            }
            if let Some(last) = spans.last_mut() {
                if last.1 == a {
                    last.1 = b;
                    continue;
                }
            }
            spans.push((a, b));
        }
        for (a, b) in spans {
            if let Some((x, h)) = end {
                writeln!(text, "travel {x},{h} {a},{y}").unwrap()
            }
            writeln!(text, "fill {a},{y} {b},{y}").unwrap();
            end = Some((b, y));
        }
    }
    text
}

fn workload(p: &[P], f: &[(usize, Tri)], heights: std::ops::Range<i64>, sweep: bool) -> String {
    let mut tests = 0;
    let mut visits = 0;
    let count = heights.end - heights.start;
    let spans = f
        .iter()
        .map(|(_, tri)| {
            let z = tri.map(|v| p[v][2]);
            (*z.iter().min().unwrap(), *z.iter().max().unwrap())
        })
        .collect::<Vec<_>>();
    let mut starts = Vec::new();
    let mut stops = Vec::new();
    if sweep {
        for (id, &(a, b)) in spans.iter().enumerate() {
            tests += 1;
            if a != b {
                starts.push((a, id));
                stops.push((b, id));
            }
        }
        starts.sort_unstable_by(|a, b| b.cmp(a));
        stops.sort_unstable_by(|a, b| b.cmp(a));
    }
    let mut active = std::collections::BTreeSet::new();
    let mut result = String::new();
    for k in heights {
        if sweep {
            while let Some(&(a, id)) = starts.last() {
                tests += 1;
                if a > k {
                    break;
                }
                active.insert(id);
                starts.pop();
            }
            while let Some(&(b, id)) = stops.last() {
                tests += 1;
                if b > k {
                    break;
                }
                active.remove(&id);
                stops.pop();
            }
        } else {
            active.clear();
            for (i, &(a, b)) in spans.iter().enumerate() {
                tests += 1;
                if (a..b).contains(&k) {
                    active.insert(i);
                }
            }
        }
        visits += active.len();
        let selected = active.iter().map(|i| f[*i]).collect::<Vec<_>>();
        result += &route(p, &selected, k);
    }
    let bytes = result.len();
    writeln!(
        result,
        "tests {tests} visits {visits} layers {count} bytes {bytes}"
    )
    .unwrap();
    result
}

// Recompute cuts in each scoped worker. Join all results before sorting.
// The serial witness uses exactly the same page and limit convention.
fn scoped(
    p: &[P],
    f: &[(usize, Tri)],
    heights: std::ops::Range<i64>,
    mode: &str,
    limit: usize,
) -> String {
    let width = if mode == "serial" { 1 } else { 4 };
    let mut parts = vec![Vec::new(); width];
    for (index, k) in heights.enumerate() {
        parts[index % width].push(k)
    }
    if mode == "reverse" {
        parts.reverse()
    }
    let rounds = parts.iter().map(Vec::len).max().unwrap() + 1;
    let mut active = vec![0; width];
    let mut peaks = active.clone();
    let mut visits = active.clone();
    let (mut peak, mut bytes, mut pending) = (0, 0, 0);
    let mut out = String::new();
    let mut written = 0;
    let mut failed = false;
    for i in 0..rounds {
        let mut replies = std::thread::scope(|s| {
            let jobs = parts
                .iter()
                .enumerate()
                .filter_map(|(id, band)| {
                    let k = *band.get(i)?;
                    Some(s.spawn(move || {
                        let count = f.iter().filter(|(_, t)| cut(p, *t, k).is_some()).count();
                        let body = if count > limit {
                            String::new()
                        } else {
                            route(p, f, k)
                        };
                        (k, id, count, body)
                    }))
                })
                .collect::<Vec<_>>();
            jobs.into_iter()
                .map(|job| job.join().unwrap())
                .collect::<Vec<_>>()
        });
        replies.sort_by_key(|r| r.0);
        bytes = bytes.max(replies.iter().map(|r| r.3.len()).sum::<usize>());
        pending = pending.max(replies.len());
        for (k, id, n, text) in replies {
            active[id] = n;
            visits[id] += n;
            peaks[id] = peaks[id].max(n);
            if !failed {
                if n > limit {
                    writeln!(out, "error layer {k} line 0 segment-limit {n} {limit}").unwrap();
                    failed = true;
                } else {
                    out.push_str(&text);
                    written += 1;
                }
            }
        }
        peak = peak.max(active.iter().sum::<usize>());
    }
    for (i, band) in parts.iter().enumerate() {
        writeln!(
            out,
            "end {i} {} {} {} {}",
            band.len(),
            visits[i],
            active[i],
            peaks[i]
        )
        .unwrap();
    }
    writeln!(
        out,
        "buffer {pending} {bytes} visits {} active {peak} rounds {rounds}",
        visits.iter().sum::<usize>()
    )
    .unwrap();
    let status = if failed { "incomplete" } else { "complete" };
    writeln!(out, "{status} {written}").unwrap();
    out
}
