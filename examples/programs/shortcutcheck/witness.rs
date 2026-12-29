mod speed;
use std::{env, fs};

type Fault = (usize, usize, &'static str);
type Checked<T> = Result<T, Fault>;

struct Map<'a> {
    name: &'a str,
    wait: usize,
    rows: Vec<(&'a str, Vec<&'a str>, usize)>,
}

fn name(word: &str, line: usize, col: usize) -> Checked<()> {
    if word.len() <= 24 && word.bytes().all(|b| b.is_ascii_alphanumeric() || b"_-".contains(&b)) {
        Ok(())
    } else {
        Err((line, col, "name"))
    }
}

fn number(word: &str, line: usize, col: usize) -> Checked<usize> {
    word.parse().ok().filter(|&x| x <= 1_000_000_000 && !word.starts_with('+'))
        .ok_or((line, col, "time"))
}

#[derive(PartialEq, PartialOrd)]
enum Event { Key=2, Timeout=1, End=3 }

fn trace(map: &Map, keys: &[(usize, &str)], end: usize, closed: bool) -> String {
    let mut out = String::new();
    let mut start = 0;
    let mut settle = |stop: usize, now: usize, forced: Option<&str>| {
        while start < stop {
            let mut open = vec![];
            let mut longer = false;
            for key in &keys[start..stop] {
                open.push(key.1);
                longer = map.rows.iter().any(|r| r.1.starts_with(&open) && r.1.len() > open.len());
                if !longer { break; }
            }
            if longer && forced.is_none() { break; }
            let best = map.rows.iter().filter(|r| open.starts_with(&r.1)).max_by_key(|r| r.1.len());
            let (kind, name, used, why) = match best {
                Some((a, seq, _)) => ("action", *a, seq.len(),
                    if seq.len() == open.len() { "exact" } else { "mismatch" }),
                None => ("literal", keys[start].1, 1,
                    if map.rows.iter().any(|r| r.1[0] == open[0]) { "mismatch" } else { "unbound" }),
            };
            let why = if longer { forced.unwrap() } else { why };
            out += &format!("{} {kind} {name} {} {} {now} {why}\n", map.name, start+1, start+used);
            start += used;
        }
    };
    for i in 0..=keys.len() {
        let now = keys.get(i).map(|k| k.0).unwrap_or(end);
        if i > 0 && keys[i-1].0 + map.wait <= now {
            settle(i, keys[i-1].0 + map.wait, Some("timeout"));
        }
        if i == keys.len() {
            if closed { settle(i, now, Some("end")); }
        } else {
            settle(i+1, now, None);
        }
    }
    out
}

fn compare(left: &str, right: &str, n: usize, previous: usize) -> String {
    fn expanded(trace: &str) -> Vec<(Vec<&str>, usize)> {
        let mut result = vec![];
        for line in trace.lines() {
            let cols: Vec<_> = line.split_whitespace().collect();
            let start = cols[3].parse::<usize>().unwrap();
            let end = cols[4].parse::<usize>().unwrap();
            assert_eq!(start, result.len() + 1);
            for _ in start..=end {
                result.push((cols[1..5].to_vec(), cols[5].parse().unwrap()));
            }
        }
        result
    }
    let a = expanded(left);
    let b = expanded(right);
    let mut changes = String::new();
    let first = (0..n).find(|&i| a[i].0 != b[i].0);
    for i in previous..n {
        if a[i].1 != b[i].1 {
            changes += &format!("timing {} {} {}\n", i+1, a[i].1, b[i].1);
        }
    }
    format!("first {}\n{changes}", first.map_or("none".into(), |i| (i+1).to_string()))
}

