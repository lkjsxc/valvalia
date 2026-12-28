use std::io::{self, Read};
fn cells<const SIZE: usize>(log: &[Vec<usize>]) {
    let mut flat = [0u64; SIZE];
    let w = SIZE / 2;
    let mut cursor = 0;
    let mut last = None;
    for a in log {
        match a[0] {
            1 => {
                cursor = a[1].min(w - 1) + w * a[2].min(1);
                last = cursor.checked_sub(1).filter(|_| cursor % w != 0);
            }
            2 => write_cell(&mut flat, w, &mut cursor, &mut last, a[1], a[2]),
            3 => {
                for x in cursor..(cursor + a[1]).min((cursor / w + 1) * w) {
                    remove(&mut flat, x);
                }
            }
            _ => continue,
        }
        print!("C {} {}", cursor % w, cursor / w);
        for c in flat {
            print!(" {c}");
        }
        println!();
    }
}
fn main() {
    let mut text = String::new();
    io::stdin().read_to_string(&mut text).unwrap();
    let log: Vec<Vec<usize>> = text
        .lines()
        .filter(|s| !s.trim().is_empty())
        .map(parse)
        .collect();
    cells::<8>(&log);
    cells::<16>(&log);
    // Each following scene starts afresh.
    for a in &log {
        if a[0] == 4 {
            decode(a);
        }
    }
    replay(&log);
}
fn decode(a: &[usize]) {
    let bytes: Vec<_> = a[2..].iter().map(|&n| n as u8).collect();
    let n = std::str::from_utf8(&bytes)
        .err()
        .map_or(bytes.len(), |e| e.valid_up_to());
    print!("D");
    for c in std::str::from_utf8(&bytes[..n]).unwrap().chars() {
        match c {
            '\t' => print!(" TAB"),
            '\r' => print!(" CR"),
            '\n' => print!(" LF"),
            _ => print!(" {}", c as u32),
        }
    }
    if n != bytes.len() {
        print!(" !{n}");
    }
    println!();
}
const HEAD: u64 = 1 << 42;
const TAIL: u64 = 1 << 43;
fn remove(row: &mut [u64], x: usize) {
    if row[x] & HEAD != 0 {
        row[x + 1] = 0;
    }
    if row[x] & TAIL != 0 {
        row[x - 1] = 0;
    }
    row[x] = 0;
}
fn write_cell(
    row: &mut [u64],
    w: usize,
    cursor: &mut usize,
    last: &mut Option<usize>,
    c: usize,
    style: usize,
) {
    let x = *cursor;
    let attr = (style as u64) << 48;
    match c {
        769 | 776 => {
            if let Some(mut i) = *last {
                if row[i] & TAIL != 0 {
                    i -= 1;
                }
                if row[i] != 0 {
                    row[i] = (row[i] & !(((1 << 21) - 1) << 21)) + (c as u64) * (1 << 21);
                }
            }
        }
        30028 | 128578 if x % w == w - 1 => (),
        _ => {
            remove(row, x);
            row[x] = attr + c as u64;
            let mut end = x;
            if matches!(c, 30028 | 128578) {
                end += 1;
                remove(row, end);
                row[x] += HEAD;
                row[end] = attr + TAIL;
            }
            *last = Some(end);
            *cursor = if end % w == w - 1 { end } else { end + 1 };
        }
    }
}

