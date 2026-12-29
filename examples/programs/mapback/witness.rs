#![allow(dead_code)]
#[path = "input.vva"] mod input;
#[path = "error.vva"] mod error;
use error::{fail, Fault};
use input::Reader;
use std::io::{self, Read};

fn request(data: &[u8]) -> Result<String, Fault> {
    let mut r = Reader { data, at: 1 };
    match data.first() {
        Some(b'I') => input::describe(&mut r),
        Some(b'N') => {
            let text = r.text(64)?;
            r.number(text.len())?;
            r.end()?;
            let mut i = 0;
            let n = number(text.as_bytes(), &mut i)?;
            if i != text.len() { return Err(fail("extra", i)); }
            Ok(format!("number {n}\n"))
        }
        Some(b'S') => {
            let b = r.bundle()?;
            r.end()?;
            let rows = scan(&b)?;
            let mut out = format!("segments {}\n", rows.len());
            for (line, at, fields) in rows {
                out += &format!("{line} {at}");
                for v in fields { out += &format!(" {v}"); }
                out += "\n";
            }
            Ok(out)
        }
        Some(b'D') => {
            let b = r.bundle()?;
            r.end()?;
            let rows = decode(&b)?;
            let mut out = format!("absolute {}\n", rows.len());
            for (line, at, fields) in rows {
                out += &format!("{at} {line}");
                for v in fields { out += &format!(" {v}"); }
                out += "\n";
            }
            Ok(out)
        }
        Some(b'F') => {
            let id = r.id()?;
            let b = r.bundle()?;
            let rows = decode(&b)?;
            let frames = r.frames()?;
            r.end()?;
            let mut text = format!("trace {id}\n");
            let half = frames.len() / 2;
            let (a, z) = std::thread::scope(|scope| {
                let worker = scope.spawn(|| lookup(&b, &rows, &frames[..half], 0));
                let here = lookup(&b, &rows, &frames[half..], half);
                (worker.join().unwrap(), here)
            });
            text += &a;
            text += &z;
            Ok(text)
        }
        Some(b'R') => reverse(&mut r),
        Some(b'Q') | Some(b'q') => measure(&mut r, data[0] == b'q'),
        _ => Err(fail("command", 0)),
    }
}

fn main() {
    let mut batch = Vec::new();
    io::stdin().read_to_end(&mut batch).unwrap();
    for data in batch.split_inclusive(|&c| c == b'\n') {
        match request(data.strip_suffix(b"\n").unwrap_or(data)) {
            Ok(reply) => print!("{reply}"),
            Err(e) => println!("error {} {}", e.kind, e.at),
        }
        println!(".");
    }
}

fn number(s: &[u8], i: &mut usize) -> Result<i64, Fault> {
    let alphabet = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let start = *i;
    let mut x = 0i64;
    for shift in (0..=20).step_by(5) {
        let c = s.get(*i).ok_or_else(|| fail("unfinished", *i))?;
        let d = alphabet.iter().position(|a| a == c).ok_or_else(|| fail("digit", *i))?;
        x |= ((d & 31) as i64) << shift;
        if x >> 1 > 1000000 || (shift == 20 && d >= 32) { return Err(fail("range", *i)); }
        if d == 0 && *i > start { return Err(fail("long", *i)); }
        *i += 1;
        if d < 32 {
            if x == 1 { return Err(fail("negative-zero", start)); }
            return Ok(if x & 1 == 0 { x >> 1 } else { -(x >> 1) });
        }
    }
    unreachable!()
}

