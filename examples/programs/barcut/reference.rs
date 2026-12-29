//! Independent Rust comparison. The timed trials use the serial frontier.
//! The plain command splits by first choice across a scoped pair.
use super::{Job, Result};
use std::collections::BTreeMap;
use std::time::Instant;

#[derive(Default, Clone, PartialEq, Eq, PartialOrd, Ord)]
struct Answer(usize, usize, Vec<usize>);

fn show(answer: &Option<Answer>) -> String {
    match answer {
        None => "none".into(),
        Some(Answer(cost, cuts, ids)) => {
            let mut s = format!("best {cost} {cuts}");
            for id in ids {
                s.push_str(&format!(" {id}"));
            }
            s
        }
    }
}

fn offer(best: &mut Option<Answer>, a: Answer) {
    if best.as_ref().is_none_or(|old| a < *old) {
        *best = Some(a);
    }
}

#[derive(Clone)]
struct Position {
    free: Vec<usize>,
    answer: Answer,
}

impl Position {
    fn new(j: &Job) -> Self {
        Self {
            free: j.bars.iter().map(|&(_, size)| size).collect(),
            answer: Answer::default(),
        }
    }

    fn using(&self, j: &Job, i: usize) -> Option<Self> {
        let p = j.parts[self.answer.2.len()].1;
        let rest = self.free[i].checked_sub(p)?;
        let mut next = self.clone();
        next.free[i] = if rest == 0 {
            0
        } else {
            rest.checked_sub(j.saw)?
        };
        let (id, length) = j.bars[i];
        if self.free[i] == length {
            next.answer.0 += length;
        }
        next.answer.1 += usize::from(rest > 0);
        next.answer.2.push(id);
        Some(next)
    }
}

// A failed opening is one visit. All later nodes are feasible prefixes.
struct Walk {
    stack: Vec<Option<Position>>,
    best: Option<Answer>,
}

impl Walk {
    fn start(j: &Job, i: usize) -> Self {
        Self {
            stack: vec![Position::new(j).using(j, i)],
            best: None,
        }
    }

    fn advance(&mut self, j: &Job, n: usize) -> usize {
        let mut visits = 0;
        while visits < n {
            let Some(node) = self.stack.pop() else { break };
            visits += 1;
            if let Some(p) = node {
                if p.answer.2.len() == j.parts.len() {
                    offer(&mut self.best, p.answer);
                } else {
                    for i in (0..j.bars.len()).rev() {
                        if let Some(child) = p.using(j, i) {
                            self.stack.push(Some(child));
                        }
                    }
                }
            }
        }
        visits
    }
}

fn verify(j: &Job, answer: &Answer) {
    let mut free: BTreeMap<_, _> = j.bars.iter().copied().collect();
    let mut seen = std::collections::BTreeSet::new();
    let (mut cost, mut cuts) = (0, 0);
    assert_eq!(answer.2.len(), j.parts.len());
    for (id, (_, size)) in answer.2.iter().zip(&j.parts) {
        let remaining = free.get_mut(id).unwrap();
        if seen.insert(id) {
            cost += *remaining;
        }
        *remaining = remaining.checked_sub(*size).unwrap();
        if *remaining > 0 {
            *remaining = remaining.checked_sub(j.saw).unwrap();
            cuts += 1;
        }
    }
    assert_eq!((cost, cuts), (answer.0, answer.1));
}

fn group(j: &Job, start: usize, limit: usize) -> Option<(usize, Option<Answer>)> {
    let mut best = None;
    let mut used = 0;
    for i in (start..j.bars.len()).step_by(2) {
        let mut branch = Walk::start(j, i);
        used += branch.advance(j, limit - used);
        if !branch.stack.is_empty() {
            return None;
        }
        if let Some(plan) = branch.best {
            offer(&mut best, plan);
        }
    }
    Some((used, best))
}

