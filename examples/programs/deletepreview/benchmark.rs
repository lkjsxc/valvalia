// Timing witness. Resolve names and build the buckets before starting
// the clock. Check every measured cause against the queue implementation.
use super::{Roots, Rows, causes, parse, request, trial};
use std::time::Instant;

#[derive(Copy, Clone)]
struct Edge {
    child: usize,
    parent: usize,
    field: usize,
}

#[derive(Default)]
struct Counts {
    visits: usize,
    proposals: usize,
    ties: usize,
    bytes: usize,
}

fn timed(rows: &Rows, roots: &Roots, repeats: usize, scan: bool) -> String {
    let ids: Vec<_> = rows.keys().copied().collect();
    let n = ids.len();
    let mut incoming = vec![Vec::new(); n];
    let mut fields = vec![];
    let mut retained = 2 * n;
    for (child, row) in rows.values().enumerate() {
        for (field, &(kind, to)) in row.fields.values().enumerate() {
            let mut edge = None;
            retained += 1 + usize::from(!to.is_empty());
            if kind == "cascade" {
                let parent = ids.binary_search(&to).unwrap();
                let link = Edge {
                    child,
                    parent,
                    field,
                };
                incoming[parent].push(link);
                edge = Some(link);
            }
            fields.push(edge);
        }
    }
    let initial: Vec<_> = roots
        .iter()
        .map(|s| ids.binary_search(s).unwrap())
        .collect();
    let expected = causes(rows, roots);
    let mut totals = Counts::default();
    let mut ns = 0;
    let mut answer = String::new();
    for _ in 0..repeats {
        let start = Instant::now();
        let mut d = vec![usize::MAX; n];
        let mut why = vec![None; n];
        let mut front = initial.clone();
        for &id in &front {
            d[id] = 0;
        }
        let mut depth = 0;
        while !front.is_empty() {
            let mut batch = vec![];
            if scan {
                for e in &fields {
                    totals.visits += 1;
                    if let Some(link) = e {
                        if d[link.parent] == depth && d[link.child] == usize::MAX {
                            batch.push(*link);
                        }
                    }
                }
            } else {
                for &id in &front {
                    for &link in &incoming[id] {
                        totals.visits += 1;
                        if d[link.child] == usize::MAX {
                            batch.push(link);
                        }
                    }
                }
            }
            totals.proposals += batch.len();
            totals.bytes += 64 + batch.len() * 24;
            front.clear();
            depth += 1;
            for Edge {
                child,
                parent,
                field,
            } in batch
            {
                let cause = (parent, field);
                if let Some(old) = why[child] {
                    totals.ties += 1;
                    why[child] = Some(cause.min(old));
                } else {
                    why[child] = Some(cause);
                    d[child] = depth;
                    front.push(child);
                }
            }
        }
        let mut order: Vec<_> = (0..n).filter(|&i| d[i] != usize::MAX).collect();
        order.sort_by_key(|&i| d[i]);
        std::hint::black_box(&order);
        ns += start.elapsed().as_nanos();
        assert_eq!(order.len(), expected.len());
        for i in order {
            let (p, k) = why[i]
                .map(|(p, k)| (ids[p], *rows[ids[i]].fields.keys().nth(k).unwrap()))
                .unwrap_or(("-", "-"));
            assert_eq!(expected[ids[i]], (d[i], p, k));
        }
        answer = trial(&mut rows.clone(), &expected);
    }
    format!(
        "ns {ns}\ncounts {} {} {} {retained} {}\n{answer}",
        totals.visits, totals.proposals, totals.ties, totals.bytes
    )
}

pub fn run(input: &str) {
    for line in input.lines() {
        let parts: Vec<_> = line.split('|').collect();
        let rows = parse(parts[2]).unwrap();
        let roots = request(&rows, parts[3]).unwrap();
        let repeat: usize = parts[1].parse().unwrap();
        assert!((1..=32).contains(&repeat));
        println!("{}\n.", timed(&rows, &roots, repeat, parts[0] == "scan"));
    }
}
