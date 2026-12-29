// Rust witness. A worker can see only its own accumulated rows,
// a slice of today's costs and the incoming pair of edge values.
use super::{Table, INF};
use std::thread;

#[derive(Clone, Copy)]
struct Edge {
    x: usize,
    total: usize,
}

struct Reply {
    cut: usize,
    y: usize,
    id: usize,
    left: Edge,
    right: Edge,
}

struct Band {
    id: usize,
    start: usize,
    end: usize,
    table: Table,
    inbox: Vec<Edge>,
}

impl Band {
    fn step(&mut self, cut: usize, y: usize, costs: &[usize]) -> Option<Reply> {
        if costs.is_empty() {
            return None;
        }
        assert_eq!(y, self.table.len());
        let mut row = vec![(INF, INF); costs.len()];
        for (local, &c) in costs.iter().enumerate() {
            if c == INF {
                continue;
            }
            if y == 0 {
                row[local] = (c, INF);
                continue;
            }
            let x = self.start + local;
            let previous = self.table[y - 1].iter().enumerate().map(|(j, value)| Edge {
                x: j + self.start,
                total: value.0,
            });
            let best = previous
                .chain(self.inbox.iter().copied())
                .filter(|e| e.x.abs_diff(x) <= 1 && e.total != INF)
                .map(|e| (e.total + c, e.x))
                .min();
            if let Some(cell) = best {
                row[local] = cell;
            }
        }
        self.inbox.clear();
        let left = Edge {
            x: self.start,
            total: row[0].0,
        };
        let right = Edge {
            x: self.end - 1,
            total: row.last().unwrap().0,
        };
        self.table.push(row);
        Some(Reply {
            cut,
            y,
            id: self.id,
            left,
            right,
        })
    }
}

pub fn solve(costs: &[Vec<usize>], cut: usize, reverse: bool) -> Table {
    let width = costs[0].len();
    let mut start = 0;
    let mut bands = Vec::new();
    for id in 0..4 {
        let end = start + width / 4 + usize::from(id < width % 4);
        bands.push(Band {
            id,
            start,
            end,
            table: vec![],
            inbox: vec![],
        });
        start = end;
    }
    if reverse {
        bands.reverse();
    }
    for (y, row) in costs.iter().enumerate() {
        let mut replies = thread::scope(|scope| {
            let mut jobs = Vec::new();
            for band in &mut bands {
                let part = &row[band.start..band.end];
                jobs.push(scope.spawn(move || band.step(cut, y, part)));
            }
            jobs.into_iter()
                .filter_map(|j| j.join().unwrap())
                .collect::<Vec<_>>()
        });
        replies.sort_by_key(|r| r.id);
        assert_eq!(replies.len(), width.min(4));
        for (id, reply) in replies.iter().enumerate() {
            assert_eq!((reply.id, reply.cut, reply.y), (id, cut, y));
        }
        if y + 1 < costs.len() {
            for b in &mut bands {
                if b.start == b.end {
                    continue;
                }
                if b.id > 0 {
                    b.inbox.push(replies[b.id - 1].right);
                }
                if b.end < width {
                    b.inbox.push(replies[b.id + 1].left);
                }
            }
        }
    }
    assert!(bands.iter().all(|b| b.inbox.is_empty()));
    bands.sort_by_key(|b| b.id);
    let mut result = vec![vec![]; costs.len()];
    for b in bands {
        if b.start == b.end {
            continue;
        }
        assert_eq!(b.table.len(), costs.len());
        for (row, part) in result.iter_mut().zip(b.table) {
            row.extend(part);
        }
    }
    result
}
