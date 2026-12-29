use crate::Grid;
use std::cmp::Reverse;
use std::collections::BinaryHeap;
use std::time::Instant;

const INF: usize = 256;
type Offer = (usize, usize, usize);

impl Grid {
    pub fn neighbors(&self, i: usize) -> impl Iterator<Item = usize> {
        let (w, n) = (self.w, self.z.len());
        [
            i.checked_sub(w),
            (i % w != 0).then(|| i - 1),
            (i % w != w - 1).then_some(i + 1),
            (i + w < n).then_some(i + w),
        ]
        .into_iter()
        .flatten()
    }

    pub fn boundary(&self) -> Vec<bool> {
        (0..self.z.len())
            .map(|i| self.neighbors(i).count() < 4)
            .collect()
    }

    // Independent full rebuild with repeated sweeps, decreasing from infinity.
    pub fn sweep(&self, open: &[bool]) -> Vec<usize> {
        let mut h = vec![INF; self.z.len()];
        loop {
            let mut changed = false;
            for i in 0..h.len() {
                let m = if open[i] {
                    0
                } else {
                    self.neighbors(i).map(|j| h[j]).min().unwrap()
                };
                let cost = m.max(self.z[i] as usize);
                if cost < h[i] {
                    h[i] = cost;
                    changed = true;
                }
            }
            if !changed {
                return h;
            }
        }
    }

    fn shortest(&self, open: &[bool], start: usize, threshold: usize) -> Option<Vec<usize>> {
        if self.z[start] as usize > threshold {
            return None;
        }
        let mut parent = vec![None; self.z.len()];
        let mut q = std::collections::VecDeque::from([start]);
        parent[start] = Some(start);
        while let Some(i) = q.pop_front() {
            if open[i] {
                let mut cells = vec![i];
                while *cells.last().unwrap() != start {
                    cells.push(parent[*cells.last().unwrap()].unwrap());
                }
                cells.reverse();
                return Some(cells);
            }
            for j in self.neighbors(i) {
                if parent[j].is_none() && self.z[j] as usize <= threshold {
                    parent[j] = Some(i);
                    q.push_back(j);
                }
            }
        }
        None
    }

    pub fn escape(&self, open: &[bool], start: usize, cost: usize) -> Vec<usize> {
        let route = self.shortest(open, start, cost).unwrap();
        assert_eq!(route.iter().map(|&i| self.z[i] as usize).max(), Some(cost));
        assert!(route
            .windows(2)
            .all(|p| self.neighbors(p[0]).any(|v| v == p[1])));
        assert!(cost == 0 || self.shortest(open, start, cost - 1).is_none());
        route
    }
}

#[derive(Default)]
pub struct Counts {
    removed: usize,
    visited: usize,
    messages: usize,
    rounds: usize,
}

impl Counts {
    fn print(&self, kind: &str, ns: u128) {
        println!(
            "{} {} {} {} {} {}",
            kind, self.removed, self.visited, self.messages, self.rounds, ns
        );
    }
}

struct Proposal {
    slot: usize,
    cells: Vec<(usize, usize)>,
    mail: Vec<Offer>,
    work: Counts,
}

struct Round<'a> {
    g: &'a Grid,
    open: &'a [bool],
    old: &'a [usize],
    mail: &'a [Offer],
    slots: usize,
    fresh: bool,
    added: Option<usize>,
}

impl Round<'_> {
    fn strip(&self, slot: usize) -> Proposal {
        let g = self.g;
        let lo = slot * g.w / self.slots;
        let hi = (slot + 1) * g.w / self.slots;
        let inside = |i| (lo..hi).contains(&(i % g.w));
        let offset = |i: usize| (i / g.w) * (hi - lo) + i % g.w - lo;
        let ids = (0..g.z.len()).filter(|&i| inside(i));
        let mut levels: Vec<_> = ids
            .clone()
            .map(|i| if self.fresh { INF } else { self.old[i] })
            .collect();
        let mut heap = BinaryHeap::new();
        let lower = |i: usize, h: usize, levels: &mut [usize], heap: &mut BinaryHeap<_>| {
            let candidate = h.max(g.z[i] as usize);
            if candidate < levels[offset(i)] {
                levels[offset(i)] = candidate;
                heap.push(Reverse((candidate, i)));
            }
        };
        if self.fresh {
            for i in ids.clone().filter(|&i| self.open[i]) {
                lower(i, 0, &mut levels, &mut heap);
            }
        } else if let Some(i) = self.added.filter(|&i| inside(i)) {
            lower(i, 0, &mut levels, &mut heap);
        }
        for &(_, to, value) in self.mail {
            if inside(to) {
                lower(to, value, &mut levels, &mut heap);
            }
        }
        let mut work = Counts::default();
        while let Some(Reverse((h, i))) = heap.pop() {
            work.removed += 1;
            if h != levels[offset(i)] {
                continue;
            }
            work.visited += 1;
            for next in g.neighbors(i).filter(|&j| inside(j)) {
                lower(next, h, &mut levels, &mut heap);
            }
        }
        let mut mail = vec![];
        let cells: Vec<_> = ids.zip(levels).collect();
        for &(i, h) in &cells {
            if self.fresh || h < self.old[i] {
                for j in g.neighbors(i).filter(|&j| !inside(j)) {
                    mail.push((i, j, h));
                }
            }
        }
        Proposal {
            slot,
            cells,
            mail,
            work,
        }
    }
}

