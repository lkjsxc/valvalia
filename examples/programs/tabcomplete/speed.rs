use super::*;
use std::io::Read;
use std::time::Instant;

fn build(src: &[Source]) -> Vec<Vec<usize>> {
    src.iter()
        .map(|s| {
            let mut ids: Vec<_> = (0..s.rows.len()).collect();
            ids.sort_by_key(|&i| s.rows[i].name);
            ids
        })
        .collect()
}

fn trial(sources: &[Source], edits: &[(&str, usize)], mode: usize) -> Answer<()> {
    let started = Instant::now();
    let mut order = if mode == 2 { build(sources) } else { vec![] };
    let mut examined = 0;
    let mut copied = 0;
    let mut pages = 0;
    let mut results = vec![];
    let mut stale = vec![];
    for (i, &(raw, pos)) in edits.iter().enumerate() {
        if mode == 1 {
            order = build(sources);
        }
        let words = scan(raw)?;
        let q = locate(&words, pos)?;
        let left = q.left.to_owned();
        let right = q.right.to_owned();
        copied += left.len() + right.len() + q.cmd.len();
        let mut found = vec![];
        for (k, src) in sources.iter().enumerate() {
            pages += 1;
            let mut ids: Vec<_> = if mode == 0 {
                (0..src.rows.len()).collect()
            } else {
                let start = order[k].partition_point(|&j| src.rows[j].name < left.as_str());
                order[k][start..]
                    .iter()
                    .copied()
                    .take_while(|&j| src.rows[j].name.starts_with(&left))
                    .collect()
            };
            if mode != 0 {
                ids.sort_unstable();
            }
            examined += ids.len();
            for j in ids {
                let row = &src.rows[j];
                if row.cmd == q.cmd
                    && row.arg == q.index
                    && row
                        .name
                        .strip_prefix(&left)
                        .and_then(|s| s.strip_suffix(&right))
                        .is_some()
                {
                    copied += row.name.len();
                    found.push((row.name.to_owned(), src.id, j));
                }
            }
        }
        if i == 0 {
            stale = found;
            continue;
        }
        found.sort_unstable();
        found.dedup_by(|a, b| a.0 == b.0);
        let mut changes = vec![];
        for (name, _, _) in &found {
            let mut changed = raw.to_owned();
            let token = format!("{name:?}");
            changed.replace_range(q.start..q.end, &token);
            let checked = scan(&changed)?;
            assert_eq!(&checked[q.index].text, name);
            changes.push((q.start + token.len(), changed));
        }
        results.push((found, changes));
    }
    let ns = started.elapsed().as_nanos();
    let builds = [0, edits.len() * sources.len(), sources.len()][mode];
    let mut out = format!(
        "counts {examined} {copied} {pages} {} {builds}\n",
        stale.len()
    );
    for ((hits, changes), &(raw, pos)) in results.iter().zip(&edits[1..]) {
        let words = scan(raw)?;
        let q = locate(&words, pos)?;
        writeln!(out, "matches {}", hits.len()).unwrap();
        for ((name, key, row), (cursor, line)) in hits.iter().zip(changes) {
            describe(&mut out, &q, (name, *key, *row));
            writeln!(out, "edit {cursor} {}", field(line)).unwrap();
        }
    }
    println!("{out}ns {ns}");
    Ok(())
}

pub fn benchmark() -> Answer<()> {
    let mut data = String::new();
    io::stdin().read_to_string(&mut data).unwrap();
    let mut r = Reader { data: &data, at: 0 };
    for _ in 0..r.num(8)? {
        let mut sources = vec![];
        for _ in 0..r.num(8)? {
            sources.push(source(&mut r)?);
        }
        let mut queries = vec![];
        for _ in 0..r.num(128)? {
            let cursor = r.num(512)?;
            queries.push((r.text(512, true)?, cursor));
        }
        for mode in 0..3 {
            trial(&sources, &queries, mode)?;
        }
    }
    assert_eq!(r.at, data.len());
    Ok(())
}
