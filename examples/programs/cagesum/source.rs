// Reproduce the frozen seed stream with an ordered frontier of neighbours.
// The source validator below uses a separate reachability check.
use crate::{number, parse, valid};
use std::collections::BTreeSet;

struct Stream(u64);

impl Stream {
    fn index(&mut self, len: usize) -> usize {
        self.0 = self.0 * 48271 % 2147483647;
        self.0 as usize % len
    }

    fn permute(&mut self, n: usize) -> Vec<usize> {
        let mut values: Vec<_> = (0..n).collect();
        for i in (1..n).rev() {
            values.swap(i, self.index(i + 1));
        }
        values
    }

    fn axis(&mut self, side: usize) -> Vec<usize> {
        self.permute(side)
            .into_iter()
            .flat_map(|outer| {
                self.permute(side)
                    .into_iter()
                    .map(move |inner| outer * side + inner)
            })
            .collect()
    }
}

pub struct Source {
    pub n: usize,
    pub seed: usize,
    pub limit: usize,
    pub grid: Vec<u8>,
    pub order: Vec<usize>,
    cages: String,
}

fn csv(items: &[usize]) -> String {
    items
        .iter()
        .map(|v| v.to_string())
        .collect::<Vec<_>>()
        .join(",")
}

impl Source {
    pub fn puzzle(&self, grid: &[u8]) -> String {
        format!(
            "{} {} {} {}",
            self.n,
            self.limit,
            std::str::from_utf8(grid).unwrap(),
            self.cages
        )
    }

    pub fn encode(&self) -> String {
        format!(
            "S1|{}|{}|{}",
            self.seed,
            self.puzzle(&self.grid),
            csv(&self.order)
        )
    }
}

fn neighbours(n: usize, i: usize) -> Vec<usize> {
    let mut result = vec![];
    if i / n != 0 {
        result.push(i - n);
    }
    if i % n != 0 {
        result.push(i - 1);
    }
    if i % n + 1 < n {
        result.push(i + 1);
    }
    if i / n + 1 < n {
        result.push(i + n);
    }
    result
}

pub fn generate(body: &[u8]) -> Option<Source> {
    let mut fields = std::str::from_utf8(body).ok()?.split('\t');
    let n = number(fields.next()?)?;
    let seed = number(fields.next()?)?;
    let limit = number(fields.next()?)?;
    if fields.next().is_some() || !matches!(n, 4 | 9) {
        return None;
    }
    let side = if n == 4 { 2 } else { 3 };
    let mut stream = Stream(seed as u64 + 1);
    let rows = stream.axis(side);
    let cols = stream.axis(side);
    let digits = stream.permute(n);
    let mut grid = vec![];
    for r in rows {
        let offset = r * side + r / side;
        for &c in &cols {
            grid.push(b'1' + digits[(offset + c) % n] as u8);
        }
    }

    let mut remaining: BTreeSet<usize> = (0..n * n).collect();
    let mut cages = vec![];
    while let Some(start) = remaining.pop_first() {
        let size = [1, 2, 2, 2, 3, 4][stream.index(6)];
        let mut cells = vec![start];
        while cells.len() < size {
            let frontier: BTreeSet<_> = cells
                .iter()
                .flat_map(|&i| neighbours(n, i))
                .filter(|j| remaining.contains(j) && cells.iter().all(|&k| grid[k] != grid[*j]))
                .collect();
            if frontier.is_empty() {
                break;
            }
            let next = *frontier.iter().nth(stream.index(frontier.len()))?;
            remaining.remove(&next);
            cells.push(next);
        }
        let total: usize = cells.iter().map(|&i| usize::from(grid[i] - b'0')).sum();
        cages.push(format!("{total}:{}", csv(&cells)));
    }
    Some(Source {
        n,
        seed,
        limit,
        grid,
        order: stream.permute(n * n),
        cages: cages.join(" "),
    })
}

pub fn record(body: &[u8]) -> Option<String> {
    Some(generate(body)?.encode())
}

fn geometry(line: &[u8]) -> Option<()> {
    let mut fields = std::str::from_utf8(line).ok()?.split('|');
    if fields.next()? != "S1" {
        return None;
    }
    number(fields.next()?)?;
    let text = fields.next()?;
    let p = parse(text.as_bytes())?;
    let grid = text.split(' ').nth(2)?;
    if !valid(&p, grid) {
        return None;
    }
    let mut order: Vec<_> = fields
        .next()?
        .split(',')
        .map(number)
        .collect::<Option<_>>()?;
    order.sort_unstable();
    if fields.next().is_some() || order.into_iter().ne(0..p.n * p.n) {
        return None;
    }
    for (_, members) in &p.cages {
        if members.len() > 4 {
            return None;
        }
        let mut reached = vec![members[0]];
        let mut at = 0;
        while at < reached.len() {
            let i = reached[at];
            for &j in members {
                let dist = (i / p.n).abs_diff(j / p.n) + (i % p.n).abs_diff(j % p.n);
                if dist == 1 && !reached.contains(&j) {
                    reached.push(j);
                }
            }
            at += 1;
        }
        if reached.len() != members.len() {
            return None;
        }
    }
    Some(())
}

pub fn validate(line: &[u8]) -> bool {
    geometry(line).is_some()
}
