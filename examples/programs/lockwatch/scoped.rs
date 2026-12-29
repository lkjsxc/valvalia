// A scoped comparison implementation. The caller computes the serial
// successor separately, so it can check every field before installing it.
use crate::locks::{Model, Request, Row};
use crate::Command;
use std::collections::BTreeMap;
use std::thread;

#[derive(Default)]
struct Slot {
    revision: usize,
    versions: BTreeMap<String, usize>,
}

#[derive(Clone, Copy, PartialEq)]
struct Tag {
    run: usize,
    at: usize,
    slot: usize,
    revision: usize,
}

struct Job {
    tag: Tag,
    keys: Vec<(String, usize)>,
}

struct Change {
    key: String,
    previous: usize,
    row: Row,
    grants: Vec<Request>,
    edges: Vec<(Request, Request, bool)>,
}

struct Reply {
    tag: Tag,
    idle: bool,
    changes: Vec<Change>,
}

fn owner(key: &str, width: usize) -> usize {
    key.bytes()
        .fold(0, |s, b| (s * 31 + usize::from(b)) % width)
}

fn propose(old: &Model, job: &Job, c: Command, remove: Option<usize>) -> Reply {
    let mut changes = vec![];
    for (key, previous) in &job.keys {
        let mut row = old.rows.get(key).cloned().unwrap_or_else(|| Row {
            label: c.name.into(),
            q: vec![],
        });
        let before = row.q[..row.prefix()].to_vec();
        if let Some(id) = remove {
            row.q.retain(|r| r.id != id);
        } else {
            assert_eq!(c.verb, "request");
            row.q.push(Request {
                id: c.id,
                mode: c.mode.chars().next().unwrap(),
                at: job.tag.at,
            });
        }
        let n = row.prefix();
        let grants = row.q[..n]
            .iter()
            .filter(|r| !before.contains(r))
            .copied()
            .collect();
        let mut edges = vec![];
        for i in n..row.q.len() {
            for j in 0..i {
                let (a, b) = (row.q[i], row.q[j]);
                if a.mode == 'W' || b.mode == 'W' {
                    edges.push((a, b, j < n));
                }
            }
        }
        changes.push(Change {
            key: key.clone(),
            previous: *previous,
            row,
            grants,
            edges,
        });
    }
    Reply {
        tag: job.tag,
        idle: changes.is_empty(),
        changes,
    }
}

pub struct Workers {
    run: usize,
    reverse: bool,
    slots: Vec<Slot>,
}

impl Workers {
    pub fn parse(run: usize, line: &str) -> Option<(&str, Self)> {
        let (width, reverse, header) = if let Some(raw) = line.strip_prefix("parallel ") {
            let (count, tail) = raw.split_once(' ')?;
            if !matches!(count, "1" | "2" | "3" | "4") {
                return None;
            }
            let (order, header) = tail.split_once(' ')?;
            if !matches!(order, "forward" | "reverse")
                || header == "trace"
                || header.starts_with("slots ")
                || (count != "2"
                    && (header.starts_with("probe ") || header.starts_with("capture ")))
            {
                return None;
            }
            (count.parse().ok()?, order == "reverse", header)
        } else {
            (0, false, line)
        };
        Some((
            header,
            Self {
                run,
                reverse,
                slots: (0..width).map(|_| Slot::default()).collect(),
            },
        ))
    }

    pub fn apply(
        &mut self,
        model: &mut Model,
        c: Command,
        at: usize,
    ) -> Result<String, &'static str> {
        let width = self.slots.len();
        if width == 0 {
            return model.apply(c, at);
        }
        let mut serial = model.clone();
        let result = serial.apply(c, at)?;
        let remove = model
            .live
            .iter()
            .find(|id| !serial.live.contains(id))
            .copied();
        let mut jobs: Vec<_> = self
            .slots
            .iter()
            .enumerate()
            .map(|(slot, s)| Job {
                tag: Tag {
                    run: self.run,
                    at,
                    slot,
                    revision: s.revision,
                },
                keys: vec![],
            })
            .collect();
        for (key, row) in &serial.rows {
            if model.rows.get(key) != Some(row) {
                let i = owner(key, width);
                let previous = self.slots[i].versions.get(key).copied().unwrap_or(0);
                jobs[i].keys.push((key.clone(), previous));
            }
        }

        let snapshot: &Model = model;
        let mut replies = thread::scope(|s| {
            let workers: Vec<_> = jobs
                .iter()
                .map(|job| s.spawn(move || propose(snapshot, job, c, remove)))
                .collect();
            workers
                .into_iter()
                .map(|w| w.join().unwrap())
                .collect::<Vec<_>>()
        });
        if self.reverse {
            replies.reverse();
        }
        let edges = serial.edges();
        let mut seen = vec![false; width];
        assert_eq!(replies.len(), width);
        for reply in &replies {
            let i = reply.tag.slot;
            assert!(i < width && !seen[i] && jobs[i].tag == reply.tag);
            seen[i] = true;
            assert_eq!(jobs[i].keys.is_empty(), reply.idle);
            assert_eq!(jobs[i].keys.len(), reply.changes.len());
            for ((key, version), change) in jobs[i].keys.iter().zip(&reply.changes) {
                assert_eq!((key, version), (&change.key, &change.previous));
                let row = &serial.rows[key];
                assert!(row == &change.row);
                let expected = edges
                    .iter()
                    .filter(|e| e.label == row.label)
                    .map(|e| (e.src, e.dst, e.holder));
                assert!(expected.eq(change.edges.iter().copied()));
                let grants = row.q[..row.prefix()].iter().filter(|item| {
                    model
                        .rows
                        .get(key)
                        .is_none_or(|old| !old.q[..old.prefix()].contains(item))
                });
                assert!(grants.eq(&change.grants));
            }
        }
        for reply in replies {
            let slot = &mut self.slots[reply.tag.slot];
            for change in reply.changes {
                slot.revision = at;
                slot.versions.insert(change.key.clone(), at);
                model.rows.insert(change.key, change.row);
            }
        }
        model.order = serial.order;
        model.live = serial.live;
        Ok(result)
    }
}
