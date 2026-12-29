//! Scoped comparison using per-slot suffix tests and right-to-left routing.
use super::{search, Book, Edge};
use std::fmt::Write;

struct Slot {
    number: usize,
    keys: Vec<(usize, Vec<char>)>,
    longest: usize,
    tail: Vec<char>,
    consumed: usize,
}

struct Round<'a> {
    book: &'a Book,
    counts: &'a [usize],
    units: Vec<char>,
    offsets: Vec<usize>,
    prefix: usize,
    revision: usize,
    version: usize,
}

struct Proposal {
    slot: usize,
    revision: usize,
    version: usize,
    prefix: usize,
    limit: usize,
    tail: Vec<char>,
    hits: Vec<Edge>,
}

fn propose(slot: &Slot, r: &Round<'_>) -> Proposal {
    let mut buf = if slot.consumed == r.prefix {
        slot.tail.clone()
    } else {
        r.units[r.prefix.saturating_sub(slot.longest)..r.prefix].to_vec()
    };
    let mut hits = vec![];
    for i in r.prefix..r.units.len() {
        buf.push(r.units[i]);
        for (id, key) in &slot.keys {
            if buf.ends_with(key) {
                let w = &r.book.entries[*id];
                let lo = i + 1 - key.len();
                hits.push(Edge {
                    id: *id,
                    lo,
                    hi: i + 1,
                    first: r.offsets[lo],
                    last: r.offsets[i + 1],
                    key: w.key.clone(),
                    value: w.value.clone(),
                    class: w.class,
                    price: w.base.saturating_sub(r.counts[*id]),
                });
            }
        }
    }
    Proposal {
        slot: slot.number,
        revision: r.revision,
        version: r.version,
        prefix: r.prefix,
        limit: r.units.len(),
        hits,
        tail: buf[buf.len().saturating_sub(slot.longest)..].to_vec(),
    }
}

pub struct Workers {
    slots: Vec<Slot>,
    reverse: bool,
    pub rows: Vec<Vec<Edge>>,
}

impl Workers {
    pub fn new(book: &Book, width: usize, reverse: bool) -> Self {
        let slots = (0..width)
            .map(|number| {
                let keys: Vec<(usize, Vec<char>)> = book
                    .entries
                    .iter()
                    .enumerate()
                    .skip(number)
                    .step_by(width)
                    .map(|(id, w)| (id, w.key.chars().collect()))
                    .collect();
                let longest = keys.iter().map(|(_, k)| k.len()).max().unwrap_or(0);
                Slot {
                    number,
                    keys,
                    longest,
                    tail: vec![],
                    consumed: 0,
                }
            })
            .collect();
        Self {
            slots,
            reverse,
            rows: vec![],
        }
    }

    pub fn update(
        &mut self,
        book: &Book,
        text: &str,
        counts: &[usize],
        prefix: usize,
        revision: usize,
        version: usize,
        out: &mut String,
    ) {
        let r = Round {
            book,
            counts,
            units: text.chars().collect(),
            offsets: text
                .char_indices()
                .map(|(i, _)| i)
                .chain([text.len()])
                .collect(),
            prefix,
            revision,
            version,
        };
        let mut replies = std::thread::scope(|scope| {
            let tasks: Vec<_> = self.slots[1..]
                .iter()
                .map(|slot| scope.spawn(|| propose(slot, &r)))
                .collect();
            let mut answers = vec![propose(&self.slots[0], &r)];
            answers.extend(tasks.into_iter().map(|h| h.join().unwrap()));
            answers
        });
        if self.reverse {
            replies.reverse();
        }
        let n = r.units.len();
        let mut candidate = self.rows[..prefix].to_vec();
        for row in &mut candidate {
            row.retain(|e| e.hi <= prefix);
        }
        for i in prefix..n {
            let ch = r.units[i].to_string();
            candidate.push(vec![Edge {
                id: book.entries.len() + i,
                lo: i,
                hi: i + 1,
                first: r.offsets[i],
                last: r.offsets[i + 1],
                key: ch.clone(),
                value: ch,
                class: 0,
                price: 9,
            }]);
        }
        let mut seen = vec![false; self.slots.len()];
        for reply in &replies {
            let slot = &self.slots[reply.slot];
            assert!(!seen[reply.slot]);
            seen[reply.slot] = true;
            assert_eq!(
                (reply.revision, reply.version, reply.prefix, reply.limit),
                (revision, version, prefix, n)
            );
            assert_eq!(reply.tail, r.units[n.saturating_sub(slot.longest)..]);
            for hit in &reply.hits {
                assert_eq!(hit.id % seen.len(), reply.slot);
                candidate[hit.lo].push(hit.clone());
            }
        }
        assert!(seen.iter().all(|x| *x));
        for row in &mut candidate {
            row.sort_by_key(|e| e.id);
        }
        assert_eq!(candidate, search(book, text, counts));
        self.rows = candidate;
        replies.sort_by_key(|p| p.slot);
        for proposal in replies {
            let id = proposal.slot;
            self.slots[id].consumed = n;
            self.slots[id].tail = proposal.tail;
            let tail: String = self.slots[id].tail.iter().collect();
            writeln!(
                out,
                "batch {id} {revision} {version} {prefix} {n} {}\t{tail}",
                proposal.hits.len()
            )
            .unwrap();
            for e in proposal.hits {
                writeln!(out, "match {} {} {} {}", e.hi, e.id, e.lo, e.price).unwrap();
            }
        }
    }
}