#[derive(Default)]
struct Pane {
    id: usize,
    left: usize,
    top: usize,
    visible: bool,
    crop: Option<(usize, usize, usize, usize)>,
    back: usize,
    width: usize,
    rows: Vec<Vec<u64>>,
    limit: usize,
    past: Vec<Vec<u64>>,
    stream: Vec<(u8, usize)>,
    offset: usize,
    failed: bool,
    x: usize,
    y: usize,
    last: Option<usize>,
}
impl Pane {
    fn position(&mut self, x: usize, y: usize) {
        self.x = x.min(self.width - 1);
        self.y = y.min(self.rows.len() - 1);
        self.last = self.x.checked_sub(1);
    }
    fn scroll(&mut self, t: usize, b: usize, n: usize) {
        for _ in 0..n {
            self.past.push(self.rows.remove(t));
            if self.past.len() > self.limit {
                self.past.remove(0);
            }
            self.rows.insert(b - 1, vec![0; self.width]);
        }
    }
    fn write(&mut self, a: &[usize]) {
        let bytes: Vec<u8> = a[3..].iter().map(|&v| v as u8).collect();
        match std::str::from_utf8(&bytes) {
            Err(e) => println!("E {} {}", self.id, e.valid_up_to()),
            Ok(text) => {
                for c in text.chars() {
                    match c {
                        '\0' => (),
                        '\r' => self.position(0, self.y),
                        '\t' => self.position((self.x / 4 + 1) * 4, self.y),
                        '\n' => {
                            let h = self.rows.len();
                            if self.y == h - 1 {
                                self.scroll(0, h, 1);
                            } else {
                                self.y += 1;
                            }
                            self.last = self.x.checked_sub(1);
                        }
                        _ => write_cell(
                            &mut self.rows[self.y],
                            self.width,
                            &mut self.x,
                            &mut self.last,
                            c as usize,
                            a[2],
                        ),
                    }
                }
            }
        }
    }
    fn dump(&self) {
        print!("C {} {}", self.x, self.y);
        for cell in self.rows.iter().flatten() {
            print!(" {cell}");
        }
        print!("\nH {}", self.past.len());
        for cell in self.past.iter().flatten() {
            print!(" {cell}");
        }
        println!();
    }
}
fn replay(log: &[Vec<usize>]) {
    let (mut w, mut h) = (1, 1);
    let mut clip = (80, 24, 1, 1);
    let mut old = vec![0];
    let mut frame = None;
    let mut panes: Vec<Pane> = vec![];
    for a in log {
        match a[0] {
            10 => {
                frame = None;
                panes.clear();
                w = a[1];
                h = a[2];
                clip = (80, 24, w, h);
                old = vec![0; w * h];
            }
            18 => clip = (a[1], a[2], a[3], a[4]),
            24 => {
                let grid = compose(&panes, w, h, clip);
                let msg = runs(&grid, &old, w, false);
                if msg.len() > a[2] {
                    packet(&msg, a[1], a[2]);
                } else {
                    print!("F\n{msg}.\n");
                    old = grid;
                }
            }
            23 => {
                let grid = compose(&panes, w, h, clip);
                let msg = runs(&grid, &old, w, false);
                packet(&msg, a[1], a[2]);
            }
            30 => frame = Some(0usize),
            22 => {
                if let Some(n) = &mut frame {
                    *n += 1;
                    let mut ordered: Vec<_> = panes.iter().collect();
                    ordered.sort_by_key(|p| p.id);
                    for p in ordered {
                        println!("K {} {} {} {}", n, p.id, p.x, p.y);
                    }
                }
                let grid = compose(&panes, w, h, clip);
                print!("F\n{}.\n", runs(&grid, &old, w, a[1] != 0));
                old = grid;
            }
            21 => {
                let grid = compose(&panes, w, h, clip);
                print!("M");
                for (i, &c) in grid.iter().enumerate() {
                    if c != old[i] {
                        print!(" {i} {c}");
                    }
                }
                println!();
                old = grid;
            }
            19 => {
                let grid = compose(&panes, w, h, clip);
                print!("G");
                for cell in grid {
                    print!(" {cell}");
                }
                println!();
            }
            11 => panes.push(Pane {
                id: a[1],
                left: a[2],
                top: a[3],
                visible: true,
                width: a[4],
                rows: vec![vec![0; a[4]]; a[5]],
                limit: a[6],
                ..Default::default()
            }),
            28 | 32 => {
                let at = panes.iter().position(|p| p.id == a[1]).unwrap();
                let pane = panes.remove(at);
                if a[0] == 28 {
                    panes.insert(a[2], pane);
                }
            }
            12..=17 | 20 | 25..=27 | 29 | 31 => {
                let p = panes.iter_mut().find(|p| p.id == a[1]).unwrap();
                match a[0] {
                    12 => p.position(a[2], a[3]),
                    13 => p.write(a),
                    14 => p.scroll(a[2], a[3], a[4]),
                    29 => p.back = a[2].min(p.past.len()),
                    31 => p.crop = Some((a[2], a[3], a[4], a[5])),
                    26 => p.feed(a),
                    27 => {
                        if !p.failed && !p.stream.is_empty() {
                            println!("E {} {}", p.id, p.offset);
                        }
                        p.failed = false;
                        p.stream.clear();
                        p.offset = 0;
                    }
                    25 => {
                        for x in p.x..p.width.min(p.x + a[2]) {
                            remove(&mut p.rows[p.y], x);
                        }
                    }
                    20 => p.resize(a[2], a[3]),
                    16 => p.visible = a[2] != 0,
                    17 => {
                        p.left = a[2];
                        p.top = a[3];
                    }
                    _ => p.dump(),
                }
            }
            _ => (),
        }
    }
}
fn compose(
    panes: &[Pane],
    w: usize,
    h: usize,
    (left, top, cw, ch): (usize, usize, usize, usize),
) -> Vec<u64> {
    let raw: Vec<_> = (0..w * h)
        .map(|i| {
            let x = i % w + 80;
            let y = i / w + 24;
            if !(left..left + cw).contains(&x) || !(top..top + ch).contains(&y) {
                return 0;
            }
            panes
                .iter()
                .rev()
                .find_map(|p| {
                    if !p.visible {
                        return None;
                    }
                    let col = x.checked_sub(p.left)?;
                    let line = y.checked_sub(p.top)?;
                    if let Some((x, y, w, h)) = p.crop {
                        if !(x..x + w).contains(&col) || !(y..y + h).contains(&line) {
                            return None;
                        }
                    }
                    if line >= p.rows.len() {
                        return None;
                    }
                    let mut view = p.past.iter().rev().take(p.back).collect::<Vec<_>>();
                    view.reverse();
                    view.extend(&p.rows);
                    Some(*view[line].get(col)? + ((p.id as u64) << 56))
                })
                .unwrap_or(0)
        })
        .collect();
    raw.iter()
        .enumerate()
        .map(|(i, &cell)| {
            let owner = (cell >> 56) << 56;
            let same = |j: usize| raw[j] >> 56 == cell >> 56;
            if cell & HEAD != 0 && (i % w == w - 1 || !same(i + 1)) {
                return owner;
            }
            if cell & TAIL != 0 && (i % w == 0 || !same(i - 1)) {
                return owner;
            }
            cell
        })
        .collect()
}
impl Pane {
    fn resize(&mut self, w: usize, h: usize) {
        self.rows.resize(h, vec![0; w]);
        for row in self.rows.iter_mut().chain(&mut self.past) {
            row.resize(w, 0);
            if row[w - 1] & HEAD != 0 {
                row[w - 1] = 0;
            }
        }
        self.width = w;
        self.position(self.x, self.y);
    }
}
fn runs(grid: &[u64], old: &[u64], w: usize, reverse: bool) -> String {
    let mut records = vec![];
    for (y, row) in grid.chunks(w).enumerate() {
        let mut changes = (0..w).filter(|&x| row[x] != old[y * w + x]).peekable();
        while let Some(start) = changes.next() {
            let mut end = start + 1;
            while changes.peek() == Some(&end) {
                changes.next();
                end += 1;
            }
            let mut line = format!("R {y} {start} {end}");
            for v in &row[start..end] {
                line += &format!(" {v}");
            }
            records.push(line + "\n");
        }
    }
    if reverse {
        records.reverse();
    }
    records.concat()
}
fn packet(msg: &str, limit: usize, stop: usize) {
    let n = stop.min(msg.len());
    let accepted = &msg[..n];
    let failed = n < msg.len();
    let calls: usize = accepted
        .split_inclusive('\n')
        .map(|r| r.len().div_ceil(limit))
        .sum();
    print!(
        "W {} {}",
        calls + usize::from(failed),
        if failed { format!("!{n}") } else { "ok".into() }
    );
    for byte in accepted.bytes() {
        print!(" {byte}");
    }
    println!();
}

