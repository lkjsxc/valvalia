//! Timed Rust comparison. Build immutable quotes from the witness queues and
//! compare the chosen bytes with the ordinary rotating queue after each tick.
use crate::Job;
use std::collections::VecDeque;
use std::time::Instant;

#[derive(Default)]
pub struct Stats {
    nanos: u128,
    bytes: usize,
    idle: usize,
    skipped: usize,
    ranges: usize,
}

#[derive(Clone, Copy)]
struct Quote {
    id: usize,
    start: usize,
    count: usize,
}

enum Block {
    Byte(usize, usize),
    Group(Vec<Quote>, usize),
}

pub struct Answer {
    next: usize,
    bytes: Vec<(usize, usize)>,
}

impl Answer {
    pub fn verify(self, next: usize, runs: &[(usize, usize, usize)]) {
        assert_eq!(self.next, next);
        let mut actual = self.bytes.into_iter();
        for &(id, start, size) in runs {
            for offset in start..start + size {
                assert_eq!(actual.next(), Some((id, offset)));
            }
        }
        assert_eq!(actual.next(), None);
    }
}

fn take(offers: &mut VecDeque<Quote>, count: usize) {
    let first = offers.front_mut().unwrap();
    first.start += count;
    first.count -= count;
    if first.count == 0 {
        offers.pop_front();
    }
}

impl Stats {
    pub fn header(&self) -> String {
        format!("sample {} {} {} {} {}\n", self.nanos, self.bytes, self.idle, self.skipped, self.ranges)
    }

    pub fn measure(&mut self, jobs: &[Job], queues: &[VecDeque<usize>], left: &[usize],
                   credit: &[usize], mut shared: usize, mut order: VecDeque<usize>,
                   rounds: bool) -> Answer {
        let mut offers = vec![VecDeque::new(); queues.len()];
        for (client, queue) in queues.iter().enumerate() {
            let mut budget = credit[client];
            for &id in queue {
                if budget == 0 { break; }
                let count = left[id].min(budget);
                let start = jobs[id].size - left[id];
                offers[client].push_back(Quote { id, start, count });
                self.ranges += 1;
                budget -= count;
            }
        }
        let mut blocks = Vec::new();
        let opening = shared;
        let start = Instant::now();
        while shared > 0 {
            if rounds {
                let mut lanes = Vec::new();
                let mut repeat = shared;
                let mut shift = 0;
                for (index, &i) in order.iter().enumerate() {
                    if let Some(&quote) = offers[i].front() {
                        lanes.push((i, quote));
                        shift = index + 1;
                        repeat = repeat.min(quote.count);
                        if lanes.len() == shared { break; }
                    } else {
                        self.idle += 1;
                    }
                }
                if lanes.is_empty() { break; }
                repeat = repeat.min(shared / lanes.len());
                shared -= repeat * lanes.len();
                self.skipped += repeat - 1;
                order.rotate_left(shift);
                for &(i, _) in &lanes {
                    take(&mut offers[i], repeat);
                }
                let body = lanes.into_iter().map(|(_, q)| q).collect();
                blocks.push(Block::Group(body, repeat));
            } else {
                let winner = order.iter().position(|&i| !offers[i].is_empty());
                self.idle += winner.unwrap_or(order.len());
                let Some(skip) = winner else { break; };
                let i = order[skip];
                order.rotate_left(skip + 1);
                let quote = offers[i][0];
                blocks.push(Block::Byte(quote.id, quote.start));
                take(&mut offers[i], 1);
                shared -= 1;
            }
        }
        self.nanos += start.elapsed().as_nanos();
        self.bytes += opening - shared;
        let mut bytes = Vec::new();
        for block in blocks {
            match block {
                Block::Byte(id, offset) => bytes.push((id, offset)),
                Block::Group(lanes, repeat) => {
                    for j in 0..repeat {
                        for quote in &lanes {
                            bytes.push((quote.id, quote.start + j));
                        }
                    }
                }
            }
        }
        Answer { next: order[0], bytes }
    }
}
