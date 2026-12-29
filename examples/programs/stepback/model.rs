mod ingest;
mod speed;
// Independent comparison. Keep the original words instead of interning names.
use std::fmt::Write;
use std::io::Read;

#[derive(Clone, Copy)]
struct Event<'a> {
    id: usize,
    t: usize,
    line: usize,
    op: &'a str,
    name: &'a str,
    value: i64,
}

fn number(s: &str) -> Option<usize> {
    if s.starts_with('+') {
        None
    } else {
        s.parse().ok()
    }
}

fn parse<'a>(lines: &[&'a str]) -> Result<(Vec<&'a str>, Vec<Event<'a>>), String> {
    let mut head = lines.first().unwrap_or(&"").split_whitespace();
    if head.next() != Some("symbols") {
        return Err("error 1 1 symbols".into());
    }
    let mut names = Vec::new();
    for s in head {
        if !s
            .bytes()
            .enumerate()
            .all(|(i, b)| b == b'_' || b.is_ascii_alphabetic() || i != 0 && b.is_ascii_digit())
            || s.len() > 32
            || names.contains(&s)
            || names.len() == 128
        {
            return Err(format!("error 1 {} name", names.len() + 2));
        }
        names.push(s);
    }
    let mut events = Vec::new();
    for (i, row) in lines.iter().enumerate().skip(1) {
        let bad = |col: usize, why: &str| format!("error {} {} {}", i + 1, col, why);
        if i > 4096 {
            return Err(bad(1, "events"));
        }
        let w: Vec<_> = row.split_whitespace().collect();
        if w.len() < 3 {
            return Err(bad(w.len() + 1, "event"));
        }
        let t = number(w[0]).ok_or_else(|| bad(1, "number"))?;
        if t >= 8 {
            return Err(bad(1, "thread"));
        }
        let line = number(w[1]).ok_or_else(|| bad(2, "number"))?;
        if !(1..=999999).contains(&line) {
            return Err(bad(2, "line"));
        }
        let (name, mut value) = match w.as_slice() {
            [_, _, "return"] => ("", 0),
            [_, _, "enter", name] | [_, _, "set", name, _] => (*name, 0),
            _ => return Err(bad(3, "event")),
        };
        if !name.is_empty() && !names.contains(&name) {
            return Err(bad(4, "name"));
        }
        if w.len() == 5 {
            value = w[4].parse().map_err(|_| bad(5, "number"))?
        }
        events.push(Event {
            id: i,
            t,
            line,
            op: w[2],
            name,
            value,
        });
    }
    Ok((names, events))
}

fn rows(events: &[Event], out: &mut String) {
    for e in events {
        write!(out, "{} {} {} {}", e.id, e.t, e.line, e.op).unwrap();
        if e.op != "return" {
            write!(out, " {}", e.name).unwrap();
        }
        if e.op == "set" {
            write!(out, " {}", e.value).unwrap();
        }
        out.push('\n');
    }
}

#[derive(Clone)]
struct Frame<'a> {
    id: usize,
    name: &'a str,
    vars: std::collections::BTreeMap<&'a str, i64>,
}

type Stacks<'a> = [Vec<Frame<'a>>; 8];

fn val(x: Option<i64>) -> String {
    x.map_or_else(|| "-".into(), |n| n.to_string())
}

fn apply<'a>(stacks: &mut Stacks<'a>, e: Event<'a>) -> Result<String, String> {
    let s = &mut stacks[e.t];
    let fail = |reason: &str| format!("error {} 1 {reason}", e.id + 1);
    if e.op == "enter" {
        if s.len() >= 64 {
            return Err(fail("depth"));
        }
        s.push(Frame {
            id: e.id,
            name: e.name,
            vars: Default::default(),
        });
    }
    let top = s.last().ok_or_else(|| fail("empty"))?;
    let id = top.id;
    let mut before = None;
    let mut after = None;
    if e.op == "set" {
        if !top.vars.contains_key(e.name) && s.iter().map(|f| f.vars.len()).sum::<usize>() == 128 {
            return Err(fail("live"));
        }
        before = s.last_mut().unwrap().vars.insert(e.name, e.value);
        after = Some(e.value);
    } else if e.op == "return" {
        s.pop();
    }
    Ok(format!(
        "event {} frame {id} {} -> {}\n",
        e.id,
        val(before),
        val(after)
    ))
}

fn replay<'a>(events: &[Event<'a>], stop: usize) -> Stacks<'a> {
    let mut s = Default::default();
    for &e in &events[..stop] {
        apply(&mut s, e).unwrap();
    }
    s
}

// Replay counts directly from the flat stacks to enforce the same payload cap.
fn fits_index(events: &[Event], k: usize) -> bool {
    let mut stacks: Stacks = Default::default();
    let mut bytes = 0;
    for &e in events {
        apply(&mut stacks, e).unwrap();
        if e.id % k == 0 {
            bytes += stacks
                .iter()
                .map(|s| 16 + s.iter().map(|f| 24 + 16 * f.vars.len()).sum::<usize>())
                .sum::<usize>();
            if bytes > 4194304 {
                return false;
            }
        }
    }
    true
}

