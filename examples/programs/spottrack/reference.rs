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
    if header != ["frames"] {
        return Err((0, 1, "header"));
    }
    let frames = rows.enumerate().map(|(i, row)| parse(row, i + 1)).collect::<Result<Vec<_>, _>>()?;
    if frames.is_empty() {
        return Err((1, 1, "sequence"));
    }
    let mut text = String::new();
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
