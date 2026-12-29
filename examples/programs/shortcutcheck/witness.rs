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

fn evaluate(text: &str) -> Checked<String> {
    let mut maps: Vec<Map> = Vec::new();
    let mut keys = vec![];
    let mut clock = 0;
    let mut ended = false;
    let mut mode = "parse";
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
                if mode != "parse" { return Err((n, 2, "mode")); }
            }
            "map" if keys.is_empty() => {
                fields(3)?;
                if maps.len() == 2 { return Err((n, 1, "maps")); }
                name(words[1], n, 2)?;
                if maps.iter().any(|m| m.name == words[1]) { return Err((n, 2, "map-name")); }
                let wait = number(words[2], n, 3)?;
                if wait == 0 { return Err((n, 3, "wait")); }
                maps.push(Map { name: words[1], wait, rows: vec![] });
            }
            "bind" if !maps.is_empty() && keys.is_empty() => {
                if words.len() < 3 { fields(3)?; }
                name(words[1], n, 2)?;
                let map = maps.last_mut().unwrap();
                if map.rows.len() == 256 { return Err((n, 1, "rows")); }
                for (j, word) in words.iter().enumerate().skip(2) {
                    if j == 18 { return Err((n, j+1, "width")); }
                    name(word, n, j+1)?;
                }
                map.rows.push((words[1], words[2..].to_vec(), n));
            }
            cmd @ ("key" | "end") if !maps.is_empty() => {
                fields(if cmd == "key" { 3 } else { 2 })?;
                let at = number(words[1], n, 2)?;
                if at < clock { return Err((n, 2, "order")); }
                clock = at;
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
    assert_eq!(mode, "parse");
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
    let text = fs::read_to_string(env::args().nth(1).unwrap()).unwrap();
    for frame in text.split("\n.\n") {
        match evaluate(frame) {
            Ok(out) => print!("{out}"),
            Err((line, col, why)) => println!("error {line} {col} {why}"),
        }
        println!(".");
    }
}
