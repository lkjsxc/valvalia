// Independent Rust replay over indices in the original key vector.
// The production witness still checks the textual trace by raw row scan.
use super::Map;
use std::{collections::HashMap, time::Instant};

#[derive(Default)]
struct Node {
    row: Option<usize>,
    edges: Vec<(usize, usize)>,
}

struct Input {
    rows: Vec<Vec<usize>>,
    nodes: Vec<Node>,
    keys: Vec<(usize, usize)>,
    wait: usize,
    end: usize,
}

fn prepare(map: &Map, events: &[(usize, &str)], end: usize) -> Input {
    let mut ids = HashMap::new();
    let mut intern = |word: &str| {
        let next = ids.len();
        *ids.entry(word.to_owned()).or_insert(next)
    };
    let mut nodes = vec![Node::default()];
    let mut rows = vec![];
    for (i, (_, path, _)) in map.rows.iter().enumerate() {
        let mut node = 0;
        let mut row = vec![];
        for word in path {
            let key = intern(word);
            row.push(key);
            node = match nodes[node].edges.iter().find(|e| e.0 == key) {
                Some(&(_, child)) => child,
                None => {
                    let child = nodes.len();
                    nodes[node].edges.push((key, child));
                    nodes.push(Node::default());
                    child
                }
            };
        }
        nodes[node].row = Some(i);
        rows.push(row);
    }
    for node in &mut nodes {
        node.edges.sort_unstable();
    }
    let keys = events.iter().map(|&(time, k)| (time, intern(k))).collect();
    Input { rows, nodes, keys, wait: map.wait, end }
}

#[derive(PartialEq, Eq)]
struct Record {
    row: Option<usize>,
    start: usize,
    stop: usize,
    time: usize,
    reason: &'static str,
}

#[derive(Default, PartialEq, Eq)]
struct Result {
    comparisons: usize,
    replayed: usize,
    timeouts: usize,
    peak: usize,
    records: Vec<Record>,
}

fn step(data: &Input, node: usize, key: usize, count: &mut usize) -> Option<usize> {
    let edges = &data.nodes[node].edges;
    let mut range = 0..edges.len();
    while !range.is_empty() {
        let i = range.start + range.len() / 2;
        *count += 1;
        match key.cmp(&edges[i].0) {
            std::cmp::Ordering::Less => range.end = i,
            std::cmp::Ordering::Greater => range.start = i+1,
            std::cmp::Ordering::Equal => return Some(edges[i].1),
        }
    }
    None
}

fn scan(data: &Input, from: usize, to: usize, count: &mut usize) -> (Option<usize>, bool) {
    let mut res = (None, false);
    'row: for (i, path) in data.rows.iter().enumerate() {
        if path.len() < to-from { continue; }
        for (k, input) in path.iter().zip(&data.keys[from..to]) {
            *count += 1;
            if *k != input.1 { continue 'row; }
        }
        if path.len() == to-from { res.0 = Some(i) } else { res.1 = true }
    }
    res
}

fn run(data: &Input, indexed: bool) -> Result {
    let mut result = Result::default();
    let mut from = 0;
    let mut known = 0;
    // On a fallback, rewind only the read cursor. The high water mark
    // gives the true decision time when the next row is already complete.
    while from < data.keys.len() {
        let mut node = 0;
        let mut best = None;
        let mut to = from;
        let (time, reason) = loop {
            if to < known { result.replayed += 1; }
            to += 1;
            known = known.max(to);
            result.peak = result.peak.max(to - from);
            let (at, longer) = if indexed {
                match step(data, node, data.keys[to-1].1, &mut result.comparisons) {
                    None => (None, false),
                    Some(n) => {
                        node = n;
                        (data.nodes[n].row, !data.nodes[n].edges.is_empty())
                    }
                }
            } else {
                scan(data, from, to, &mut result.comparisons)
            };
            best = at.or(best);
            if !longer {
                let why = if at.is_some() { "exact" }
                          else if to == from+1 { "unbound" }
                          else { "mismatch" };
                break (data.keys[known-1].0, why);
            }
            let expiry = data.keys[to-1].0 + data.wait;
            if expiry <= data.keys.get(to).map_or(data.end, |k| k.0) {
                break (expiry, "timeout");
            }
            if to == data.keys.len() { break (data.end, "end"); }
        };
        let stop = from + best.map_or(1, |i| data.rows[i].len());
        result.records.push(Record { row: best, start: from, stop, time, reason });
        from = stop;
    }
    // A timeout can expose several answers at the same deadline.
    let mut last_timeout = None;
    let mut floor = 0;
    for d in &mut result.records {
        if d.reason == "timeout" && last_timeout != Some(d.time) {
            result.timeouts += 1;
            last_timeout = Some(d.time);
        }
        floor = floor.max(d.time);
        d.time = floor;
    }
    result
}

pub fn measure(map: &Map, keys: &[(usize, &str)], end: usize) -> String {
    let data = prepare(map, keys, end);
    let mut outcomes: [Option<Result>; 2] = [None, None];
    let mut times = [vec![], vec![]];
    for index in [0,1,1,0,0,1] {
        let start = Instant::now();
        let r = run(std::hint::black_box(&data), index == 1);
        times[index].push(start.elapsed().as_nanos());
        if let Some(old) = &outcomes[index] { assert!(&r == old); }
        outcomes[index] = Some(r);
    }
    let [Some(a), Some(b)] = outcomes else { unreachable!() };
    assert!(a.records == b.records);
    let mut text = String::new();
    for (label, r, t) in [("scan", &a, &times[0]), ("tree", &b, &times[1])] {
        text += &format!("{label} {} {} {} {} {} {} {} {}\n", r.comparisons,
                         r.replayed, r.timeouts, r.records.len(), r.peak, t[0], t[1], t[2]);
    }
    for r in &a.records {
        let (kind, name) = match r.row {
            Some(i) => ("action", map.rows[i].0),
            None => ("literal", keys[r.start].1),
        };
        text += &format!("{} {kind} {name} {} {} {} {}\n",
                        map.name, r.start + 1, r.stop, r.time, r.reason);
    }
    assert!(text.ends_with(&super::trace(map, keys, end, true)));
    text
}