pub(super) fn scoped(j: &Job, limit: usize) -> Result<String> {
    if j.parts.is_empty() {
        return Ok("best 0 0".into());
    }
    let (a, b) = std::thread::scope(|scope| {
        let handle = scope.spawn(|| group(j, 0, limit));
        let local = group(j, 1, limit);
        (handle.join().unwrap(), local)
    });
    let (Some((x, mut best)), Some((y, other))) = (a, b) else {
        return Ok("limit".into());
    };
    if x + y > limit {
        return Ok("limit".into());
    }
    if let Some(plan) = other {
        offer(&mut best, plan);
    }
    if let Some(plan) = &best {
        verify(j, plan);
    }
    Ok(show(&best))
}

type Table = BTreeMap<(usize, Vec<usize>), Option<Answer>>;

#[derive(Default)]
struct Stats {
    visits: usize,
    closed: usize,
    reused: usize,
    replies: usize,
    bytes: usize,
    best: Option<Answer>,
}

impl Stats {
    fn report(&mut self, plan: &Option<Answer>, done: bool) {
        self.replies += 1;
        self.closed += usize::from(done);
        if let Some(a) = plan {
            self.bytes += show(plan).len();
            offer(&mut self.best, a.clone());
        }
    }
}

fn saved(j: &Job, p: &Position, cache: &mut Table, stats: &mut Stats) -> Result<Option<Answer>> {
    let depth = p.answer.2.len();
    let key = (depth, p.free.clone());
    if let Some(hit) = cache.get(&key) {
        stats.reused += 1;
        return Ok(hit.clone());
    }
    let mut best = None;
    if depth == j.parts.len() {
        best = Some(Answer::default());
    } else {
        for i in 0..j.bars.len() {
            if let Some(child) = p.using(j, i) {
                if stats.visits == 100_000 {
                    return Err("limit".into());
                }
                stats.visits += 1;
                if let Some(mut tail) = saved(j, &child, cache, stats)? {
                    tail.0 += child.answer.0 - p.answer.0;
                    tail.1 += child.answer.1 - p.answer.1;
                    tail.2.insert(0, j.bars[i].0);
                    offer(&mut best, tail);
                }
            }
        }
    }
    if cache.len() < 4096 {
        cache.insert(key, best.clone());
    }
    Ok(best)
}

pub(super) fn bench(j: &Job, policy: &str, q: usize) -> Result<String> {
    let start = Instant::now();
    let mut stats = Stats::default();
    let mut cache = Table::new();
    if j.parts.is_empty() {
        stats.best = Some(Answer::default());
    } else {
        for i in 0..j.bars.len() {
            if policy == "saved" {
                if stats.visits == 100_000 {
                    return Err("limit".into());
                }
                stats.visits += 1;
                let best = match Position::new(j).using(j, i) {
                    None => None,
                    Some(p) => saved(j, &p, &mut cache, &mut stats)?.map(|mut answer| {
                        answer.0 += p.answer.0;
                        answer.1 += p.answer.1;
                        answer.2.insert(0, j.bars[i].0);
                        answer
                    }),
                };
                stats.report(&best, true);
                continue;
            }
            let mut walk = Walk::start(j, i);
            let mut total = 0;
            loop {
                total += q;
                let n = match policy {
                    "plain" => 100_000,
                    "keep" => q,
                    "restart" => {
                        walk = Walk::start(j, i);
                        total
                    }
                    _ => return Err("policy".into()),
                };
                stats.visits += walk.advance(j, n.min(100_000 - stats.visits));
                let done = walk.stack.is_empty();
                stats.report(&walk.best, done);
                if done {
                    break;
                }
                if stats.visits == 100_000 {
                    return Err("limit".into());
                }
            }
        }
    }
    let elapsed = start.elapsed().as_nanos();
    if let Some(a) = &stats.best {
        verify(j, a);
    }
    Ok(format!(
        "visits {} closed {} reused {} replies {} bytes {} {} ns {elapsed}",
        stats.visits,
        stats.closed,
        stats.reused,
        stats.replies,
        stats.bytes,
        show(&stats.best)
    ))
}
