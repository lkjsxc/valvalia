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

// Rectangular dynamic program. No diagonal pruning.
fn costs(a: &[&[u8]], b: &[&[u8]]) -> Vec<Vec<usize>> {
    let mut table = vec![vec![0; b.len()+1]; a.len()+1];
    for x in 0..=a.len() {
        for y in 0..=b.len() {
            table[x][y] = if x == 0 {y} else if y == 0 {x}
                else if a[x-1] == b[y-1] {table[x-1][y-1]}
                else {1+table[x-1][y].min(table[x][y-1])};
        }
    }
    table
}

fn solve(op: &str, fields: &[Vec<u8>]) -> String {
    match op {
        "L" => spans(&fields[0]),
        "H" => hunks(fields),
        "S" => {
            let s = script(&lines(&fields[0]), &lines(&fields[1]));
            let cost = s.bytes().filter(|b| *b != 61).count();
            format!("S {cost} {}", if s.is_empty() {"."} else {&s})
        }
        "D" => {
            let (a,b) = (lines(&fields[0]), lines(&fields[1]));
            format!("D {}", costs(&a,&b)[a.len()][b.len()])
        }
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

// Select the last edit by scanning all optimal predecessor cells, not
// by storing the path taken during DP. A longer equal suffix loses ties.
fn script(a: &[&[u8]], b: &[&[u8]]) -> String {
    let table = costs(a, b);
    let (mut x,mut y) = (a.len(),b.len());
    let mut s = Vec::new();
    while table[x][y] != 0 {
        let d = table[x][y];
        loop {
            if y > 0 && table[x][y-1] + 1 == d {
                s.push(b'+');
                y -= 1;
                break;
            }
            if x > 0 && table[x-1][y] + 1 == d {
                s.push(b'-');
                x -= 1;
                break;
            }
            assert_eq!(a[x-1], b[y-1]);
            s.push(b'=');
            x -= 1;
            y -= 1;
        }
    }
    assert_eq!(x, y);
    s.extend(vec![b'='; x]);
    s.reverse();
    String::from_utf8(s).unwrap()
}

#[derive(Clone,Copy,Debug)]
struct Hunk { x: usize, end: usize, y: usize, stop: usize }

fn changes(s: &str) -> Vec<Hunk> {
    let (mut x, mut y) = (0,0);
    let mut result = vec![];
    for run in s.split('=') {
        let end = x + run.matches('-').count();
        let stop = y + run.matches('+').count();
        if !run.is_empty() { result.push(Hunk{x,end,y,stop}); }
        (x,y) = (end+1,stop+1);
    }
    result
}

fn hunks(fields: &[Vec<u8>]) -> String {
    let b = lines(&fields[1]);
    let edits = changes(&script(&lines(&fields[0]),&b));
    let mut out = format!("H {}", edits.len());
    for Hunk{x,end,y,stop} in edits {
        write!(out, " {x}-{end}:{y}-{stop}={}",hex(&b[y..stop].concat())).unwrap();
    }
    out
}
