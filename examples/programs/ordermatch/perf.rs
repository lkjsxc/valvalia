// Dedicated comparison for the four new/cancel workloads. The ordinary
// witness in scan.rs supports the complete feed, including replacements.
use super::*;
use std::time::Instant;

#[derive(Clone)]
struct Item {
    id: char,
    side: char,
    price: usize,
    left: usize,
    priority: usize,
}

#[derive(Clone)]
struct Fill {
    n: usize,
    seq: usize,
    sym: char,
    buyer: char,
    seller: char,
    resting: char,
    price: usize,
    qty: usize,
    bl: usize,
    sl: usize,
    _priority: usize,
    _runner: char,
}

#[derive(Default, Clone)]
struct Table {
    orders: Vec<Item>,
    ids: [usize; 26],
    levels: Vec<(char, usize, Vec<usize>)>,
    history: Vec<(Command, Vec<Fill>)>,
}

#[derive(Default)]
struct Cost {
    ids: usize,
    inspected: usize,
    edits: usize,
    copied: usize,
    receipts: usize,
}

fn check_id(t: &Table, id: char, how: usize, cost: &mut Cost) -> Option<usize> {
    if how == 1 {
        let pos = t.orders.iter().position(|o| o.id == id);
        cost.ids += pos.map_or(t.orders.len(), |i| i + 1);
        pos
    } else {
        let k = t.ids[id as usize - 65];
        cost.ids += usize::from(k > 0);
        k.checked_sub(1)
    }
}

fn eligible(o: &Item, inc: &Item) -> bool {
    o.left > 0
        && o.side != inc.side
        && if o.side == 'B' {
            o.price >= inc.price
        } else {
            o.price <= inc.price
        }
}

fn price_key(side: char, p: usize) -> usize {
    if side == 'B' {
        10000 - p
    } else {
        p
    }
}

fn pick(t: &Table, i: usize, how: usize, cost: &mut Cost) -> Option<(usize, char)> {
    let incoming = &t.orders[i];
    let mut first = None;
    let mut second = '-';
    if how == 0 {
        let mut best = (usize::MAX, 0);
        let mut runner = best;
        for (j, o) in t.orders.iter().enumerate() {
            cost.inspected += 1;
            if !eligible(o, incoming) {
                continue;
            }
            let key = (price_key(o.side, o.price), o.priority);
            if key < best {
                runner = best;
                if let Some(k) = first {
                    let prev: &Item = &t.orders[k];
                    second = prev.id;
                }
                first = Some(j);
                best = key;
            } else if key < runner {
                runner = key;
                second = o.id;
            }
        }
    } else {
        for (side, _, q) in &t.levels {
            if *side == incoming.side {
                continue;
            }
            if !eligible(&t.orders[q[0]], incoming) {
                break;
            }
            for &j in q {
                cost.inspected += 1;
                if let Some(k) = first {
                    return Some((k, t.orders[j].id));
                }
                first = Some(j);
            }
        }
    }
    first.map(|j| (j, second))
}

fn unlink(t: &mut Table, i: usize, cost: &mut Cost) {
    let old = &t.orders[i];
    let level = t
        .levels
        .iter()
        .position(|(s, p, _)| (*s, *p) == (old.side, old.price))
        .unwrap();
    let q = &mut t.levels[level].2;
    q.remove(q.iter().position(|j| *j == i).unwrap());
    if q.is_empty() {
        t.levels.remove(level);
    }
    cost.edits += 1;
}

fn enter(t: &mut Table, i: usize, cost: &mut Cost) {
    let o = &t.orders[i];
    let key = (o.side, price_key(o.side, o.price));
    let pos = t
        .levels
        .partition_point(|(s, p, _)| (*s, price_key(*s, *p)) < key);
    if t.levels.get(pos).map(|(s, p, _)| (*s, *p)) != Some((o.side, o.price)) {
        t.levels.insert(pos, (o.side, o.price, Vec::new()));
    }
    t.levels[pos].2.push(i);
    cost.edits += 1;
}

fn execute(t: &mut Table, c: Command, how: usize, cost: &mut Cost) {
    let prior = check_id(t, c.id, how, cost);
    let mut trades = Vec::new();
    if c.op == 'C' {
        let i = prior.unwrap();
        assert!(t.orders[i].left > 0);
        if how != 0 {
            unlink(t, i, cost);
        }
        t.orders[i].left = 0;
    } else {
        assert!(prior.is_none() && c.op == 'N');
        let i = t.orders.len();
        if how != 1 {
            t.ids[c.id as usize - 65] = i + 1;
        }
        t.orders.push(Item {
            id: c.id,
            side: c.side,
            price: c.price,
            left: c.qty,
            priority: c.n,
        });
        while t.orders[i].left > 0 {
            let Some((j, next)) = pick(t, i, how, cost) else {
                break;
            };
            let q = t.orders[i].left.min(t.orders[j].left);
            t.orders[i].left -= q;
            t.orders[j].left -= q;
            let m = &t.orders[j];
            let a = &t.orders[i];
            let (b, s) = if m.side == 'B' { (m, a) } else { (a, m) };
            trades.push(Fill {
                n: c.n,
                seq: trades.len() + 1,
                sym: c.sym,
                buyer: b.id,
                seller: s.id,
                resting: m.side,
                price: m.price,
                qty: q,
                bl: b.left,
                sl: s.left,
                _priority: m.priority,
                _runner: next,
            });
            if how != 0 && m.left == 0 {
                unlink(t, j, cost);
            }
        }
        if how != 0 && t.orders[i].left > 0 {
            enter(t, i, cost);
        }
    }
    assert!(check_id(t, c.id, how, cost).is_some());
    let audit: Vec<_> = trades
        .iter()
        .flat_map(|t| [(t.buyer, t.qty), (t.seller, t.qty)])
        .collect();
    assert!(audit
        .chunks_exact(2)
        .all(|p| p[0].0 != p[1].0 && p[0].1 == p[1].1));
    cost.receipts += audit.len();
    t.history.push((c, trades));
}

pub fn profile(f: &Feed) {
    for (how, name) in ["scan", "linear", "queue"].iter().enumerate() {
        let start = Instant::now();
        let mut t = Table::default();
        let mut cost = Cost::default();
        for (i, &c) in f.commands.iter().enumerate() {
            if i > 0 && i % f.span == 0 {
                cost.copied += 1
                    + if how == 1 { 0 } else { 26 }
                    + t.orders.len() * 26
                    + t.levels.iter().map(|x| 8 + 8 * x.2.len()).sum::<usize>()
                    + t.history.iter().map(|x| 53 + 61 * x.1.len()).sum::<usize>();
                t = std::hint::black_box(t.clone());
            }
            execute(&mut t, c, how, &mut cost);
        }
        let ns = start.elapsed().as_nanos();
        println!(
            "stats {name} {} {} {} {} {} {ns}",
            cost.ids, cost.inspected, cost.edits, cost.copied, cost.receipts
        );
        for (c, trades) in &t.history {
            println!("step {} ok", c.n);
            for x in trades {
                println!(
                    "trade {}.{} {} {} {} {} {} {} {} {}",
                    x.n, x.seq, x.sym, x.buyer, x.seller, x.resting, x.price, x.qty, x.bl, x.sl
                );
            }
        }
        println!(".");
    }
}
