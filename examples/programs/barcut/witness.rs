mod reference;
use std::io::{self, BufRead};

type Result<T> = std::result::Result<T, String>;

struct Job {
    saw: usize,
    bars: Vec<(usize, usize)>,
    parts: Vec<(String, usize)>,
}

struct Tokens<'a> {
    fields: std::str::SplitAsciiWhitespace<'a>,
    pos: usize,
}

impl<'a> Tokens<'a> {
    fn next(&mut self) -> Result<&'a str> {
        self.pos += 1;
        self.fields
            .next()
            .ok_or_else(|| format!("error {} missing", self.pos))
    }

    fn number(&mut self, min: usize, max: usize) -> Result<usize> {
        let s = self.next()?;
        if s.len() <= 6 && s.bytes().all(|b| b.is_ascii_digit()) {
            if let Ok(n) = s.parse::<usize>() {
                if (min..=max).contains(&n) {
                    return Ok(n);
                }
            }
        }
        Err(format!("error {} range", self.pos))
    }

    fn read(&mut self) -> Result<Job> {
        let saw = self.number(1, 999999)?;
        let mut bars = vec![];
        for _ in 0..self.number(0, 8)? {
            let id = self.number(1, 999999)?;
            if bars.iter().any(|&(i, _)| i == id) {
                return Err(format!("error {} bar", self.pos));
            }
            bars.push((id, self.number(1, 999999)?));
        }
        bars.sort();
        let mut parts = vec![];
        for _ in 0..self.number(0, 16)? {
            let name = self.next()?;
            if name.len() > 24
                || !name
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b == b'_' || b == b'-')
            {
                return Err(format!("error {} name", self.pos));
            }
            if parts.iter().any(|(n, _)| n == name) {
                return Err(format!("error {} piece", self.pos));
            }
            parts.push((name.to_owned(), self.number(1, 999999)?));
        }
        Ok(Job { saw, bars, parts })
    }
}

fn reply(line: &str) -> Result<String> {
    let mut t = Tokens {
        fields: line.split_ascii_whitespace(),
        pos: 0,
    };
    let mode = t.next()?;
    let j = t.read()?;
    if mode == "bench" {
        let policy = t.next()?;
        let quantum = t.number(1, 100_000)?;
        return reference::bench(&j, policy, quantum);
    }
    if mode == "plain" {
        let limit = t.number(1, 100_000)?;
        return reference::scoped(&j, limit);
    }
    if t.fields.next().is_some() {
        return Err(format!("error {} extra", t.pos + 1));
    }
    match mode {
        "stock" if j.parts.is_empty() => Ok("empty 0".into()),
        "stock" => Ok(format!(
            "stock {} {} {} {}",
            j.saw,
            j.bars.len(),
            j.bars.iter().map(|b| b.1).sum::<usize>(),
            j.parts.len()
        )),
        _ => Err("error 1 command".into()),
    }
}

fn main() {
    for line in io::stdin().lock().lines() {
        println!("{}", reply(&line.unwrap()).unwrap_or_else(|e| e));
    }
}
