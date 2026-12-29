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
        b.live.push(Order { id:c.id, side:c.side, price:c.price, left:c.qty, priority:c.n });
        writeln!(out, "step {} ok", c.n).unwrap();
        for (b, &s) in books.iter().zip(&f.symbols) { b.show(s, &mut out); }
    }
    out
}
