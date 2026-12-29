//! Independent witness. Materialize each quoted byte and consume one
//! per rotation. Each scoped job works only with immutable tick data.
use crate::{Check, Job, Tokens};
use std::collections::VecDeque;
use std::thread;

pub struct Team {
    slots: usize,
    block: bool,
    reverse: bool,
}

impl Team {
    pub fn parse(input: &mut Tokens) -> Check<Self> {
        let slots = input.integer(1, 4)?;
        let block = match input.take()? {
            "striped" => false,
            "block" => true,
            _ => return Err(("layout", input.offset)),
        };
        let reverse = match input.take()? {
            "forward" => false,
            "reverse" => true,
            _ => return Err(("order", input.offset)),
        };
        Ok(Self { slots, block, reverse })
    }

    fn dispatch<T: Send>(&self, n: usize, job: impl Fn(usize) -> T + Sync) -> Vec<T> {
        let job = &job;
        let mut replies = thread::scope(|scope| {
            let mut handles = Vec::new();
            for slot in 0..self.slots {
                handles.push(scope.spawn(move || {
                    let mut items = Vec::new();
                    for id in 0..n {
                        let owner = if self.block { id * self.slots / n } else { id % self.slots };
                        if owner == slot {
                            items.push((id, job(id)));
                        }
                    }
                    items
                }));
            }
            handles.into_iter().map(|h| h.join().unwrap()).collect::<Vec<_>>()
        });
        if self.reverse {
            replies.reverse();
        }
        let mut result: Vec<_> = (0..n).map(|_| None).collect();
        for (id, value) in replies.into_iter().flatten() {
            assert!(result[id].replace(value).is_none());
        }
        result.into_iter().map(Option::unwrap).collect()
    }

    pub fn decide(&self, jobs: &[Job], ready: &mut [VecDeque<usize>], credit: &mut [usize],
                  remaining: &mut [usize], circle: &mut VecDeque<usize>, shared: &mut usize)
        -> Vec<(usize, usize, usize)> {
        let mut offers = self.dispatch(credit.len(), |id| {
            ready[id].iter().flat_map(|&j| {
                let length = jobs[j].size;
                (length - remaining[j]..length).map(move |offset| (j, offset))
            }).take(credit[id]).collect::<VecDeque<_>>()
        });
        let mut granted = vec![0; credit.len()];
        let mut sends: Vec<(usize, usize, usize)> = Vec::new();
        while *shared > 0 {
            let Some(skip) = circle.iter().position(|&i| !offers[i].is_empty()) else { break };
            circle.rotate_left(skip);
            let id = circle[0];
            circle.rotate_left(1);
            let (j, offset) = offers[id].pop_front().unwrap();
            if let Some(last) = sends.last_mut().filter(|r| r.0 == j) {
                assert_eq!(last.1 + last.2, offset);
                last.2 += 1;
            } else {
                sends.push((j, offset, 1));
            }
            granted[id] += 1;
            *shared -= 1;
        }
        let receipts = self.dispatch(credit.len(), |id| {
            let mut spend = granted[id];
            let mut updates = Vec::new();
            for &j in &ready[id] {
                if spend == 0 {
                    break;
                }
                let sent = spend.min(remaining[j]);
                updates.push((j, remaining[j] - sent));
                spend -= sent;
            }
            assert_eq!(spend, 0);
            (credit[id] - granted[id], updates)
        });
        for (id, (balance, updates)) in receipts.into_iter().enumerate() {
            credit[id] = balance;
            for (j, left) in updates {
                assert_eq!(jobs[j].client, id);
                remaining[j] = left;
                if left == 0 {
                    assert_eq!(ready[id].pop_front(), Some(j));
                }
            }
        }
        sends
    }
}
