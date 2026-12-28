use std::fmt::Write;
use std::io::{self, BufRead};

fn decode(s: &str) -> Vec<u8> {
    if s == "-" {
        return vec![];
    }
    (0..s.len())
        .step_by(2)
        .map(|i| u8::from_str_radix(&s[i..i + 2], 16).unwrap())
        .collect()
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
        let suffix = if row.ends_with(b"\r\n") {
            'C'
        } else if row.ends_with(b"\n") {
            'L'
        } else {
            'U'
        };
        write!(answer, " {at}-{end}{suffix}={}", hex(row)).unwrap();
        at = end;
    }
    answer
}

// Rectangular dynamic program. No diagonal pruning.
fn costs(a: &[&[u8]], b: &[&[u8]]) -> Vec<Vec<usize>> {
    let mut table = vec![vec![0; b.len() + 1]; a.len() + 1];
    for x in 0..=a.len() {
        for y in 0..=b.len() {
            table[x][y] = if x == 0 {
                y
            } else if y == 0 {
                x
            } else if a[x - 1] == b[y - 1] {
                table[x - 1][y - 1]
            } else {
                1 + table[x - 1][y].min(table[x][y - 1])
            };
        }
    }
    table
}

fn solve(op: &str, fields: &[Vec<u8>]) -> String {
    match op {
        "L" => spans(&fields[0]),
        "M" => merge(fields),
        "T" => {
            let mut paths = String::from("T");
            for side in [1, 2] {
                let s = script(&lines(&fields[0]), &lines(&fields[side]));
                let cost = s.matches(['+', '-']).count();
                write!(paths, " {cost} {}", if s.is_empty() { "." } else { &s }).unwrap();
            }
            format!("{paths} {}", resolve("m", fields))
        }
        "b" | "l" | "r" | "m" => resolve(op, fields),
        "H" => hunks(fields),
        "S" => {
            let s = script(&lines(&fields[0]), &lines(&fields[1]));
            let cost = s.bytes().filter(|b| *b != 61).count();
            format!("S {cost} {}", if s.is_empty() { "." } else { &s })
        }
        "D" => {
            let (a, b) = (lines(&fields[0]), lines(&fields[1]));
            format!("D {}", costs(&a, &b)[a.len()][b.len()])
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
    let (mut x, mut y) = (a.len(), b.len());
    let mut s = Vec::new();
    while table[x][y] != 0 {
        let d = table[x][y];
        loop {
            if y > 0 && table[x][y - 1] + 1 == d {
                s.push(b'+');
                y -= 1;
                break;
            }
            if x > 0 && table[x - 1][y] + 1 == d {
                s.push(b'-');
                x -= 1;
                break;
            }
            assert_eq!(a[x - 1], b[y - 1]);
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

#[derive(Clone, Copy, Debug)]
struct Hunk {
    x: usize,
    end: usize,
    y: usize,
    stop: usize,
}

fn changes(s: &str) -> Vec<Hunk> {
    let (mut x, mut y) = (0, 0);
    let mut result = vec![];
    for run in s.split('=') {
        let end = x + run.matches('-').count();
        let stop = y + run.matches('+').count();
        if !run.is_empty() {
            result.push(Hunk { x, end, y, stop });
        }
        (x, y) = (end + 1, stop + 1);
    }
    result
}

fn hunks(fields: &[Vec<u8>]) -> String {
    let b = lines(&fields[1]);
    let edits = changes(&script(&lines(&fields[0]), &b));
    let mut out = format!("H {}", edits.len());
    for Hunk { x, end, y, stop } in edits {
        write!(out, " {x}-{end}:{y}-{stop}={}", hex(&b[y..stop].concat())).unwrap();
    }
    out
}

#[derive(Debug)]
struct Region {
    kind: char,
    spans: [std::ops::Range<usize>; 3],
}

fn layout(rows: &[Vec<&[u8]>; 3]) -> Vec<Region> {
    let mut events = vec![];
    for side in 1..=2 {
        for edit in changes(&script(&rows[0], &rows[side])) {
            events.push((edit, side));
        }
    }
    // Find connected components of the full bipartite overlap graph.
    // Use doubled coordinates: an edit occupies its open interior and
    // an insertion occupies the single even point at its gap.
    let extent = |h: Hunk| {
        if h.x == h.end {
            (2 * h.x, 2 * h.x)
        } else {
            (2 * h.x + 1, 2 * h.end - 1)
        }
    };
    let mut components = vec![];
    while let Some(first) = events.pop() {
        let mut group = vec![first];
        let mut i = 0;
        while i < group.len() {
            let (a, b) = extent(group[i].0);
            events.retain(|&(h, side)| {
                let (c, d) = extent(h);
                if group[i].1 != side && a <= d && c <= b {
                    group.push((h, side));
                    false
                } else {
                    true
                }
            });
            i += 1;
        }
        let start = group.iter().map(|(h, _)| h.x).min().unwrap();
        let end = group.iter().map(|(h, _)| h.end).max().unwrap();
        components.push((start, end, group));
    }
    components.sort_by_key(|(x, y, _)| (*x, *y));
    let mut at = [0; 3];
    let mut plan = vec![];
    for (x, end, group) in components {
        if x > at[0] {
            let next = at.map(|pos| pos + (x - at[0]));
            plan.push(Region {
                kind: 'K',
                spans: std::array::from_fn(|i| at[i]..next[i]),
            });
            at = next;
        }
        let mut next = at.map(|pos| pos + (end - x));
        let mut kind = if group.len() > 1 {
            'C'
        } else if group[0].1 == 1 {
            'L'
        } else {
            'R'
        };
        for (h, side) in group {
            next[side] += h.stop - h.y;
            next[side] -= h.end - h.x;
        }
        if kind == 'C' && rows[1][at[1]..next[1]] == rows[2][at[2]..next[2]] {
            kind = 'A';
        }
        plan.push(Region {
            kind,
            spans: std::array::from_fn(|i| at[i]..next[i]),
        });
        at = next;
    }
    if at[0] < rows[0].len() {
        plan.push(Region {
            kind: 'K',
            spans: std::array::from_fn(|i| at[i]..rows[i].len()),
        });
    }
    plan
}

fn merge(fields: &[Vec<u8>]) -> String {
    let rows = std::array::from_fn(|i| lines(&fields[i]));
    let regions = layout(&rows);
    let mut bytes = vec![];
    let mut details = String::new();
    let mut conflicts = 0;
    for r in regions {
        let index = match r.kind {
            'L' | 'A' => 1,
            'R' => 2,
            _ => 0,
        };
        bytes.extend(rows[index][r.spans[index].clone()].concat());
        write!(details, " {}", r.kind).unwrap();
        for span in &r.spans {
            write!(details, ":{}-{}", span.start, span.end).unwrap();
        }
        if r.kind == 'C' {
            conflicts += 1;
            let part = |i: usize| hex(&rows[i][r.spans[i].clone()].concat());
            write!(details, "={}/{}/{}", part(1), part(0), part(2)).unwrap();
        }
    }
    format!(
        "M {conflicts} {}{details}",
        if bytes.is_empty() {
            "-".into()
        } else {
            hex(&bytes)
        }
    )
}

fn quote(data: &[u8]) -> String {
    let mut s = String::from("\"");
    for &b in data {
        match b {
            b'\n' => s.push_str("\\n"),
            b'\r' => s.push_str("\\r"),
            b'\t' => s.push_str("\\t"),
            b'"' => s.push_str("\\\""),
            b'\\' => s.push_str("\\\\"),
            32..=126 => s.push(b as char),
            _ => write!(s, "\\x{b:02x}").unwrap(),
        }
    }
    s.push('"');
    s
}

fn ending(data: &[u8]) -> &'static str {
    if data.is_empty() {
        "empty"
    } else if data.ends_with(b"\r\n") {
        "crlf"
    } else if data.ends_with(b"\n") {
        "lf"
    } else {
        "open"
    }
}

fn resolve(op: &str, fields: &[Vec<u8>]) -> String {
    let rows = std::array::from_fn(|i| lines(&fields[i]));
    let regions = layout(&rows);
    let mut output = vec![];
    let mut conflicts = 0;
    let mut details = String::new();
    let mut pieces = Vec::new();
    for (id, r) in regions.iter().enumerate() {
        write!(details, " {}", r.kind).unwrap();
        for span in &r.spans {
            write!(details, ":{}-{}", span.start, span.end).unwrap();
        }
        let data = |i: usize| rows[i][r.spans[i].clone()].concat();
        let selection = match r.kind {
            'L' | 'A' => "L",
            'R' => "R",
            'K' => "B",
            _ => {
                conflicts += 1;
                match op {
                    "b" => "B",
                    "l" => "L",
                    "r" => "R",
                    _ => "<L|B=R>",
                }
            }
        };
        for part in selection.chars() {
            if let Some(i) = "BLR".find(part) {
                pieces.push((id, part, output.len()));
                output.extend(data(i));
            } else {
                if !output.is_empty() && !output.ends_with(b"\n") {
                    pieces.push((id, 'N', output.len()));
                    output.push(10);
                }
                let label = match part {
                    '<' => "<<<<<<< LEFT\n",
                    '|' => "||||||| BASE\n",
                    '=' => "=======\n",
                    '>' => ">>>>>>> RIGHT\n",
                    _ => unreachable!(),
                };
                pieces.push((id, part, output.len()));
                output.extend(label.as_bytes());
            }
        }
    }
    let mut links = String::new();
    let mut rebuilt = vec![];
    for (i, &(id, src, lo)) in pieces.iter().enumerate() {
        let hi = pieces.get(i + 1).map(|p| p.2).unwrap_or(output.len());
        assert_eq!(rebuilt.len(), lo);
        if let Some(k) = "BLR".find(src) {
            rebuilt.extend(rows[k][regions[id].spans[k].clone()].concat());
        } else {
            rebuilt.extend(
                match src {
                    'N' => "\n",
                    '<' => "<<<<<<< LEFT\n",
                    '|' => "||||||| BASE\n",
                    '=' => "=======\n",
                    '>' => ">>>>>>> RIGHT\n",
                    _ => unreachable!(),
                }
                .as_bytes(),
            );
        }
        assert_eq!(rebuilt.len(), hi);
        write!(links, " {id}:{src}:{lo}-{hi}").unwrap();
    }
    assert_eq!(rebuilt, output);
    format!(
        "{op} {conflicts} {} {} |{details} |{links}",
        ending(&rebuilt),
        quote(&rebuilt)
    )
}
