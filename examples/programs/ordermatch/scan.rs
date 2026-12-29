use super::*;
#[path = "reason.rs"]
mod reason;
#[path = "scoped.rs"]
mod scoped;
use std::collections::BTreeMap;

#[derive(Clone)]
struct Order {
    id: char,
    side: char,
    price: usize,
    left: usize,
    priority: usize,
}

#[derive(Clone, Default)]
struct Book {
    live: Vec<Order>,
    seen: Vec<char>,
    last: BTreeMap<char, Order>,
    log: BTreeMap<char, String>,
    detail: BTreeMap<char, String>,
    cancelled: Vec<char>,
    accounts: BTreeMap<char, [usize; 5]>,
}

impl Book {
    fn show(&self, s: char, out: &mut String) {
        for side in ['B', 'S'] {
            let mut queue: Vec<_> = self.live.iter().filter(|o| o.side == side).collect();
            queue.sort_by_key(|o| {
                (
                    if side == 'B' {
                        10000 - o.price
                    } else {
                        o.price
                    },
                    o.priority,
                )
            });
            write!(
                out,
                "book {s} {side} {}",
                queue.first().map_or(0, |o| o.price)
            )
            .unwrap();
            for level in queue.chunk_by(|a, b| a.price == b.price) {
                write!(
                    out,
                    " {}={}",
                    level[0].price,
                    level.iter().map(|o| o.left).sum::<usize>()
                )
                .unwrap();
                for o in level {
                    write!(out, "/{}:{}@{}", o.id, o.left, o.priority).unwrap();
                }
            }
            out.push('\n');
        }
    }

    fn why(&self, s: char, request: &str, out: &mut String) {
        for &i in &self.seen {
            if !request.is_empty() && format!("{s}{i}") != request {
                continue;
            }
            let o = &self.last[&i];
            writeln!(out, "why {s} {i} {}", o.side).unwrap();
            out.push_str(&self.log[&i]);
            let mut better = 0;
            let mut earlier = 0;
            let state = if self.cancelled.contains(&i) {
                "cancelled"
            } else if o.left == 0 {
                "filled"
            } else {
                "live"
            };
            if o.left > 0 {
                for other in self.live.iter().filter(|x| x.side == o.side) {
                    if other.price == o.price {
                        if other.priority < o.priority {
                            earlier += other.left;
                        }
                    } else if (other.price > o.price) == (o.side == 'B') {
                        better += other.left;
                    }
                }
            }
            writeln!(
                out,
                "end {state} {} {} {} {better} {earlier}",
                o.price, o.left, o.priority
            )
            .unwrap();
            if !request.is_empty() {
                if let Some(text) = self.detail.get(&i) {
                    out.push_str(text);
                }
                reason::ahead(&self.live, o, out);
            }
        }
    }