fn position(events: &[Event], stop: usize) -> String {
    if stop == 0 {
        return "stop 0\n".into();
    }
    let e = events[stop - 1];
    let state = replay(events, if e.op == "return" { stop - 1 } else { stop });
    let actor = state[e.t].last().unwrap().id;
    format!("stop {stop} thread {} line {} actor {actor}\n", e.t, e.line)
}

fn show(state: &Stacks, t: usize, out: &mut String) {
    writeln!(out, "thread {t} depth {}", state[t].len()).unwrap();
    for f in state[t].iter().rev() {
        write!(out, "frame {} {}", f.id, f.name).unwrap();
        for (k, v) in &f.vars {
            write!(out, " {k}={v}").unwrap();
        }
        out.push('\n');
    }
}

fn forest(events: &[Event], t: usize, names: bool, out: &mut String) {
    let mut stack = Vec::new();
    let mut calls = Vec::new();
    if names {
        out.push_str("names");
    }
    let mut roots = 0;
    for e in events.iter().filter(|e| e.t == t) {
        if e.op == "enter" {
            if names {
                write!(out, " {}", e.name).unwrap();
            }
            if stack.is_empty() {
                roots += 1;
            }
            calls.push((
                stack.len(),
                e.id,
                e.name,
                stack.last().copied().unwrap_or(0),
            ));
            stack.push(e.id);
        } else if e.op == "return" {
            stack.pop();
        }
    }
    if names {
        out.push('\n');
        return;
    }
    writeln!(out, "roots {roots}").unwrap();
    calls.sort();
    for (depth, id, name, parent) in calls {
        let mut d = depth + 1;
        let mut end = "-".to_string();
        for e in events[id..].iter().filter(|e| e.t == t) {
            if e.op == "enter" {
                d += 1;
            }
            if e.op == "return" {
                d -= 1;
            }
            if d == depth {
                end = e.id.to_string();
                break;
            }
        }
        writeln!(out, "call {id} {name} {end} parent {parent}").unwrap();
    }
}

fn positions(k: usize, size: usize, dir: &str) -> Vec<usize> {
    if dir == "+" {
        (k + 1..=size).collect()
    } else {
        (1..k).rev().collect()
    }
}

fn land(events: &[Event], stop: &mut usize, goal: Option<usize>, out: &mut String) {
    if let Some(p) = goal {
        *stop = p;
        out.push_str(&position(events, p));
    } else {
        out.push_str("miss\n");
    }
}