type Raw = (usize, usize, Vec<i64>);
fn scan(b: &input::Bundle) -> Result<Vec<Raw>, Fault> {
    let mut rows = vec![];
    let mut offset = 0;
    let mut lines = 0;
    for (line, text) in b.mappings.split(';').enumerate() {
        if line >= b.lengths.len() { return Err(fail("lines", offset - 1)); }
        lines += 1;
        if !text.is_empty() {
            for segment in text.split(',') {
                if segment.is_empty() { return Err(fail("empty-segment", offset)); }
                let mut fields = vec![];
                let mut i = 0;
                while i < segment.len() {
                    fields.push(number(segment.as_bytes(), &mut i)
                        .map_err(|e| fail(&e.kind, offset + e.at))?);
                }
                if !matches!(fields.len(), 1 | 4 | 5) { return Err(fail("arity", offset)); }
                if rows.len() == 8192 { return Err(fail("segments", offset)); }
                rows.push((line, offset, fields));
                offset += segment.len() + 1;
            }
        } else { offset += 1; }
    }
    if lines != b.lengths.len() { return Err(fail("lines", b.mappings.len())); }
    Ok(rows)
}

fn decode(b: &input::Bundle) -> Result<Vec<Raw>, Fault> {
    let mut rows = scan(b)?;
    let mut last = None;
    let mut p = [0; 5];
    for (line, at, fields) in &mut rows {
        if last != Some(*line) { p[0] = 0; }
        let prev = p[0];
        for (field, state) in fields.iter_mut().zip(&mut p) {
            *state += *field;
            if !(0..=1000000).contains(state) { return Err(fail("position", *at)); }
            *field = *state;
        }
        if last == Some(*line) && p[0] <= prev { return Err(fail("order", *at)); }
        if p[0] as usize >= b.lengths[*line] { return Err(fail("column", *at)); }
        if fields.len() >= 4 && p[1] as usize >= b.sources.len() { return Err(fail("source", *at)); }
        if fields.len() == 5 && p[4] as usize >= b.names.len() { return Err(fail("name", *at)); }
        last = Some(*line);
    }
    Ok(rows)
}

fn label(b: &input::Bundle, fields: &[i64]) -> String {
    if fields.len() == 1 { return "unmapped".to_string(); }
    let mut out = format!("{} {} {} {}", fields[1], b.sources[fields[1] as usize], fields[2], fields[3]);
    if let Some(&name) = fields.get(4) { out += &format!(" {} {}", name, b.names[name as usize]); }
    out
}

fn lookup(b: &input::Bundle, rows: &[Raw], frames: &[input::Frame], base: usize) -> String {
    let mut out = String::new();
    for (i, f) in frames.iter().enumerate() {
        let result = if f.path != b.path { "unknown".to_string() }
        else if f.line >= b.lengths.len() || f.column >= b.lengths[f.line] { "outside".to_string() }
        else {
            rows.iter().filter(|(line, _, v)| *line == f.line && v[0] as usize <= f.column)
                .max_by_key(|(_, _, v)| v[0]).map_or_else(|| "unmapped".to_string(), |(_, _, v)| label(b, v))
        };
        out += &format!("{} {result}\n", base+i);
    }
    out
}

fn reverse(r: &mut Reader<'_>) -> Result<String, Fault> {
    let b = r.bundle()?;
    let rows = decode(&b)?;
    let mut out = String::new();
    for _ in 0..r.number(256)? {
        let key = [r.number(255)? as i64, r.number(1000000)? as i64, r.number(1000000)? as i64];
        let limit = r.number(1000000)?;
        let mut hits = vec![];
        for (i, (line, _, fields)) in rows.iter().enumerate() {
            if fields.get(1..4) != Some(&key) || fields[0] as usize >= limit { continue; }
            let end = rows.get(i+1).filter(|(n, _, _)| n == line)
                .map_or(b.lengths[*line], |(_, _, next)| next[0] as usize).min(limit);
            let mut span = format!("{} {} {end}", line, fields[0]);
            if let Some(&n) = fields.get(4) { span += &format!(" {} {}", n, b.names[n as usize]); }
            hits.push(span);
        }
        out += &format!("ranges {}\n", hits.len());
        for s in hits { out += &format!("{s}\n"); }
    }
    r.end()?;
    Ok(out)
}

type Key = [i64; 3];
#[derive(Clone)]
struct Prepared {
    bundle: input::Bundle,
    rows: Vec<Raw>,
    lines: Vec<Vec<usize>>,
    original: Vec<(Key, usize)>,
}