type Pass = (&'static str, usize, usize);

fn batches(maps: &[Map], keys: &[(usize, &str)], passes: &[Pass],
           id: usize, audit: bool, cancelled: bool, stale: bool) -> String {
    let mut out = String::new();
    if audit {
        out += &format!("script {id} maps 1 {} 2 {}\n", maps[0].name, maps[1].name);
    }
    let mut logs = [String::new(), String::new()];
    let mut previous = 0;
    for (step, &(kind, seen, now)) in passes.iter().enumerate() {
        if audit {
            if step > 0 { out += "reject stale pass\n"; }
            else if stale { out += "reject cancelled script\n"; }
            out += "reject duplicate map range deadline\nretry saved\n";
        }
        out += &format!("pass {} {kind} {now}\n", step+1);
        let fresh = std::thread::scope(|scope| {
            let left = scope.spawn(|| trace(&maps[0], &keys[..seen], now, kind == "end"));
            let right = trace(&maps[1], &keys[..seen], now, kind == "end");
            [left.join().unwrap(), right]
        });
        let mut common = seen;
        for (i, map) in maps.iter().enumerate() {
            let next = fresh[i].lines().last().map_or(1, |s|
                s.split_whitespace().nth(4).unwrap().parse::<usize>().unwrap() + 1);
            common = common.min(next-1);
            let expiry = if next <= seen { (keys[seen-1].0 + map.wait).to_string() }
                         else { "-".into() };
            out += &format!("{} next {next} seen {seen} expiry {expiry}\n", map.name);
            out += fresh[i].strip_prefix(&logs[i]).unwrap();
        }
        if audit { out += "reject published\n"; }
        logs = fresh;
        out += &format!("settled {common}\n");
        out += &compare(&logs[0], &logs[1], common, previous);
        previous = common;
    }
    if cancelled { out += "cancelled\n"; }
    else { assert_eq!(previous, keys.len()); }
    out
}

fn evaluate(text: &str, id: usize, stale: &mut bool, timed: bool) -> Checked<String> {
    let mut maps: Vec<Map> = Vec::new();
    let mut keys = vec![];
    let mut clock = 0;
    let mut ended = false;
    let mut cancelled = false;
    let mut mode = "compare";
    let mut passes: Vec<Pass> = vec![];
    let mut issued = 0;
    let mut playing = false;
    for (i, raw) in text.lines().enumerate() {
        let n = i + 1;
        if raw.len() > 1024 { return Err((n, 1, "line")); }
        let words: Vec<_> = raw.split_ascii_whitespace().collect();
        if words.is_empty() { continue; }
        if ended { return Err((n, 1, "after-end")); }
        let fields = |count: usize| {
            if count == words.len() { Ok(()) }
            else { Err((n, count.min(words.len()) + 1, "fields")) }
        };
        match words[0] {
            "show" if i == 0 => {
                fields(2)?;
                mode = words[1];
                if mode != "pairs" && mode != "lookup" && mode != "trace" && mode != "compare" && mode != "batches" && mode != "delivery" && mode != "parse" { return Err((n, 2, "mode")); }
            }
            "map" if !playing => {
                fields(3)?;
                if maps.len() == 2 { return Err((n, 1, "maps")); }
                name(words[1], n, 2)?;
                if maps.iter().any(|m| m.name == words[1]) { return Err((n, 2, "map-name")); }
                let wait = number(words[2], n, 3)?;
                if wait == 0 { return Err((n, 3, "wait")); }
                maps.push(Map { name: words[1], wait, rows: vec![] });
            }
            "bind" if !maps.is_empty() && !playing => {
                if words.len() < 3 { fields(3)?; }
                name(words[1], n, 2)?;
                let map = maps.last_mut().unwrap();
                let mut start = 3;
                for alias in words[2..].split(|w| *w == "|") {
                    if alias.is_empty() { return Err((n, start, "empty")); }
                    if map.rows.len() == 256 { return Err((n, 1, "rows")); }
                    for (j, word) in alias.iter().enumerate() {
                        if j == 16 { return Err((n, start+j, "width")); }
                        name(word, n, start+j)?;
                    }
                    if map.rows.iter().any(|row| row.1 == alias) {
                        return Err((n, start, "duplicate"));
                    }
                    map.rows.push((words[1], alias.to_vec(), n));
                    start += alias.len() + 1;
                }
            }
            "cancel" if mode == "delivery" && maps.len() == 2 => {
                fields(1)?;
                if issued != keys.len() {
                    if passes.len() == 128 { return Err((n, 1, "passes")); }
                    if keys.len() - issued > 64 { return Err((n, 1, "batch")); }
                    passes.push(("keys", keys.len(), clock));
                }
                if passes.is_empty() { return Err((n, 1, "no-pass")); }
                cancelled = true;
                ended = true;
            }
            "pass" if matches!(mode, "batches" | "delivery") && maps.len() == 2 => {
                playing = true;
                fields(1)?;
                if passes.len() == 128 { return Err((n, 1, "passes")); }
                if keys.len() - issued > 64 { return Err((n, 1, "batch")); }
                passes.push(("keys", keys.len(), clock));
                issued = keys.len();
            }
            cmd @ ("key" | "end" | "advance") if !maps.is_empty()
                && (cmd != "advance" || matches!(mode, "batches" | "delivery")) => {
                playing = true;
                fields(if cmd == "key" { 3 } else { 2 })?;
                let at = number(words[1], n, 2)?;
                if at < clock { return Err((n, 2, "order")); }
                if matches!(mode, "batches" | "delivery") {
                    if maps.len() != 2 { return Err((n, 1, "two-maps")); }
                    if cmd != "key" {
                        if passes.len() == 128 { return Err((n, 1, "passes")); }
                        if keys.len() - issued > 64 { return Err((n, 1, "batch")); }
                        if issued != keys.len() {
                            passes.push(("keys", keys.len(), clock));
                            issued = keys.len();
                        }
                        if passes.len() == 128 { return Err((n, 1, "passes")); }
                        passes.push((if cmd == "end" { "end" } else { "advance" }, issued, at));
                    }
                }
                clock = at;
                if cmd == "advance" { continue; }
                if cmd == "end" { ended = true; }
                else {
                    if keys.len() == 4096 { return Err((n, 1, "keys")); }
                    name(words[2], n, 3)?;
                    keys.push((at, words[2]));
                }
            }
            _ => return Err((n, 1, "command"))
        }
    }
    if !ended { return Err((text.lines().count() + 1, 1, "missing-end")); }
    if timed {
        assert_eq!(maps.len(), 1);
        return Ok(speed::measure(&maps[0], &keys, clock));
    }
    if matches!(mode, "batches" | "delivery") {
        let audit = mode == "delivery";
        let result = batches(&maps, &keys, &passes, id, audit, cancelled, *stale);
        if audit { *stale = cancelled; }
        return Ok(result);
    }
    if mode == "trace" || mode == "compare" {
        if maps.len() == 1 { return Ok(trace(&maps[0], &keys, clock, true)); }
        return Ok(std::thread::scope(|scope| {
            let old = scope.spawn(|| trace(&maps[0], &keys, clock, true));
            let b = trace(&maps[1], &keys, clock, true);
            let a = old.join().unwrap();
            let diff = if mode == "trace" { String::new() } else { compare(&a, &b, keys.len(), 0) };
            a + &b + &diff
        }));
    }
    if mode == "lookup" {
        let mut out = String::new();
        for map in maps {
            let mut paths = std::collections::BTreeSet::new();
            for (_, keys, _) in &map.rows {
                for j in 0..=keys.len() { paths.insert(&keys[..j]); }
            }
            for path in paths {
                let (a, i) = map.rows.iter().find(|r| r.1 == path)
                    .map(|r| (r.0, r.2)).unwrap_or(("-", 0));
                let more = map.rows.iter().any(|r| r.1.len()>path.len() && r.1.starts_with(path));
                out += &format!("node {} {i} {a} {} [{}]\n", map.name,
                    if more { "+" } else { "." }, path.join(" "));
            }
        }
        return Ok(out);
    }
    if mode == "pairs" {
        let mut out = String::new();
        for mut map in maps {
            map.rows.sort_by_key(|row| row.1.clone());
            for (a, x, i) in &map.rows {
                for (b, y, j) in &map.rows {
                    if x.len() < y.len() && y.starts_with(x) {
                        out += &format!("pair {} {i} {a} {} | {j} {b} {}\n",
                                        map.name, x.join(" "), y.join(" "));
                    }
                }
            }
        }
        return Ok(out);
    }
    let mut out = String::new();
    for map in maps {
        out += &format!("map {} {} {}\n", map.name, map.wait, map.rows.len());
    }
    for (i,(at, key)) in keys.iter().enumerate() {
        out += &format!("key {} {at} {key}\n", i + 1);
    }
    Ok(out + &format!("end {clock}\n"))
}

fn main() {
    assert!(Event::Timeout < Event::Key && Event::Key < Event::End);
    let text = fs::read_to_string(env::args().nth(1).unwrap()).unwrap();
    let mut stale = false;
    let timed = env::args().nth(2).as_deref() == Some("timed");
    for (i, frame) in text.split("\n.\n").enumerate() {
        match evaluate(frame, i+1, &mut stale, timed) {
            Ok(out) => print!("{out}"),
            Err((line, col, why)) => println!("error {line} {col} {why}"),
        }
        println!(".");
    }
}