fn parse(line: &str) -> Vec<usize> {
    let (head, rest) = line.split_once('"').unwrap_or((line, ""));
    let mut words: Vec<usize> = head
        .split_whitespace()
        .map(|v| v.parse().unwrap())
        .collect();
    let mut bytes = rest.bytes();
    while let Some(b) = bytes.next() {
        let value = match b {
            b'"' => break,
            b'\\' => match bytes.next().unwrap() {
                b'n' => 10,
                b't' => 9,
                b'r' => 13,
                b'x' => {
                    let digits = bytes.by_ref().take(2).map(char::from).collect::<String>();
                    u8::from_str_radix(&digits, 16).unwrap()
                }
                c => c,
            },
            c => c,
        };
        words.push(value as usize);
    }
    words
}

impl Pane {
    fn feed(&mut self, a: &[usize]) {
        if self.failed {
            return;
        }
        for &byte in &a[3..] {
            self.stream.push((byte as u8, a[2]));
            let raw: Vec<_> = self.stream.iter().map(|e| e.0).collect();
            match std::str::from_utf8(&raw) {
                Ok(_) => {
                    let mut cmd = vec![13, self.id, self.stream[0].1];
                    cmd.extend(raw.iter().map(|&v| v as usize));
                    self.write(&cmd);
                    self.offset += raw.len();
                    self.stream.clear();
                }
                Err(err) if err.error_len().is_none() => (),
                Err(_) => {
                    println!("E {} {}", self.id, self.offset);
                    self.failed = true;
                    break;
                }
            }
        }
    }
}
