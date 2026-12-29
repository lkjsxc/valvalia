use super::*;

fn rank(o: &Order) -> (usize, usize) {
    (
        if o.side == 'B' {
            10000 - o.price
        } else {
            o.price
        },
        o.priority,
    )
}

fn front<'a>(orders: &'a [Order], at: &Order) -> Vec<&'a Order> {
    let mut line: Vec<_> = orders
        .iter()
        .filter(|o| o.side == at.side && rank(o) < rank(at))
        .collect();
    line.sort_by_key(|o| rank(o));
    line
}

fn amounts(line: &[&Order], price: usize) -> (usize, usize) {
    let mut better = 0;
    let mut earlier = 0;
    for o in line {
        if o.price == price {
            earlier += o.left;
        } else {
            better += o.left;
        }
    }
    (better, earlier)
}

pub(super) fn change(n: usize, orders: &[Order], old: &Order, new: &Order, out: &mut String) {
    let prior = front(orders, old);
    let proposed = front(orders, new);
    let (a, b) = amounts(&prior, old.price);
    let (c, d) = amounts(&proposed, new.price);
    let why = if old.price != new.price {
        "reprice"
    } else if new.left > old.left {
        "grow"
    } else if new.left < old.left {
        "reduce"
    } else {
        "same"
    };
    writeln!(out, "place {n} {why} {a} {b} {c} {d}").unwrap();
    for (tag, x, y) in [("lost", &proposed, &prior), ("gained", &prior, &proposed)] {
        for o in x.iter().filter(|o| !y.iter().any(|p| p.id == o.id)) {
            writeln!(
                out,
                "{tag} {n} {} {} {} {}",
                o.id, o.price, o.priority, o.left
            )
            .unwrap();
        }
    }
}

pub(super) fn contest(n: usize, seq: usize, winner: &Order, next: Option<&Order>) -> String {
    let mut result = format!(
        "contest {n}.{seq} {} {} {} {} ",
        winner.id, winner.price, winner.priority, winner.left
    );
    if let Some(r) = next {
        let reason = if winner.price == r.price {
            "time"
        } else {
            "price"
        };
        writeln!(
            result,
            "{} {} {} {} {reason}",
            r.id, r.price, r.priority, r.left
        )
        .unwrap();
    } else {
        result.push_str("- 0 0 0 only\n");
    }
    result
}

pub(super) fn ahead(orders: &[Order], at: &Order, out: &mut String) {
    if at.left == 0 {
        return;
    }
    for o in front(orders, at) {
        let reason = if at.price == o.price { "time" } else { "price" };
        writeln!(
            out,
            "ahead {} {} {} {} {reason}",
            o.id, o.price, o.priority, o.left
        )
        .unwrap();
    }
}