fn boundary(n: usize, mut before: impl FnMut(usize) -> bool, visits: &mut usize) -> usize {
    let (mut a, mut b) = (0, n);
    while a < b {
        *visits += 1;
        let mid = (a+b)/2;
        if before(mid) { a = mid + 1; } else { b = mid; }
    }
    a
}

fn measure(r: &mut Reader<'_>, timed: bool) -> Result<String, Fault> {
    let mode = r.number(2)?;
    let at = r.at;
    let b = r.bundle()?;
    let bytes = r.at - at;
    let rows = decode(&b)?;
    let frames = r.frames()?;
    let mut requests = Vec::new();
    for _ in 0..r.number(256)? {
        requests.push(([r.number(255)? as i64, r.number(1000000)? as i64, r.number(1000000)? as i64],
                       r.number(1000000)?));
    }
    r.end()?;
    let mut lines = vec![vec![]; b.lengths.len()];
    let mut original = vec![];
    for (i, (line, _, v)) in rows.iter().enumerate() {
        lines[*line].push(i);
        if v.len() >= 4 { original.push(([v[1], v[2], v[3]], i)); }
    }
    original.sort_by_key(|x| x.0);
    let digits = b.mappings.bytes().filter(|&c| c != b',' && c != b';').count();
    let source = Prepared { bundle: b, rows, lines, original };
    let start = std::time::Instant::now();
    let copy = (mode == 2).then(|| source.clone());
    let map = copy.as_ref().unwrap_or(&source);
    let mut visits = 0;
    let mut hits = vec![];
    for (i, frame) in frames.iter().enumerate() {
        if mode != 0 && i > 0 {
            let prev = &frames[i-1];
            if prev.path == frame.path && prev.line == frame.line && prev.column == frame.column {
                if let Some(&(k, offset, _)) = hits.last() {
                    if k == i-1 { hits.push((i, offset, 0)); }
                }
                continue;
            }
        }
        if frame.path != map.bundle.path || frame.line >= map.lines.len() ||
            frame.column >= map.bundle.lengths[frame.line] { continue; }
        let best = if mode == 0 {
            visits += map.rows.len();
            map.rows.iter().filter(|(l, _, v)| *l == frame.line && v[0] as usize <= frame.column)
                .max_by_key(|x| x.2[0])
        } else {
            let ids = &map.lines[frame.line];
            let k = boundary(ids.len(), |j| map.rows[ids[j]].2[0] as usize <= frame.column, &mut visits);
            k.checked_sub(1).map(|j| &map.rows[ids[j]])
        };
        if let Some((_, offset, v)) = best {
            if v.len() > 1 { hits.push((i, *offset, 0)); }
        }
    }
    for (j, &(key, limit)) in requests.iter().enumerate() {
        let mut record = |i: usize| {
            let (line, offset, fields) = &map.rows[i];
            if fields[0] as usize >= limit { return; }
            let end = map.rows.get(i+1).filter(|x| x.0 == *line)
                .map_or(map.bundle.lengths[*line], |x| x.2[0] as usize).min(limit);
            hits.push((frames.len()+j, *offset, end));
        };
        if mode == 0 {
            for (i, (_, _, v)) in map.rows.iter().enumerate() {
                visits += 1;
                if v.get(1..4) == Some(&key) { record(i); }
            }
        } else {
            let sorted = &map.original;
            let first = boundary(sorted.len(), |k| sorted[k].0 < key, &mut visits);
            for &(p, index) in &sorted[first..] {
                visits += 1;
                if p != key { break; }
                record(index);
            }
        }
    }
    drop(copy);
    let elapsed = start.elapsed().as_nanos();
    let mut out = if timed { format!("{elapsed} ") } else { String::new() };
    let copied = if mode == 2 { bytes } else { 0 };
    out += &format!("work {digits} {visits} {} {bytes} {copied}\n", hits.len());
    for (request, offset, end) in hits { out += &format!("{request} {offset} {end}\n"); }
    Ok(out)
}