type Rules<'a> = std::collections::BTreeMap<(&'a str, usize), Option<(&'a str, i64)>>;

fn edit<'a>(rules: &mut Rules<'a>, w: &[&'a str], names: &[&str]) -> Option<&'static str> {
    let name = *w.get(1)?;
    let line = number(w.get(2)?)?;
    if !names.contains(&name) || !(1..=999999).contains(&line) {
        return None;
    }
    let key = (name, line);
    match w {
        ["clear", _, _] => {
            return Some(if rules.remove(&key).is_some() {
                "cleared"
            } else {
                "miss"
            })
        }
        ["break", _, _] => rules.insert(key, None),
        ["break", _, _, local, value] if names.contains(local) => {
            rules.insert(key, Some((*local, value.parse().ok()?)))
        }
        _ => return None,
    };
    Some("set")
}

fn watch_hit(events: &[Event], k: usize, key: (usize, usize, &str)) -> Option<String> {
    let (t, id, name) = key;
    let e = events[k - 1];
    if e.t != t || e.op != "set" || e.name != name {
        return None;
    }
    let s = replay(events, k - 1);
    let frame = s[t].last()?;
    let old = frame.vars.get(name).copied();
    if id != frame.id || old == Some(e.value) {
        return None;
    }
    Some(format!(
        "event {k} frame {id} {} -> {}\n",
        val(old),
        e.value
    ))
}

fn session(lines: &[&str]) -> Result<String, String> {
    let cut = lines
        .iter()
        .position(|s| *s == "script")
        .ok_or_else(|| format!("error {} 1 script", lines.len() + 1))?;
    let (names, events, mut out) = ingest::read(&lines[..cut])?;
    let mut stacks: Stacks = Default::default();
    let mut changes = String::new();
    for &e in &events {
        changes.push_str(&apply(&mut stacks, e)?);
    }
    let mut watch: Option<(usize, usize, &str)> = None;
    if lines.len() - cut - 1 > 512 {
        return Err(format!("error {} 1 queries", cut + 514));
    }
    let mut rules = Rules::new();
    let mut selected = 0;
    let mut stop = 0usize;
    for (i, line) in lines.iter().enumerate().skip(cut + 1) {
        let words: Vec<_> = line.split_whitespace().collect();
        match words.as_slice() {
            ["back"] | ["next"] => {
                let goal = if words[0] == "back" {
                    stop.checked_sub(1)
                } else {
                    (stop < events.len()).then_some(stop + 1)
                };
                land(&events, &mut stop, goal, &mut out);
            }
            ["break" | "clear", ..] => {
                writeln!(
                    out,
                    "{}",
                    edit(&mut rules, &words, &names).unwrap_or("bad breakpoint")
                )
                .unwrap();
            }
            ["continue", dir @ ("+" | "-")] => {
                let goal = positions(stop, events.len(), dir).into_iter().find(|&k| {
                    let e = events[k - 1];
                    if e.t != selected {
                        return false;
                    }
                    let state = replay(&events, if e.op == "return" { k - 1 } else { k });
                    let f = state[e.t].last().unwrap();
                    match rules.get(&(f.name, e.line)) {
                        None => false,
                        Some(None) => true,
                        Some(Some((var, v))) => f.vars.get(var) == Some(v),
                    }
                });
                land(&events, &mut stop, goal, &mut out);
            }
            [op @ ("last" | "watch"), id, name] => {
                if let Some(num) = number(id).filter(|n| {
                    names.contains(name)
                        && replay(&events, stop)[selected].iter().any(|f| f.id == *n)
                }) {
                    let key = (selected, num, *name);
                    if *op == "watch" {
                        watch = Some(key);
                        writeln!(out, "watch {num} {name}").unwrap();
                    } else {
                        let hit = (1..=stop).rev().find_map(|p| watch_hit(&events, p, key));
                        out.push_str(&hit.unwrap_or_else(|| "miss\n".into()));
                    }
                } else {
                    out.push_str("bad watch\n");
                }
            }
            ["find", dir @ ("+" | "-")] => {
                if let Some(key) = watch.filter(|k| k.0 == selected) {
                    let hit = positions(stop, events.len(), dir)
                        .into_iter()
                        .find_map(|p| watch_hit(&events, p, key).map(|desc| (p, desc)));
                    if let Some((k, result)) = hit {
                        stop = k;
                        out.push_str(&position(&events, k));
                        out.push_str(&result);
                    } else {
                        out.push_str("miss\n");
                    }
                } else {
                    out.push_str("bad watch\n");
                }
            }
            ["thread", n] => match number(n).filter(|t| *t < 8) {
                Some(t) => {
                    selected = t;
                    writeln!(out, "selected {t}").unwrap();
                }
                None => out.push_str("bad thread\n"),
            },
            [op @ ("step" | "over" | "out"), dir @ ("+" | "-")] => {
                let start = replay(&events, stop)[selected].len();
                let target = positions(stop, events.len(), dir).into_iter().find(|&k| {
                    if events[k - 1].t != selected {
                        return false;
                    }
                    let depth = replay(&events, k)[selected].len();
                    *op == "step" || depth < start || (*op == "over" && depth == start)
                });
                land(&events, &mut stop, target, &mut out);
            }
            ["replay"] => out.push_str("replay\n"),
            ["index", spacing] => {
                if let Some(k) = number(spacing).filter(|n| *n > 0 && fits_index(&events, *n)) {
                    writeln!(out, "index {k}").unwrap();
                } else {
                    out.push_str("bad index\n");
                }
            }
            ["where"] => out.push_str(&position(&events, stop)),
            ["seek", n] => match number(n).filter(|i| *i <= events.len()) {
                Some(i) => {
                    stop = i;
                    out.push_str(&position(&events, stop));
                }
                None => out.push_str("bad seek\n"),
            },
            ["names" | "tree", n] => match number(n).filter(|t| *t < 8) {
                Some(t) => forest(&events, t, words[0] == "names", &mut out),
                None => out.push_str("bad thread\n"),
            },
            ["show", n] => match number(n).filter(|t| *t < 8) {
                Some(t) => show(&replay(&events, stop), t, &mut out),
                None => out.push_str("bad thread\n"),
            },
            ["changes"] => out.push_str(&changes),
            ["rows"] => rows(&events, &mut out),
            _ => out.push_str("bad command\n"),
        }
        if out.len() > 1048576 {
            return Err(format!("error {} 1 output", i + 1));
        }
    }
    Ok(out)
}

fn main() {
    let mut s = String::new();
    if std::io::stdin()
        .take(4194305)
        .read_to_string(&mut s)
        .is_err()
        || s.len() > 4194304
    {
        println!("error 0 0 input");
        return;
    }
    if std::env::args().nth(1).as_deref() == Some("speed") {
        speed::bench(&s);
        return;
    }
    let mut group = Vec::new();
    let emit = |g: &[&str]| match session(g) {
        Ok(out) => println!("{out}."),
        Err(e) => println!("{e}\n."),
    };
    for line in s.lines() {
        if line == "%%" {
            emit(&group);
            group.clear();
        } else if line.len() > 8192 || group.len() == 12500 {
            println!("error 0 0 input");
            return;
        } else {
            group.push(line);
        }
    }
    if !group.is_empty() {
        emit(&group);
    }
}
