use std::io::{self, BufRead};
use std::fmt::Write;

fn decode(s: &str) -> Vec<u8> {
    if s == "-" { return vec![]; }
    (0..s.len()).step_by(2).map(|i| u8::from_str_radix(&s[i..i+2], 16).unwrap()).collect()
}

fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

fn lines(data: &[u8]) -> Vec<&[u8]> {
    data.split_inclusive(|b| *b == 10).collect()
}

fn spans(raw: &[u8]) -> String {
    let rows = lines(raw);
    let mut answer = format!("L {}", rows.len());
    let mut at = 0;
    for row in rows {
        let end = at + row.len();
        let suffix = if row.ends_with(b"\r\n") {'C'} else if row.ends_with(b"\n") {'L'} else {'U'};
        write!(answer, " {at}-{end}{suffix}={}", hex(row)).unwrap();
        at = end;
    }
    answer
}

fn solve(op: &str, fields: &[Vec<u8>]) -> String {
    match op {
        "L" => spans(&fields[0]),
        _ => panic!("bad request"),
    }
}

fn main() {
    for line in io::stdin().lock().lines() {
        let request = line.unwrap();
        let mut parts = request.split(' ');
        let op = parts.next().unwrap();
        let fields: Vec<_> = parts.map(decode).collect();
        println!("{}", solve(op, &fields));
    }
}
