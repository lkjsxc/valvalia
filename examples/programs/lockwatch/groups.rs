use crate::locks::Edge;
use std::collections::{BTreeSet, VecDeque};
use std::fmt::Write;

fn closure(edges: &[Edge], start: usize) -> BTreeSet<usize> {
    let mut reached = BTreeSet::from([start]);
    loop {
        let count = reached.len();
        for edge in edges {
            if reached.contains(&edge.src.id) {
                reached.insert(edge.dst.id);
            }
        }
        if count == reached.len() {
            return reached;
        }
    }
}

pub fn groups(edges: &[Edge]) -> Vec<Vec<usize>> {
    let mut candidates: BTreeSet<_> = edges.iter().map(|e| e.src.id).collect();
    let mut groups = vec![];
    while let Some(start) = candidates.pop_first() {
        let group: Vec<_> = closure(edges, start)
            .into_iter()
            .filter(|&v| closure(edges, v).contains(&start))
            .collect();
        for v in &group {
            candidates.remove(v);
        }
        if group.len() > 1 {
            groups.push(group);
        }
    }
    groups
}

pub fn cycle(edges: &[Edge], start: usize) -> Vec<usize> {
    let mut queue = VecDeque::from([vec![start]]);
    let mut seen = BTreeSet::from([start]);
    while let Some(path) = queue.pop_front() {
        let next: BTreeSet<_> = edges
            .iter()
            .filter(|e| e.src.id == *path.last().unwrap())
            .map(|e| e.dst.id)
            .collect();
        for v in next {
            let mut extended = path.clone();
            extended.push(v);
            if v == start {
                return extended;
            }
            if seen.insert(v) {
                queue.push_back(extended);
            }
        }
    }
    unreachable!()
}

pub fn report(edges: &[Edge], out: &mut String) {
    for group in groups(edges) {
        let path = cycle(edges, group[0]);
        for (name, ids) in [("group", group), ("cycle", path.clone())] {
            out.push_str(name);
            for id in ids {
                write!(out, " {id}").unwrap();
            }
            out.push('\n');
        }
        for pair in path.windows(2) {
            let e = edges.iter().find(|e| [e.src.id, e.dst.id] == pair).unwrap();
            writeln!(out, "via {}", e.evidence()).unwrap();
        }
    }
}
