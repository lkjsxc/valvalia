use std::io::{self, Read};

fn decode(raw: &str) -> String {
    let mut s = String::new();
    let mut chars = raw.chars();
    while let Some(c) = chars.next() {
        s.push(if c == '\\' {
            match chars.next().unwrap() {
                'n' => '\n',
                'r' => '\r',
                '\\' => '\\',
                _ => panic!("escape"),
            }
        } else {
            c
        });
    }
    s
}

fn escape(s: &str) -> String {
    s.replace('\\', "\\\\")
        .replace('\n', "\\n")
        .replace('\r', "\\r")
}

fn show(s: &str) -> String {
    format!(
        "ok {} {} {} |{}",
        s.len(),
        s.chars().count(),
        s.matches('\n').count(),
        escape(s)
    )
}

fn listing(marks: &[(usize, usize, usize)]) -> String {
    let mut result = format!("marks {}", marks.iter().map(|m| m.2).max().unwrap_or(0));
    let mut copy = marks.to_vec();
    copy.sort();
    for (a, id, b) in copy {
        result.push_str(&format!(" {id}:{a}-{b}"));
    }
    result
}

fn main() {
    let mut log = String::new();
    io::stdin().read_to_string(&mut log).unwrap();
    let mut s = String::new();
    let mut marks: Vec<(usize, usize, usize)> = Vec::new();
    let mut saved: std::collections::BTreeMap<usize, (String, Vec<(usize, usize, usize)>)> =
        std::collections::BTreeMap::new();
    let mut save_order: Vec<usize> = Vec::new();
    for line in log.lines() {
        let (op, arg) = line.split_once(' ').unwrap();
        let t = decode(arg);
        match op {
            "split" => {
                let at: usize = arg.parse().unwrap();
                if at > s.len() {
                    print!("outside ");
                } else if !s.is_char_boundary(at) {
                    print!("continuation ");
                } else {
                    let (l, r) = s.split_at(at);
                    print!(
                        "parts {} {} |{}|{} ",
                        l.len(),
                        r.len(),
                        escape(l),
                        escape(r)
                    );
                }
            }
            "insert" | "delete" | "replace" => {
                let (x, rest) = arg.split_once(' ').unwrap();
                let a: usize = x.parse().unwrap();
                let (b, val) = match op {
                    "insert" => (a, decode(rest)),
                    "delete" => (rest.parse().unwrap(), String::new()),
                    _ => {
                        let (y, chunk) = rest.split_once(' ').unwrap();
                        (y.parse().unwrap(), decode(chunk))
                    }
                };
                let annotated = !marks.is_empty();
                if a > b {
                    print!("reversed ");
                } else if a > s.len() {
                    print!("outside ");
                } else if !s.is_char_boundary(a) {
                    print!("continuation ");
                } else if b > s.len() {
                    print!("outside ");
                } else if !s.is_char_boundary(b) {
                    print!("continuation ");
                } else {
                    s.replace_range(a..b, &val);
                    let collapse = |x: usize| x - x.min(b).saturating_sub(a);
                    marks.retain_mut(|(start, _, end)| {
                        let lo = collapse(*start);
                        let hi = collapse(*end);
                        if lo == hi {
                            return false;
                        }
                        *start = lo + if lo >= a { val.len() } else { 0 };
                        *end = hi + if hi > a { val.len() } else { 0 };
                        true
                    });
                }
                if annotated {
                    print!("{} ", listing(&marks));
                }
            }
            "locate" => {
                let at: usize = arg.parse().unwrap();
                if let Some(prefix) = s.get(..at) {
                    println!(
                        "pos {} {}",
                        prefix.matches('\n').count(),
                        prefix.rsplit('\n').next().unwrap().chars().count()
                    );
                } else if at > s.len() {
                    println!("outside");
                } else {
                    println!("continuation");
                }
                continue;
            }
            "byte" => {
                let (a, b) = arg.split_once(' ').unwrap();
                let (row, col): (usize, usize) = (a.parse().unwrap(), b.parse().unwrap());
                let mut offset = 0;
                let mut found = None;
                for (i, part) in s.split('\n').enumerate() {
                    if i == row && col <= part.chars().count() {
                        found = Some(
                            offset + part.chars().take(col).map(char::len_utf8).sum::<usize>(),
                        );
                    }
                    offset += part.len() + 1;
                }
                match found {
                    Some(n) => println!("byte {n}"),
                    None => println!("outside"),
                }
                continue;
            }
            "chunks" => {
                let mut parts = std::collections::VecDeque::new();
                let mut start = 0;
                while start < s.len() {
                    let mut last = s.len().min(start + 64);
                    while !s.is_char_boundary(last) {
                        last -= 1;
                    }
                    parts.push_back(&s[start..last]);
                    start = last;
                }
                print!("chunks");
                let mut side = 0;
                while let Some(t) = if side == 0 {
                    parts.pop_front()
                } else {
                    parts.pop_back()
                } {
                    print!(" {}:{}", side, escape(t));
                    side ^= 1;
                }
                assert!(parts.pop_front().is_none() && parts.pop_back().is_none());
                println!(" |{}", escape(&s));
                continue;
            }
            "mark" | "unmark" => {
                let mut args = arg.split_whitespace().map(|a| a.parse::<usize>().unwrap());
                let id = args.next().unwrap();
                let old = marks.iter().position(|m| m.1 == id);
                if op == "mark" {
                    let (a, b) = (args.next().unwrap(), args.next().unwrap());
                    if old.is_none() && a < b && s.get(a..b).is_some() {
                        marks.push((a, id, b));
                    } else {
                        print!("invalid ");
                    }
                } else if let Some(i) = old {
                    marks.remove(i);
                } else {
                    print!("invalid ");
                }
                println!("{}", listing(&marks));
                continue;
            }
            "range" | "point" | "band" => {
                let mut args = arg.split_whitespace().map(|a| a.parse::<usize>().unwrap());
                let band = if op == "band" {
                    Some(args.next().unwrap()..args.next().unwrap())
                } else {
                    None
                };
                let x = args.next().unwrap();
                let y = args.next();
                let mut ids = vec![];
                for &(a, id, b) in &marks {
                    let hit = match y {
                        Some(end) => x < end && x.max(a) < end.min(b),
                        None => (a..b).contains(&x),
                    };
                    if hit && band.as_ref().is_none_or(|r| r.contains(&id)) {
                        ids.push(id);
                    }
                }
                ids.sort();
                print!("hits");
                for id in ids {
                    print!(" {id}");
                }
                println!();
                continue;
            }
            "save" | "load" | "view" | "forget" | "shared" => {
                let id: usize = arg.parse().unwrap();
                if op == "save" {
                    if saved.contains_key(&id) {
                        println!("duplicate");
                        continue;
                    }
                    saved.insert(id, (s.clone(), marks.clone()));
                    save_order.push(id);
                }
                let Some((value, list)) = saved.get(&id) else {
                    println!("missing");
                    continue;
                };
                if op == "view" {
                    println!("{} {}", listing(list), show(value));
                    continue;
                }
                if op == "shared" {
                    // This fixture overwrites only the first or last leaf.
                    assert!(s.len() > 128 && s.get(64..128) == value.get(64..128));
                    println!("shared");
                    continue;
                }
                if op == "load" {
                    s = value.clone();
                    marks = list.clone();
                }
                if op == "forget" {
                    saved.remove(&id);
                    save_order.retain(|key| *key != id);
                }
                print!("{} ", listing(&marks));
            }
            "seed" => {
                saved.clear();
                save_order.clear();
                marks.clear();
                s.clear();
                println!("seed {arg}");
                continue;
            }
            "audit" => {
                print!("audit {} {}", listing(&marks), show(&s));
                for key in &save_order {
                    let (text, rows) = &saved[key];
                    print!(" @{key} {} {}", listing(rows), show(text));
                }
                println!();
                continue;
            }
            "set" => {
                s = t;
                marks.clear();
            }
            "left" => {
                s.insert_str(0, &t);
                for m in &mut marks {
                    m.0 += t.len();
                    m.2 += t.len();
                }
            }
            "right" => s.push_str(&t),
            _ => panic!(),
        }
        println!("{}", show(&s));
    }
}
