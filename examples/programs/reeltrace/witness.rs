//! Independent Rust log comparison.
use std::collections::BTreeMap;
use std::io::{self, Read};
type Reply = Result<String, &'static str>;

fn number(s: &str) -> Result<usize, &'static str> {
    if !s.bytes().all(|b| b.is_ascii_digit()) { return Err("number"); }
    s.parse::<usize>().ok().filter(|x| *x <= 1_000_000_000_000).ok_or("number")
}

fn name(s: &str) -> Result<&str, &'static str> {
    if s.len() > 16 || s.is_empty() || !s.bytes().all(|b| b == b'_' || b.is_ascii_alphanumeric()) {
        return Err("name");
    }
    Ok(s)
}

#[derive(Default)]
struct Shop {
    masters: BTreeMap<String, usize>,
    revision: usize,
}

impl Shop {
    fn execute(&mut self, row: &[&str], _line: usize) -> Reply {
        match row {
            ["new", key, n] => {
                let key = name(key)?;
                let length = number(n)?;
                if length == 0 { return Err("length"); }
                if self.masters.contains_key(key) { return Err("used"); }
                if self.masters.len() == 128 { return Err("runs"); }
                self.masters.insert(key.to_owned(), length);
            }
            ["?master", key] => {
                let n = self.masters.get(name(key)?).ok_or("unknown")?;
                return Ok(format!("master {key} {n}"));
            }
            _ => return Err("syntax"),
        }
        self.revision += 1;
        Ok(format!("ok {}", self.revision))
    }
}

fn serve(lines: impl Iterator<Item = impl AsRef<str>>, out: &mut String) {
    let mut shop = Shop::default();
    let (mut queries, mut commands) = (0, 0);
    for (i, line) in lines.enumerate() {
        let row: Vec<_> = line.as_ref().split_ascii_whitespace().collect();
        if row.first().is_some_and(|w| w.starts_with('?')) { queries += 1 } else { commands += 1 }
        let n = i + 1;
        if queries > 2048 || commands > 256 {
            out.push_str(&format!("{n} error records\n"));
            break;
        }
        let answer = shop.execute(&row, n).unwrap_or_else(|e| format!("error {e}"));
        out.push_str(&format!("{n} {answer}\n"));
        if out.len() > 4000000 { return; }
    }
    out.push_str(".\n");
}

fn main() {
    let mut text = Vec::new();
    io::stdin().take(1000001).read_to_end(&mut text).unwrap();
    if text.len() > 1000000 { println!("error input"); return; }
    if text.iter().any(|&c| c != 10 && !(32..=126).contains(&c)) { println!("error ascii"); return; }
    let text = String::from_utf8(text).unwrap();
    let mut log = Vec::new();
    let mut out = String::new();
    for line in text.lines() {
        if line == "." {
            if log.first() == Some(&"+") {
                serve(log.iter().skip(1).map(|s: &&str| s.to_string()), &mut out);
            } else {
                serve(log.iter().copied(), &mut out);
            }
            if out.len() > 4000000 { println!("error output"); return; }
            log.clear();
        } else { log.push(line); }
    }
    if !log.is_empty() { out.push_str("error terminator\n"); }
    print!("{out}");
}
