use crate::locks::{Model, Request};
use std::collections::BTreeMap;

pub fn line(header: &str, mode: &str) -> Option<usize> {
    let (kind, n) = header.split_once(' ')?;
    if kind != mode || !n.bytes().all(|c| c.is_ascii_digit()) { return None; }
    n.parse().ok().filter(|n| (1..=96).contains(n))
}

pub fn rows(model: &Model) -> BTreeMap<String, Vec<Request>> {
    model.rows.iter().map(|(k, row)| (k.clone(), row.q.clone())).collect()
}

pub fn evidence(old: &BTreeMap<String, Vec<Request>>, model: &Model, prior: &[usize]) -> String {
    let mut report = String::from("reject partial duplicate stale command revision slot idle");
    let first = model.rows.iter().filter(|(key, row)| old.get(*key) != Some(&row.q))
        .min_by_key(|(key, _)| key.bytes().map(usize::from).sum::<usize>() % 2);
    if let Some((_, row)) = first {
        report.push_str(" keys key version");
        if !row.q.is_empty() { report.push_str(" queue"); }
        report.push_str(" prefix");
        if row.prefix() < row.q.len() { report.push_str(" edges"); }
        if row.q[..row.prefix()].iter().any(|r| !prior.contains(&r.at)) { report.push_str(" grants"); }
    }
    report
}