pub fn strips(
    g: &Grid,
    open: &[bool],
    slots: usize,
    levels: &mut [usize],
    added: Option<usize>,
    reverse: bool,
) -> (Counts, Vec<Vec<usize>>) {
    let mut counts = Counts::default();
    let mut mail = vec![];
    let mut trace = vec![];
    loop {
        let phase = Round {
            g,
            open,
            old: levels,
            mail: &mail,
            slots,
            fresh: added.is_none() && counts.rounds == 0,
            added: if counts.rounds == 0 { added } else { None },
        };
        let mut batches = std::thread::scope(|s| {
            let jobs: Vec<_> = (0..slots)
                .map(|index| {
                    let p = &phase;
                    s.spawn(move || p.strip(index))
                })
                .collect();
            jobs.into_iter()
                .map(|job| job.join().unwrap())
                .collect::<Vec<_>>()
        });
        if reverse {
            batches.reverse();
        }
        let mut seen = vec![false; slots];
        for b in &batches {
            assert!(!seen[b.slot]);
            seen[b.slot] = true;
            for &(i, j, h) in &b.mail {
                assert_eq!(i.abs_diff(j), 1);
                assert_eq!(i / g.w, j / g.w);
                assert!(b.cells.contains(&(i, h)));
            }
        }
        assert!(seen.into_iter().all(|done| done));
        batches.sort_by_key(|b| b.slot);
        trace.push(batches.iter().map(|b| b.mail.len()).collect());
        counts.rounds += 1;
        mail.clear();
        for b in batches {
            counts.visited += b.work.visited;
            counts.removed += b.work.removed;
            counts.messages += b.mail.len();
            mail.extend(b.mail);
            for (i, h) in b.cells {
                levels[i] = h;
            }
        }
        if mail.is_empty() {
            return (counts, trace);
        }
    }
}

pub fn show_route(name: &str, h: usize, cells: &[usize]) {
    let proof = if h == 0 { "floor" } else { "blocked" };
    println!("route {name} {h} {} {proof} {cells:?}", cells.len() - 1);
}

pub fn profile(g: &Grid, cmds: std::str::Lines) {
    let mut open = g.boundary();
    let mut levels = g.sweep(&open);
    let mut retained = levels.clone();
    let mut reset = levels.clone();
    for cmd in cmds {
        let f: Vec<_> = cmd.split_whitespace().collect();
        let i = f[f.len() - 2].parse::<usize>().unwrap() * g.w
            + f.last().unwrap().parse::<usize>().unwrap();
        if f[0] == "ask" {
            let t = Instant::now();
            let path = g.escape(&open, i, levels[i]);
            Counts::default().print("query", t.elapsed().as_nanos());
            show_route(f[1], levels[i], &path);
            continue;
        }
        assert_eq!(f[0], "open");
        open[i] = true;
        let expected = g.sweep(&open);
        for (kind, fresh) in [("fresh", true), ("lower", false)] {
            let t = Instant::now();
            let part = Round {
                g,
                open: &open,
                old: &levels,
                mail: &[],
                fresh,
                slots: 1,
                added: Some(i),
            }
            .strip(0);
            let ns = t.elapsed().as_nanos();
            let field: Vec<_> = part.cells.into_iter().map(|(_, v)| v).collect();
            assert_eq!(field, expected);
            part.work.print(kind, ns);
        }
        for (kind, dest, added) in [
            ("reset", &mut reset, None),
            ("retain", &mut retained, Some(i)),
        ] {
            let t = Instant::now();
            let (work, _) = strips(g, &open, g.slots, dest, added, false);
            let ns = t.elapsed().as_nanos();
            assert_eq!(dest, &expected);
            work.print(kind, ns);
        }
        levels = expected;
        println!("levels {levels:?}");
    }
}
