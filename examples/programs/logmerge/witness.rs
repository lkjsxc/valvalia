use std::io::{self, BufRead, Write};

struct Row {
    tick: u32,
    job: usize,
    id: usize,
    bytes: Vec<u8>,
}

fn decimal(b: &[u8]) -> Result<u32, &'static str> {
    if !b.iter().all(u8::is_ascii_digit) {
        return Err("time");
    }
    std::str::from_utf8(b).unwrap().parse().map_err(|_| "time")
}

fn header(line: &[u8]) -> Result<u32, &'static str> {
    if line.len() > 4096 {
        return Err("long");
    }
    let mut parts = line
        .strip_suffix(b"\n")
        .ok_or("fragment")?
        .splitn(3, |c| *c == 32);
    let t = decimal(parts.next().unwrap())?;
    let level = parts.next().ok_or("fields")?;
    let text = parts.next().filter(|s| !s.is_empty()).ok_or("fields")?;
    if level.len() != 1 {
        return Err("fields");
    }
    if !matches!(level, b"I" | b"W" | b"E") {
        return Err("level");
    }
    if text.iter().any(|c| !(32..=126).contains(c)) {
        return Err("text");
    }
    Ok(t)
}

fn emit(row: &Row) {
    let mut out = io::stdout().lock();
    write!(out, "{} {} {} ", row.tick, row.job, row.id).unwrap();
    for b in &row.bytes {
        write!(out, "{b:02x}").unwrap()
    }
    writeln!(out).unwrap();
}

fn raw(lines: Vec<Vec<u8>>) {
    let mut offset = 0;
    let mut rows = Vec::new();
    for (id, bytes) in lines.into_iter().enumerate() {
        let len = bytes.len();
        match if offset + len > 65536 {
            Err("total")
        } else {
            header(&bytes)
        } {
            Ok(tick) => rows.push(Row {
                tick,
                job: 0,
                id,
                bytes,
            }),
            Err(reason) => {
                println!("error 0 {offset} {reason}");
                return;
            }
        }
        offset += len;
    }
    for row in &rows {
        emit(row)
    }
    println!("done");
}

fn main() {
    let mut input = io::stdin().lock();
    loop {
        let mut line = String::new();
        if input.read_line(&mut line).unwrap() == 0 {
            break;
        }
        let parts: Vec<_> = line.split_whitespace().collect();
        let n: usize = parts[1].parse().unwrap();
        let mut lines = Vec::new();
        for _ in 0..n {
            let mut bytes = vec![];
            if input.read_until(b'\n', &mut bytes).unwrap() == 0 {
                println!("script short");
                return;
            }
            lines.push(bytes);
        }
        raw(lines);
    }
}
