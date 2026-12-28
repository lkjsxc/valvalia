use std::collections::{BTreeSet, HashMap, HashSet};

type Rules<'a> = HashMap<char, Vec<Vec<(&'a str, char)>>>;
type Miss = (usize, BTreeSet<String>);

fn class(pattern: &str) -> Option<BTreeSet<u8>> {
    let mut s = pattern.strip_prefix('[')?.strip_suffix(']')?;
    let inverted = s.starts_with('^');
    if inverted {
        s = &s[1..]
    }
    let mut set = BTreeSet::new();
    fn read(s: &mut &str) -> Option<u8> {
        if s.starts_with("\\x") {
            let b = u8::from_str_radix(s.get(2..4)?, 16).ok()?;
            *s = &s[4..];
            return b.is_ascii().then_some(b);
        }
        let b = *s.as_bytes().first()?;
        *s = &s[1..];
        Some(b)
    }
    while !s.is_empty() {
        let lo = read(&mut s)?;
        let hi = if s.starts_with('-') {
            s = &s[1..];
            read(&mut s)?
        } else {
            lo
        };
        if hi < lo {
            return None;
        }
        set.extend(lo..=hi);
    }
    if set.is_empty() {
        return None;
    }
    Some(if inverted {
        (0..128).filter(|b| !set.contains(b)).collect()
    } else {
        set
    })
}

fn tokenize(mut arm: &str) -> Result<Vec<(&str, char)>, String> {
    let mut parts = vec![];
    while !arm.is_empty() {
        let mut mode = ' ';
        if arm.starts_with(['&', '!']) {
            mode = arm.chars().next().unwrap();
            arm = &arm[1..]
        }
        let n = if arm.starts_with('[') {
            let end = arm.find(']').ok_or("class")? + 1;
            class(&arm[..end]).ok_or("class")?;
            end
        } else if arm.starts_with("\\x") {
            let code =
                u8::from_str_radix(arm.get(2..4).ok_or("class")?, 16).map_err(|_| "class")?;
            if code > 127 {
                return Err("class".into());
            }
            4
        } else {
            1
        };
        let part = arm.get(..n).ok_or("syntax")?;
        if part.starts_with(['*', '+', '?', '!', '&']) {
            return Err("syntax".into());
        }
        arm = &arm[n..];
        if arm.starts_with(['?', '*', '+']) {
            if mode != ' ' {
                return Err("syntax".into());
            }
            mode = arm.chars().next().unwrap();
            arm = &arm[1..];
        }
        parts.push((part, mode))
    }
    Ok(parts)
}

fn name(atom: &str) -> char {
    atom.chars().next().unwrap()
}

fn skips(pair: (&str, char), empty: &HashSet<char>) -> bool {
    pair.0 == "$" || matches!(pair.1, '?' | '*' | '!' | '&') || empty.contains(&name(pair.0))
}

fn dfs(g: &Rules, empty: &HashSet<char>, stack: String, rule: char) -> Result<(), String> {
    if let Some(i) = stack.find(rule) {
        return Err(format!(
            "cycle {}{rule}",
            stack[i..]
                .chars()
                .map(|c| format!("{c}>"))
                .collect::<String>()
        ));
    }
    for arm in &g[&rule] {
        for &pair in arm {
            if name(pair.0).is_ascii_uppercase() {
                dfs(g, empty, format!("{stack}{rule}"), name(pair.0))?;
            }
            if !skips(pair, empty) {
                break;
            }
        }
    }
    Ok(())
}

fn miss(at: usize, name: &str) -> Miss {
    (at, BTreeSet::from([name.into()]))
}

fn atom(
    best: &mut Miss,
    g: &Rules,
    c: &str,
    text: &str,
    at: usize,
) -> Result<(usize, String), Miss> {
    let rest = &text[at..];
    if name(c).is_ascii_uppercase() {
        return parse(best, g, name(c), text, at);
    }
    if c == "." {
        return rest
            .chars()
            .next()
            .map(|x| (at + x.len_utf8(), String::new()))
            .ok_or(miss(at, "character"));
    }
    if c == "$" {
        return rest
            .is_empty()
            .then_some((at, String::new()))
            .ok_or(miss(at, "end"));
    }
    let found = if c.starts_with('[') {
        rest.as_bytes()
            .first()
            .is_some_and(|b| class(c).unwrap().contains(b))
    } else if let Some(hex) = c.strip_prefix("\\x") {
        rest.as_bytes().first() == Some(&u8::from_str_radix(hex, 16).unwrap())
    } else {
        rest.starts_with(c)
    };
    found.then_some((at + 1, String::new())).ok_or(miss(at, c))
}

