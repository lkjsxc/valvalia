// Independent implementation. Use ordered maps to parse and sort in one pass.
use std::collections::BTreeMap;
use std::fmt::Write;
use std::io::{self, Read};

type Point = (i64, i64);
type Frame = BTreeMap<i64, Point>;
type Error = (usize, usize, &'static str);
type Report = Result<String, Error>;

fn parse(text: &str, row: usize) -> Result<Frame, Error> {
    if row > 32 {
        return Err((row, 1, "limit"));
    }
    let words: Vec<_> = text.split_whitespace().collect();
    let number = |i: usize| words[i].parse::<i64>().map_err(|_| (row, i + 1, "integer"));
    if words.is_empty() || number(0)? != row as i64 - 1 {
        return Err((row, 1, "sequence"));
    }
    if (words.len() - 1) % 3 != 0 {
        return Err((row, words.len() + 1, "triple"));
    }
    if words.len() > 19 {
        return Err((row, 20, "spots"));
    }
    let mut points = Frame::new();
    for i in (1..words.len()).step_by(3) {
        let tag = number(i)?;
        if points.contains_key(&tag) {
            return Err((row, i + 1, "duplicate"));
        }
        let coordinate = |i| {
            let n = number(i)?;
            if (-10000..=10000).contains(&n) { Ok(n) } else { Err((row, i + 1, "coordinate")) }
        };
        points.insert(tag, (coordinate(i + 1)?, coordinate(i + 2)?));
    }
    Ok(points)
}

fn request(line: &str) -> Report {
    let mut rows = line.split('|');
    let header: Vec<_> = rows.next().unwrap().split_whitespace().collect();
    if header != ["frames"] && header != ["predict"] {
        return Err((0, 1, "header"));
    }
    let frames = rows.enumerate().map(|(i, row)| parse(row, i + 1)).collect::<Result<Vec<_>, _>>()?;
    if frames.is_empty() {
        return Err((1, 1, "sequence"));
    }
    let mut text = String::new();
    if header == ["predict"] { return trace(&frames); }
    let mut id = 0;
    for (n, frame) in frames.iter().enumerate() {
        writeln!(text, "frame {n} {}", frame.len()).unwrap();
        for (tag, (x, y)) in frame {
            id += 1;
            writeln!(text, "new {id} {tag} {x} {y}").unwrap();
        }
    }
    Ok(text)
}

fn main() {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input).unwrap();
    for line in input.lines() {
        match request(line) {
            Ok(report) => print!("{report}"),
            Err((r, c, reason)) => println!("error {r} {c} {reason}"),
        }
        println!(".");
    }
}
type History = Vec<(usize, i64, Point, i64)>;

fn forecast(path: &History, now: usize) -> Point {
    let &(t, _, (x, y), _) = path.last().unwrap();
    let (s, _, (a, b), _) = path.iter().rev().nth(1).copied().unwrap_or((t, 0, (x, y), 0));
    let extend = |v: i64, u: i64| 2 * (v + (v - u) * (now - t) as i64)
        - if t - s == 2 { (v - u) * (now - t) as i64 } else { 0 };
    (extend(x, a), extend(y, b))
}

fn frac(n: i64, d: i64) -> String {
    let g = (1..=d).rev().find(|i| d % i == 0 && n % i == 0).unwrap();
    format!("{}/{}", n / g, d / g)
}

fn trace(frames: &[Frame]) -> Report {
    let mut path = History::new();
    let mut text = String::new();
    for (n, frame) in frames.iter().enumerate() {
        if frame.len() > 1 { return Err((n + 1, 5, "single")); }
        if let Some(last) = path.last() {
            if n - last.0 > 2 { return Err((n + 1, 1, "closed")); }
            let (x, y) = forecast(&path, n);
            writeln!(text, "predict {n} 1 {} {}", frac(x, 2), frac(y, 2)).unwrap();
        }
        if let Some((&tag, &point)) = frame.first_key_value() {
            path.push((n, tag, point, 0));
        }
    }
    Ok(text)
}