    fn apply(&mut self, c: Command, mode: usize, fault: usize, out: &mut String) {
        let pos = self.live.iter().position(|o| o.id == c.id);
        let status = match c.op {
            'N' if self.seen.contains(&c.id) => "duplicate",
            'N' => "ok",
            _ if pos.is_some() => "ok",
            _ if self.seen.contains(&c.id) => "closed",
            _ => "absent",
        };
        writeln!(out, "step {} {status}", c.n).unwrap();
        if status != "ok" {
            return;
        }
        let mut incoming = Order {
            id: c.id,
            side: c.side,
            price: c.price,
            left: c.qty,
            priority: c.n,
        };
        let (before, prior, effect) = if let Some(pos) = pos {
            let old = self.live.remove(pos);
            incoming.side = old.side;
            if c.op == 'C' {
                self.cancelled.push(c.id);
                incoming.price = old.price;
                incoming.priority = old.priority;
                (old.left, old.priority, "cancel")
            } else if old.price == c.price && old.left >= c.qty {
                incoming.priority = old.priority;
                (old.left, old.priority, "keep")
            } else {
                (old.left, old.priority, "reset")
            }
        } else {
            self.seen.push(c.id);
            (0, 0, "enter")
        };
        if c.op == 'U' {
            reason::change(
                c.n,
                &self.live,
                &self.last[&c.id],
                &incoming,
                self.detail.entry(c.id).or_default(),
            );
        }
        let account = self.accounts.entry(c.id).or_default();
        match c.op {
            'N' => account[0] = c.qty,
            'C' => account[4] += before,
            _ if c.qty > before => account[1] += c.qty - before,
            _ => account[2] += before - c.qty,
        }
        writeln!(
            self.log.entry(c.id).or_default(),
            "action {} {} {} {before} {} {prior} {} {effect}",
            c.n,
            c.op,
            c.price,
            c.qty,
            incoming.priority
        )
        .unwrap();
        let mut slips = String::new();
        let mut seq = 0;
        while incoming.left > 0 {
            let eligible = self.live.iter().enumerate().filter(|(_, o)| {
                o.side != incoming.side
                    && if o.side == 'B' {
                        o.price >= incoming.price
                    } else {
                        o.price <= incoming.price
                    }
            });
            let rank = |(_, o): &(usize, &Order)| {
                (
                    if o.side == 'B' {
                        10000 - o.price
                    } else {
                        o.price
                    },
                    o.priority,
                )
            };
            let Some((pos, _)) = eligible.clone().min_by_key(rank) else {
                break;
            };
            let next = eligible
                .filter(|(i, _)| *i != pos)
                .min_by_key(rank)
                .map_or('-', |(_, o)| o.id);
            let runner = self.live.iter().find(|o| o.id == next);
            let explanation = reason::contest(c.n, seq + 1, &self.live[pos], runner);
            for party in [incoming.id, self.live[pos].id, next] {
                if party != '-' {
                    self.detail.entry(party).or_default().push_str(&explanation);
                }
            }
            let maker = &mut self.live[pos];
            let q = maker.left.min(incoming.left);
            maker.left -= q;
            incoming.left -= q;
            let (buy, sell) = if maker.side == 'B' {
                (&*maker, &incoming)
            } else {
                (&incoming, &*maker)
            };
            seq += 1;
            writeln!(
                out,
                "trade {}.{seq} {} {} {} {} {} {q} {} {}",
                c.n, c.sym, buy.id, sell.id, maker.side, maker.price, buy.left, sell.left
            )
            .unwrap();
            for order in [buy, sell] {
                writeln!(
                    slips,
                    "receipt {}.{seq} {} {} {} {} {q}",
                    c.n, c.sym, order.side, order.id, maker.price
                )
                .unwrap();
            }
            for id in [buy.id, sell.id] {
                self.accounts.get_mut(&id).unwrap()[3] += q;
                writeln!(
                    self.log.get_mut(&id).unwrap(),
                    "fill {}.{seq} {} {} {} {q} {} {} {next}",
                    c.n,
                    buy.id,
                    sell.id,
                    maker.price,
                    maker.id,
                    maker.priority
                )
                .unwrap();
            }
            self.last.insert(maker.id, maker.clone());
            if maker.left == 0 {
                self.live.remove(pos);
            }
        }
        if mode >= 6 && seq > 0 {
            if (1..=3).contains(&fault) {
                writeln!(out, "invalid receipts {}", c.n).unwrap();
            } else {
                out.push_str(&slips);
            }
        }
        self.last.insert(c.id, incoming.clone());
        if incoming.left > 0 {
            self.live.push(incoming);
        }
    }
}

pub fn simulate(f: Feed) -> String {
    let mut books = vec![Book::default(); f.symbols.len()];
    let mut out = String::new();
    if f.mode >= 9 && f.fault >= 4 && f.fault != 11 && f.fault != 25 {
        let reason = [
            "run",
            "trade-count",
            "coverage",
            "seller",
            "batch",
            "symbol",
            "trade-order",
            "assignment",
            "slots",
            "depth",
            "terms",
            "state",
            "command",
            "repeated-slot",
            "runner-up",
            "remainder",
            "directory",
            "status",
            "membership",
            "priority",
            "queue-order",
        ][f.fault - 4];
        writeln!(out, "reject 1 {reason}").unwrap();
    }
    if f.mode == 13 {
        books = scoped::play(&f, &mut out);
    } else {
        for c in f.commands {
            if f.fault == 25 && c.n == f.span + 1 {
                writeln!(out, "reject 2 past").unwrap();
            }
            if f.fault == 11 && f.moves.iter().any(|m| m.0 + 1 == c.n) {
                writeln!(out, "reject {} assignment", 1 + (c.n - 1) / f.span).unwrap();
            }
            let ix = f.symbols.iter().position(|s| *s == c.sym).unwrap();
            books[ix].apply(c, f.mode, f.fault, &mut out);
            for (b, &s) in books.iter().zip(&f.symbols) {
                b.show(s, &mut out);
            }
        }
    }
    if f.mode >= 5 {
        for (b, &s) in books.iter().zip(&f.symbols) {
            b.why(s, &f.request, &mut out);
            if f.mode >= 7 {
                for &i in &b.seen {
                    let [start, up, down, filled, gone] = b.accounts[&i];
                    let left = b.last[&i].left;
                    assert_eq!(start + up, down + filled + gone + left);
                    writeln!(
                        out,
                        "account {s} {i} {start} {up} {down} {filled} {gone} {left}"
                    )
                    .unwrap();
                }
            }
        }
    }
    out
}
