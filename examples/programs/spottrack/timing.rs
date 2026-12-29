// Independently enumerate local pairings. Unlike the prefix table,
// group finished pairings by actual signed tags only at the leaves.
use super::{cost, forecast, search, Answer, Frame, Point, Track};
use std::collections::{BTreeMap, BTreeSet};
use std::time::Instant;

type Plan = Vec<Option<(i64, i64)>>;
type Offers = BTreeMap<BTreeSet<i64>, Plan>;

fn key(items: &Plan) -> (usize, i64, Vec<OptionKey>) {
    (
        items.iter().filter(|p| p.is_none()).count(),
        items.iter().flatten().map(|p| p.1).sum(),
        items
            .iter()
            .map(|p| p.map_or(OptionKey::Miss, |(tag, _)| OptionKey::Tag(tag)))
            .collect(),
    )
}

#[derive(Eq, PartialEq, Ord, PartialOrd)]
enum OptionKey {
    Tag(i64),
    Miss,
}

fn retain(offers: &mut Offers, used: &BTreeSet<i64>, plan: &Plan) {
    if offers.get(used).is_none_or(|old| key(plan) < key(old)) {
        offers.insert(used.clone(), plan.clone());
    }
}

fn local(points: &[Point], frame: &Frame, radius: i64, ranks: &[usize]) -> Offers {
    fn walk(
        remaining: &[usize],
        edges: &[Vec<(i64, i64)>],
        taken: &mut BTreeSet<i64>,
        plan: &mut Plan,
        offers: &mut Offers,
    ) {
        if let Some((&i, rest)) = remaining.split_first() {
            walk(rest, edges, taken, plan, offers);
            for &(k, c) in &edges[i] {
                if taken.insert(k) {
                    plan[i] = Some((k, c));
                    walk(rest, edges, taken, plan, offers);
                    plan[i] = None;
                    taken.remove(&k);
                }
            }
        } else {
            retain(offers, taken, plan);
        }
    }
    let mut edges = vec![vec![]; points.len()];
    for &i in ranks {
        for (&k, &p) in frame {
            let c = cost(points[i], p);
            if c <= 4 * radius * radius {
                edges[i].push((k, c));
            }
        }
    }
    let mut offers = Offers::new();
    walk(
        ranks,
        &edges,
        &mut BTreeSet::new(),
        &mut vec![None; points.len()],
        &mut offers,
    );
    offers
}

pub(super) fn grouped(
    points: &[Point],
    frame: &Frame,
    radius: i64,
    groups: &[Vec<usize>],
    reverse: bool,
    mut visit: impl FnMut(usize, &Offers),
) -> (Answer, usize, usize) {
    let mut replies = std::thread::scope(|scope| {
        let jobs: Vec<_> = groups
            .iter()
            .enumerate()
            .map(|(i, ranks)| scope.spawn(move || (i, local(points, frame, radius, ranks))))
            .collect();
        jobs.into_iter()
            .map(|job| job.join().unwrap())
            .collect::<Vec<_>>()
    });
    if reverse {
        replies.reverse();
    }
    let mut entries = 0;
    let mut combinations = 0;
    let mut prefix = Offers::from([(BTreeSet::new(), vec![None; points.len()])]);
    for (i, reply) in replies {
        visit(i, &reply);
        entries += reply.len();
        let mut merged = Offers::new();
        for (taken, prior) in &prefix {
            for (used, new) in &reply {
                if !used.is_disjoint(taken) {
                    continue;
                }
                combinations += 1;
                let mut plan = prior.clone();
                for &j in &groups[i] {
                    plan[j] = new[j];
                }
                retain(&mut merged, &used.union(taken).copied().collect(), &plan);
            }
        }
        prefix = merged;
    }
    let choices = prefix.into_values().min_by_key(key).unwrap();
    let cost = choices.iter().flatten().map(|p| p.1).sum();
    let hits = choices.iter().flatten().count();
    (
        Answer {
            choices,
            hits,
            cost,
        },
        entries,
        combinations,
    )
}

pub(super) fn run(line: &str) {
    let mut rows = line.split('|');
    let args: Vec<_> = rows.next().unwrap().split_whitespace().collect();
    let radius: i64 = args[1].parse().unwrap();
    let mut tracks: Vec<Track> = Vec::new();
    let mut serial = 0;
    let mut split = 0;
    let mut entries = 0;
    let mut combinations = 0;
    let mut peak = 0;
    for (n, raw) in rows.enumerate() {
        let frame = super::parse(raw, n + 1).unwrap();
        let active: Vec<_> = tracks
            .iter()
            .enumerate()
            .filter(|(_, t)| t.missed < 2)
            .collect();
        let p: Vec<_> = active.iter().map(|(_, t)| forecast(&t.path, n)).collect();
        let mut groups = vec![Vec::new(); 2];
        for (rank, (id, _)) in active.iter().enumerate() {
            groups[id % 2].push(rank);
        }
        let start = Instant::now();
        let reference = search(&p, &frame, radius);
        serial += start.elapsed().as_nanos();
        let start = Instant::now();
        let (answer, e, c) = grouped(&p, &frame, radius, &groups, false, |_, _| {});
        split += start.elapsed().as_nanos();
        entries += e;
        combinations += c;
        peak = peak.max(e);
        assert_eq!(reference.choices, answer.choices);
        let mut code = 0usize;
        let mut left = frame.clone();
        let ids: Vec<_> = active.into_iter().map(|(id, _)| id).collect();
        for (i, (id, item)) in ids.into_iter().zip(answer.choices).enumerate() {
            let t = &mut tracks[id];
            let digit = if let Some((k, c)) = item {
                t.path.push((n, k, left.remove(&k).unwrap(), c));
                t.missed = 0;
                frame.keys().position(|tag| *tag == k).unwrap() + 1
            } else {
                t.missed += 1;
                7
            };
            code |= digit << (3 * (11 - i));
        }
        for (k, p) in left {
            tracks.push(Track {
                path: vec![(n, k, p, 0)],
                ..Track::default()
            });
        }
        println!("{n} {code} {}", answer.cost);
    }
    println!("rust {serial} {split} {entries} {combinations} {peak}");
}
