// Independent value witness. Each screen is a vector of unpacked tiles.
use std::io::{self, BufRead};

type Answer<T> = Result<T, String>;
type Pixels = Vec<u8>;

struct Reader<'a> {
    tokens: std::str::SplitWhitespace<'a>,
    at: usize,
}

impl<'a> Reader<'a> {
    fn next(&mut self) -> Answer<&'a str> {
        let s = self.tokens.next().ok_or_else(|| format!("end {}", self.at))?;
        self.at += 1;
        Ok(s)
    }
    fn num(&mut self, hi: usize) -> Answer<usize> {
        let i = self.at;
        let s = self.next()?;
        if !s.bytes().all(|c| c.is_ascii_digit()) {
            return Err(format!("digit {i}"));
        }
        let n = s.parse().map_err(|_| format!("overflow {i}"))?;
        if !(1..=hi).contains(&n) {
            return Err(format!("range {i}"));
        }
        Ok(n)
    }
    fn row(&mut self, width: usize) -> Answer<Pixels> {
        let i = self.at;
        let s = self.next()?;
        if s.len() != width {
            return Err(format!("width {i}"));
        }
        s.bytes().map(|c| match c {
            b'0'..=b'3' => Ok(c-b'0'),
            _ => Err(format!("pixel {i}")),
        }).collect()
    }
}

fn digits(p: &[u8]) -> String {
    p.iter().map(|x| (x+48) as char).collect()
}

fn solve(line: &str) -> Answer<String> {
    let mut r = Reader { tokens: line.split_whitespace(), at: 0 };
    let op = r.next()?;
    let s = r.num(usize::MAX)?;
    if ![2,8].contains(&s) { return Err("side 1".into()); }
    let w = r.num(64)?;
    let h = r.num(64)?;
    let k = r.num(64)?;
    let n = r.num(256)?;
    if w*h > 1024 { return Err("cells 3".into()); }
    if w*h*n > 8192 || w*h*n*s*s > 65536 || w*h*n*k*n > 4000000 {
        return Err("work 5".into());
    }
    let mut frames = vec![vec![vec![]; w*h]; n];
    for frame in &mut frames {
        for y in 0..s*h {
            for (x, &v) in r.row(s*w)?.iter().enumerate() {
                frame[y/s*w+x/s].push(v);
            }
        }
    }
    if r.tokens.next().is_some() { return Err(format!("extra {}", r.at)); }
    if op == "grid" {
        let mut out = String::from("tiles");
        for tile in frames.iter().flatten() {
            out += " ";
            out += &digits(tile);
        }
        return Ok(out);
    }
    Err("verb 0".into())
}

fn main() {
    for line in io::stdin().lock().lines() {
        let line = line.unwrap();
        if line.len() > 524288 { println!("err bytes 524288"); break; }
        println!("{}", solve(&line).unwrap_or_else(|e| format!("err {e}")));
    }
}
