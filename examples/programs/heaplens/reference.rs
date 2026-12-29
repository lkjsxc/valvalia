mod scoped;
// Independent reader and repeated-scan comparison. No external crates.
use std::{
    collections::BTreeMap,
    fmt::Write,
    io::{self, Read},
};

#[derive(Default)]
struct Heap<'a> {
    objects: BTreeMap<usize, (usize, &'a str)>,
    roots: BTreeMap<&'a str, usize>,
    rules: BTreeMap<usize, (usize, &'a str, usize, usize, bool)>,
    total: usize,
}

fn parse(text: &str) -> Result<Heap<'_>, String> {
    let mut h = Heap::default();
    let mut targets = vec![];
    for (i, line) in text.lines().enumerate() {
        let err = |why: &str| format!("error {} {why}\n", i + 1);
        let number = |s: &str, low, high| {
            if !s.bytes().all(|b| b.is_ascii_digit()) {
                return Err(err("number"));
            }
            s.parse::<usize>()
                .ok()
                .filter(|n| (low..=high).contains(n))
                .ok_or(err("range"))
        };
        let id = |s| number(s, 1, 4096);
        let name = |s: &str| {
            (s.len() <= 64
                && s.bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b == 95 || b == 45))
            .then_some(())
            .ok_or(err("name"))
        };
        let row: Vec<_> = line.split_whitespace().collect();
        match &row[..] {
            [] => (),
            ["object", obj, bytes, class] => {
                let k = id(obj)?;
                let size = number(bytes, 0, 4294967295)?;
                name(class)?;
                if h.objects.insert(k, (size, class)).is_some() {
                    return Err(err("duplicate-object"));
                }
                h.total += size;
                if h.total > 4294967295 {
                    return Err(err("total"));
                }
            }
            ["root", label, obj] => {
                name(label)?;
                let k = id(obj)?;
                if h.roots.len() == 64 {
                    return Err(err("roots"));
                }
                if h.roots.insert(label, k).is_some() {
                    return Err(err("duplicate-root"));
                }
                targets.push((i + 1, k));
            }
            [kind @ ("weak" | "map" | "edge"), num, from, field, to] => {
                let k = number(num, 1, 8192)?;
                let src = id(from)?;
                let key = if *kind == "map" {
                    id(field)?
                } else {
                    name(field)?;
                    0
                };
                if key > 0 {
                    targets.push((i + 1, key))
                }
                let dst = id(to)?;
                if h.rules
                    .insert(k, (src, field, dst, key, *kind == "weak"))
                    .is_some()
                {
                    return Err(err("duplicate-rule"));
                }
                targets.extend([(i + 1, src), (i + 1, dst)]);
            }
            _ => return Err(err("syntax")),
        }
    }
    for (line, k) in targets {
        if !h.objects.contains_key(&k) {
            return Err(format!("error {line} unknown\n"));
        }
    }
    if h.objects.is_empty() {
        return Err("error 1 empty\n".into());
    }
    Ok(h)
}

fn records(h: &Heap) -> String {
    let mut out = format!(
        "dump {} {} {} {}\n",
        h.objects.len(),
        h.total,
        h.roots.len(),
        h.rules.len()
    );
    for (k, (s, c)) in &h.objects {
        writeln!(out, "object {k} {s} {c}").unwrap()
    }
    for (n, k) in &h.roots {
        writeln!(out, "root {n} {k}").unwrap()
    }
    for (k, (a, f, b, key, weak)) in &h.rules {
        if *key != 0 {
            writeln!(out, "map {k} {a} {key} {b}").unwrap()
        } else {
            let kind = if *weak { "weak" } else { "edge" };
            writeln!(out, "{kind} {k} {a} {f} {b}").unwrap()
        }
    }
    out
}

fn main() {
    let mut data = String::new();
    io::stdin().read_to_string(&mut data).unwrap();
    for block in data.split("\n---\n") {
        let mut parts = block.split('?');
        let result = parse(parts.next().unwrap())
            .map(|h| {
                if block.contains('?') {
                    parts
                        .map(|q| {
                            if q.trim_start().starts_with("joined ") {
                                scoped::query(&h, q)
                            } else {
                                measure(&h, q)
                            }
                        })
                        .collect()
                } else {
                    records(&h)
                }
            })
            .unwrap_or_else(|e| e);
        print!("{result}.\n");
    }
}

use std::collections::BTreeSet;

fn measure(h: &Heap, query: &str) -> String {
    let mut words = query.split_whitespace();
    let indexed = words.next().unwrap() == "wait";
    let omitted: BTreeSet<_> = words.collect();
    let mut frontier: BTreeSet<_> = h
        .roots
        .iter()
        .filter(|(name, _)| !omitted.contains(**name))
        .map(|(_, id)| *id)
        .collect();
    let mut live = frontier.clone();
    let mut users = BTreeMap::<usize, Vec<usize>>::new();
    let mut needs = BTreeMap::<usize, usize>::new();
    if indexed {
        for (&k, &(a, _, _, key, weak)) in &h.rules {
            if weak {
                continue;
            }
            let pair = key != 0 && key != a;
            users.entry(a).or_default().push(k);
            if pair {
                users.entry(key).or_default().push(k)
            }
            needs.insert(k, if pair { 2 } else { 1 });
        }
    }
    let (mut rounds, mut visits, mut depths, mut reasons) = (0, 0, 0, 0);
    loop {
        rounds += 1;
        let mut active = BTreeSet::new();
        if indexed {
            for source in &frontier {
                for &k in users.get(source).into_iter().flatten() {
                    visits += 1;
                    let need = needs.get_mut(&k).unwrap();
                    *need -= 1;
                    if *need == 0 {
                        active.insert(k);
                    }
                }
            }
        } else {
            for (&k, &(src, _, _, key, weak)) in &h.rules {
                visits += 1;
                if !weak && live.contains(&src) && (key == 0 || live.contains(&key)) {
                    active.insert(k);
                }
            }
        }
        frontier.clear();
        for k in active {
            let target = h.rules[&k].2;
            if live.insert(target) {
                frontier.insert(target);
                depths += rounds;
                reasons += k;
            }
        }
        if frontier.is_empty() {
            break;
        }
    }
    let size: usize = live.iter().map(|id| h.objects[id].0).sum();
    format!(
        "measure {rounds} {visits} {} {size} {depths} {reasons}\n",
        live.len()
    )
}