fn attempt(
    best: &mut Miss,
    g: &Rules,
    arm: &[(&str, char)],
    text: &str,
    mut at: usize,
) -> Result<(usize, Vec<String>), Miss> {
    let mut kids = vec![];
    for &(c, kind) in arm {
        if matches!(kind, '&' | '!') {
            if atom(&mut (0, BTreeSet::new()), g, c, text, at).is_ok() != (kind == '&') {
                return Err(miss(
                    at,
                    if kind == '&' {
                        "lookahead"
                    } else {
                        "exclusion"
                    },
                ));
            }
            continue;
        }
        let mut required = matches!(kind, '+' | ' ');
        loop {
            let checkpoint = best.clone();
            match atom(best, g, c, text, at) {
                Err(e) if required => return Err(e),
                Err(_) => {
                    *best = checkpoint;
                    break;
                }
                Ok((end, child)) => {
                    if !child.is_empty() {
                        kids.push(child)
                    }
                    if at == end && matches!(kind, '+' | '*') {
                        return Err(miss(at, "progress"));
                    }
                    at = end;
                    if matches!(kind, '?' | ' ') {
                        break;
                    }
                    required = false;
                }
            }
        }
    }
    Ok((at, kids))
}

fn parse(
    best: &mut Miss,
    g: &Rules,
    rule: char,
    text: &str,
    start: usize,
) -> Result<(usize, String), Miss> {
    let mut failure = (start, BTreeSet::new());
    for arm in &g[&rule] {
        match attempt(best, g, arm, text, start) {
            Err(e) => {
                if e.0 > best.0 {
                    *best = e.clone()
                } else if e.0 == best.0 {
                    best.1.extend(e.1.clone())
                }
                if e.0 > failure.0 {
                    failure = e
                } else if e.0 == failure.0 {
                    failure.1.extend(e.1)
                }
            }
            Ok((at, kids)) => {
                let suffix = if kids.is_empty() {
                    String::new()
                } else {
                    format!("({})", kids.join(","))
                };
                return Ok((at, format!("{rule}@{start}:{at}{suffix}")));
            }
        }
    }
    Err(failure)
}

pub fn answer(s: &str) -> String {
    let (spec, text) = s.split_once(':').unwrap();
    let mut g = Rules::new();
    let mut order = vec![];
    for piece in spec.split(';') {
        if piece.len() < 2 || !name(piece).is_ascii_uppercase() || piece.as_bytes()[1] != b'=' {
            return "syntax".into();
        }
        let name = name(piece);
        order.push(name);
        let arms = match piece[2..]
            .split('|')
            .map(tokenize)
            .collect::<Result<Vec<_>, _>>()
        {
            Ok(v) => v,
            Err(e) => return e,
        };
        if g.insert(name, arms).is_some() {
            return format!("duplicate {name}");
        }
    }
    for c in order
        .iter()
        .flat_map(|id| g[id].iter().flatten())
        .map(|p| name(p.0))
        .filter(char::is_ascii_uppercase)
    {
        if !g.contains_key(&c) {
            return format!("unknown {c}");
        }
    }
    let mut empty = HashSet::new();
    for _ in 0..g.len() {
        for (&c, arms) in &g {
            if arms.iter().any(|a| a.iter().all(|p| skips(*p, &empty))) {
                empty.insert(c);
            }
        }
    }
    for &c in &order {
        if let Err(e) = dfs(&g, &empty, String::new(), c) {
            return e;
        }
    }
    let mut best = (0, BTreeSet::new());
    let mut e = match parse(&mut best, &g, order[0], text, 0) {
        Ok((end, tree)) if end == text.len() => return tree,
        Ok((end, _)) => miss(end, "end"),
        Err(e) => e,
    };
    if best.0 > e.0 {
        e = best
    } else if best.0 == e.0 {
        e.1.extend(best.1)
    }
    format!(
        "err {} {}",
        e.0,
        e.1.into_iter().collect::<Vec<_>>().join("|")
    )
}
