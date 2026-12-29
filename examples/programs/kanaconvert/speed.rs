//! Timing witness for speed.vva. The Rust reference solves from the right,
//! so it retains match rows and recomputes optimal continuations.
use super::*;
use std::time::Instant;

#[derive(Default)]
struct Node {
    arcs: Vec<(char, usize)>,
    ids: Vec<usize>,
}
#[derive(Default)]
struct Stats {
    comparisons: usize,
    extensions: usize,
    retained: usize,
}

fn index(keys: &[Vec<char>]) -> Vec<Node> {
    let mut nodes = vec![Node::default()];
    for (id, key) in keys.iter().enumerate() {
        let mut node = 0;
        for &c in key.iter().rev() {
            node = match nodes[node].arcs.binary_search_by_key(&c, |e| e.0) {
                Ok(i) => nodes[node].arcs[i].1,
                Err(i) => {
                    let child = nodes.len();
                    nodes[node].arcs.insert(i, (c, child));
                    nodes.push(Node::default());
                    child
                }
            };
        }
        nodes[node].ids.push(id);
    }
    nodes
}
fn look(nodes: &[Node], chars: &[char], max: usize, work: &mut usize) -> Vec<usize> {
    let mut found = vec![];
    let mut at = 0;
    for &c in chars.iter().rev().take(max) {
        let arcs = &nodes[at].arcs;
        let mut lo = 0;
        let mut hi = arcs.len();
        while lo < hi {
            let mid = (lo + hi) / 2;
            *work += 1;
            if arcs[mid].0 < c {
                lo = mid + 1
            } else {
                hi = mid
            }
        }
        if lo == arcs.len() {
            break;
        }
        *work += 1;
        if arcs[lo].0 != c {
            break;
        }
        at = arcs[lo].1;
        found.extend_from_slice(&nodes[at].ids);
    }
    found
}
fn scan(keys: &[Vec<char>], chars: &[char], work: &mut usize) -> Vec<usize> {
    let mut found = vec![];
    for (id, key) in keys.iter().enumerate() {
        if let Some(from) = chars.len().checked_sub(key.len()) {
            if key.iter().zip(&chars[from..]).all(|(a, b)| {
                *work += 1;
                a == b
            }) {
                found.push(id)
            }
        }
    }
    found
}
fn trial(b: &Book, edits: &[(&str, &str)], indexed: bool) -> (String, Stats) {
    let mut s = String::new();
    let mut out = String::new();
    let mut stats = Stats::default();
    let keys = b
        .entries
        .iter()
        .map(|w| w.key.chars().collect::<Vec<_>>())
        .collect::<Vec<_>>();
    let max = keys.iter().map(Vec::len).max().unwrap_or(0);
    let nodes = indexed.then(|| index(&keys));
    let mut rows: Vec<Vec<Edge>> = vec![];
    let mut work = 0;
    for &(op, arg) in edits {
        match op {
            "+" => s.push_str(arg),
            "-" => {
                for _ in 0..arg.parse::<usize>().unwrap() {
                    s.pop().unwrap();
                }
            }
            _ => panic!("unknown edit"),
        }
        let chars: Vec<_> = s.chars().collect();
        assert!(chars.len() <= 256);
        let offsets: Vec<_> = s.char_indices().map(|x| x.0).chain([s.len()]).collect();
        if !indexed {
            rows.clear()
        }
        if rows.len() > chars.len() {
            rows.truncate(chars.len());
            for r in &mut rows {
                r.retain(|e| e.hi <= chars.len())
            }
        }
        stats.retained += rows.len();
        work += (chars.len() - rows.len()) * (1 + keys.len());
        assert!(work <= 65536);
        for i in rows.len()..chars.len() {
            let hi = i + 1;
            let hits = match &nodes {
                Some(trie) => look(trie, &chars[..hi], max, &mut stats.comparisons),
                None => scan(&keys, &chars[..hi], &mut stats.comparisons),
            };
            rows.push(vec![Edge {
                id: keys.len() + i,
                lo: i,
                hi,
                first: offsets[i],
                last: offsets[hi],
                key: chars[i].into(),
                value: chars[i].into(),
                class: 0,
                price: 9,
            }]);
            for id in hits {
                let w = &b.entries[id];
                let lo = hi - keys[id].len();
                rows[lo].push(Edge {
                    id,
                    lo,
                    hi,
                    first: offsets[lo],
                    last: offsets[hi],
                    key: w.key.clone(),
                    value: w.value.clone(),
                    class: w.class,
                    price: w.base,
                });
            }
        }
        for p in best(b, &rows, &mut stats.extensions) {
            p.show(b, &mut out)
        }
        out.push_str("end\n");
        assert!(out.len() <= 1048576);
    }
    (out, stats)
}
pub(super) fn measure() {
    let mut text = String::new();
    io::stdin().take(2097153).read_to_string(&mut text).unwrap();
    assert!(text.len() <= 2097152);
    for (i, line) in text.lines().enumerate() {
        assert!(i < 8 && line.len() <= 32768);
        let mut r = Reader {
            cells: line.split('\t').enumerate(),
            n: 0,
        };
        let b = read_book(&mut r).unwrap();
        let mut edits = vec![];
        while let Some((_, op)) = r.cells.next() {
            edits.push((op, r.take().unwrap()))
        }
        assert!((1..=128).contains(&edits.len()));
        let t = Instant::now();
        let (x, a) = trial(&b, &edits, false);
        let first = t.elapsed().as_nanos();
        let t = Instant::now();
        let (y, b) = trial(&b, &edits, true);
        let second = t.elapsed().as_nanos();
        assert_eq!(x, y);
        print!("{x}");
        println!(
            "scan {} {} {} {} {first}",
            a.comparisons,
            a.extensions,
            a.retained,
            x.len()
        );
        println!(
            "index {} {} {} {} {second}",
            b.comparisons,
            b.extensions,
            b.retained,
            y.len()
        );
    }
}
