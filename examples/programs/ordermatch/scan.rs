use super::*;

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
}

impl Book {
    fn show(&self, s: char, out: &mut String) {
        for side in ['B','S'] {
            let mut queue: Vec<_> = self.live.iter().filter(|o| o.side == side).collect();
            queue.sort_by_key(|o| (if side == 'B' {10000-o.price} else {o.price}, o.priority));
            write!(out, "book {s} {side} {}", queue.first().map_or(0, |o| o.price)).unwrap();
            for level in queue.chunk_by(|a,b| a.price == b.price) {
                write!(out, " {}={}", level[0].price, level.iter().map(|o| o.left).sum::<usize>()).unwrap();
                for o in level { write!(out, "/{}:{}@{}", o.id, o.left, o.priority).unwrap(); }
            }
            out.push('\n');
        }
    }
}

pub fn simulate(f: Feed) -> String {
    let mut books = vec![Book::default(); f.symbols.len()];
    let mut out = String::new();
    for c in f.commands {
        let ix = f.symbols.iter().position(|s| *s == c.sym).unwrap();
        let b = &mut books[ix];
        let pos = b.live.iter().position(|o| o.id == c.id);
        let status = match c.op {
            'N' if b.seen.contains(&c.id) => "duplicate",
            'N' => "ok",
            _ if pos.is_some() => "ok",
            _ if b.seen.contains(&c.id) => "closed",
            _ => "absent",
        };
        writeln!(out, "step {} {status}", c.n).unwrap();
        if status != "ok" || c.op == 'C' {
            if status == "ok" { b.live.remove(pos.unwrap()); }
            for (b, &s) in books.iter().zip(&f.symbols) { b.show(s, &mut out); }
            continue;
        }
        let mut incoming = Order { id:c.id, side:c.side, price:c.price, left:c.qty, priority:c.n };
        if let Some(pos) = pos {
            let old = b.live.remove(pos);
            incoming.side = old.side;
            if old.price == c.price && old.left >= c.qty { incoming.priority = old.priority; }
        } else { b.seen.push(c.id); }
        let mut seq = 0;
        while incoming.left > 0 {
            let best = b.live.iter().enumerate().filter(|(_,o)| {
                o.side != incoming.side && if o.side == 'B' {
                    o.price >= incoming.price
                } else { o.price <= incoming.price }
            }).min_by_key(|(_,o)| (if o.side == 'B' {10000-o.price} else {o.price}, o.priority));
            let Some((pos, _)) = best else { break };
            let maker = &mut b.live[pos];
            let q = maker.left.min(incoming.left);
            maker.left -= q;
            incoming.left -= q;
            let (buy,sell) = if maker.side == 'B' { (&*maker,&incoming) } else { (&incoming,&*maker) };
            seq += 1;
            writeln!(out, "trade {}.{seq} {} {} {} {} {} {q} {} {}", c.n, c.sym,
                buy.id, sell.id, maker.side, maker.price, buy.left, sell.left).unwrap();
            if maker.left == 0 { b.live.remove(pos); }
        }
        if incoming.left > 0 { b.live.push(incoming); }
        for (b, &s) in books.iter().zip(&f.symbols) { b.show(s, &mut out); }
    }
    out
}
