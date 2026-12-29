use crate::locks::{ticket, Model};
use std::fmt::Write;

pub fn line(header: &str, mode: &str) -> Option<usize> {
    let (kind, n) = header.split_once(' ')?;
    if kind != mode || !n.bytes().all(|c| c.is_ascii_digit()) {
        return None;
    }
    n.parse().ok().filter(|n| (1..=96).contains(n))
}

pub fn evidence(old: &Model, model: &Model, prior: &[usize]) -> String {
    let mut report = String::from("reject partial duplicate stale command revision slot idle");
    let mut changes = model
        .rows
        .iter()
        .filter(|(k, r)| old.rows.get(*k) != Some(*r))
        .collect::<Vec<_>>();
    let slot = |key: &String| key.bytes().map(usize::from).sum::<usize>() % 2;
    changes.sort_by_key(|(k, _)| slot(k));
    if let Some((_, row)) = changes.first() {
        report.push_str(" keys key version row origin");
        if !row.q.is_empty() {
            report.push_str(" queue since");
        }
        report.push_str(" prefix");
        if row.prefix() < row.q.len() {
            report.push_str(" edges");
        }
        if row.q[..row.prefix()].iter().any(|r| !prior.contains(&r.at)) {
            report.push_str(" grants");
        }
        report.push_str(" coverage");
    }
    let before = old.edges();
    let after = model.edges();
    for (key, row) in changes {
        let n = slot(key);
        for r in &row.q[..row.prefix()] {
            if !prior.contains(&r.at) {
                write!(
                    report,
                    "\nlate {n} missed grant {} {}",
                    row.label,
                    ticket(r)
                )
                .unwrap();
            }
        }
        for (kind, left, right) in [("stale", &before, &after), ("missed", &after, &before)] {
            for edge in left {
                if edge.label == row.label && !right.contains(edge) {
                    write!(report, "\nlate {n} {kind} edge {}", edge.evidence()).unwrap();
                }
            }
        }
    }
    report
}
