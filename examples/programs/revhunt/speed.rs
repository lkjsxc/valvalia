// Called by the witness with --speed. Reuse the independent graph walk
// and the same evidence semantics as its transcript mode.
use super::{all, Evidence, Graph, Score};
use std::time::Instant;

fn shrink(old: &[Score], e: &Evidence) -> Vec<Score> {
    let mut next = vec![];
    for row in old {
        if row.ids.iter().any(|&id| e.closed[id]) {
            continue;
        }
        let mut groups = row.groups.clone();
        for g in &mut groups {
            g.retain(|id| e.live.contains(id));
        }
        if (0..row.ids.len()).any(|bit| {
            let count = groups
                .iter()
                .enumerate()
                .filter(|(k, _)| k & (1 << bit) != 0)
                .map(|(_, g)| g.len())
                .sum::<usize>();
            count == 0 || count == e.live.len()
        }) {
            continue;
        }
        next.push(Score {
            worst: groups.iter().map(Vec::len).max().unwrap(),
            squares: groups.iter().map(|g| g.len().pow(2)).sum(),
            ids: row.ids.clone(),
            groups,
        });
    }
    next
}

fn build(g: &Graph, e: &Evidence) -> Vec<Score> {
    all(g.names.len() - 2, 2)
        .into_iter()
        .filter(|ids| {
            ids.iter().all(|&t| {
                !e.closed[t]
                    && e.live.iter().any(|&c| g.fails(t, c))
                    && e.live.iter().any(|&c| !g.fails(t, c))
            })
        })
        .map(|ids| Score::predict(g, &e.live, ids))
        .collect()
}

pub fn series(g: &Graph, retain: bool) {
    let mut e = Evidence::start(g, 1);
    let mut old = vec![];
    for step in 0..4 {
        if step != 0 {
            let value = if step == 3 { "skip" } else { "pass" };
            assert!(e.report(g, g.names[step], value).starts_with("ok "));
        }
        let start = Instant::now();
        let updating = retain && step > 0;
        let next = if updating {
            shrink(&old, &e)
        } else {
            build(g, &e)
        };
        let mut top: Vec<&Score> = vec![];
        for row in &next {
            top.push(row);
            top.sort_by_key(|s| s.key());
            top.truncate(2);
        }
        let time = start.elapsed().as_nanos();
        assert_eq!(next, e.scores(g, 2));
        let visits = if updating {
            0
        } else {
            next.len() * e.live.len()
        };
        print!("{time} {}", super::cost(next.len(), visits, 1, top.len()));
        for row in top {
            print!(
                " {}+{}={}/{}",
                row.ids[0],
                row.ids.get(1).unwrap_or(&0),
                row.worst,
                row.squares
            );
        }
        println!();
        old = next;
    }
}
