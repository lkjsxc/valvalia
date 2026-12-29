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
        if matches!(parts[0], "sort" | "heap" | "trace" | "stats") {
            timeline(&mut input, &parts, n);
            continue;
        }
        let mut lines = Vec::new();
        for _ in 0..n {
            let mut bytes = vec![];
            if input.read_until(b'\n', &mut bytes).unwrap() == 0 {
                println!("script short");
                return;
            }
            lines.push(bytes);
        }
        if parts[0] == "log" {
            single(lines)
        } else {
            raw(lines)
        }
    }
}

#[derive(Default)]
struct Parser {
    offset: usize,
    pending: Vec<u8>,
    next: usize,
    ended: bool,
    mark: u32,
    open: Option<Row>,
}

fn decode(text: &[u8]) -> Option<Vec<u8>> {
    if text.len() % 2 != 0 {
        return None;
    }
    text.chunks(2)
        .map(|p| {
            let hi = (p[0] as char).to_digit(16)?;
            let lo = (p[1] as char).to_digit(16)?;
            Some((hi * 16 + lo) as u8)
        })
        .collect()
}

impl Parser {
    fn feed(
        &mut self,
        job: usize,
        chunk: Option<Vec<u8>>,
        rows: &mut Vec<Row>,
    ) -> Result<(), &'static str> {
        if self.ended {
            return Err("ended");
        }
        let Some(chunk) = chunk else {
            if !self.pending.is_empty() {
                return Err("fragment");
            }
            rows.extend(self.open.take());
            self.ended = true;
            return Ok(());
        };
        for byte in chunk {
            self.pending.push(byte);
            if self.offset + self.pending.len() > 65536 {
                return Err("total");
            }
            if self.pending.len() > 4096 {
                return Err("long");
            }
            if byte == 10 {
                let bytes = std::mem::take(&mut self.pending);
                if bytes.len() == 1 {
                    return Err("blank");
                }
                let len = bytes.len();
                if bytes.starts_with(b" ") {
                    let open = self.open.as_mut().ok_or("orphan")?;
                    if !bytes[..len - 1].iter().all(|c| (32..=126).contains(c)) {
                        return Err("text");
                    }
                    open.bytes.extend_from_slice(&bytes);
                    self.offset += len;
                    continue;
                }
                rows.extend(self.open.take());
                if bytes[0] == b'@' {
                    let mark = decimal(bytes[..len - 1].strip_prefix(b"@ ").ok_or("mark")?)
                        .map_err(|_| "mark")?;
                    if mark < self.mark {
                        return Err("decrease");
                    }
                    self.mark = mark;
                    self.offset += len;
                    continue;
                }
                let tick = header(&bytes)?;
                if tick < self.mark {
                    return Err("late");
                }
                self.open = Some(Row {
                    tick,
                    job,
                    id: self.next,
                    bytes,
                });
                self.next += 1;
                self.offset += len;
            }
        }
        Ok(())
    }
}

fn single(lines: Vec<Vec<u8>>) {
    let mut parser = Parser::default();
    let mut rows = vec![];
    for bytes in lines {
        let part = if bytes == b"!\n" {
            None
        } else {
            let Some(data) = decode(&bytes[1..bytes.len() - 1]) else {
                println!("script hex");
                return;
            };
            Some(data)
        };
        if let Err(reason) = parser.feed(0, part, &mut rows) {
            println!("error 0 {} {reason}", parser.offset);
            return;
        }
    }
    if !parser.ended {
        println!("script end");
        return;
    }
    for row in &rows {
        emit(row)
    }
    println!("done");
}

fn timeline(input: &mut impl BufRead, parts: &[&str], n: usize) {
    let limit = parts.get(3).unwrap_or(&"65536").parse::<usize>().unwrap();
    let jobs = parts[2].parse::<usize>().unwrap();
    let mut states: Vec<_> = (0..jobs).map(|_| Parser::default()).collect();
    let mut waiting = vec![];
    let mut failed = false;
    let mut peaks = [0usize; 5];
    for i in 0.. {
        let mut line = vec![];
        if i >= n {
            if failed || waiting.is_empty() || states.iter().any(|p| !p.ended) {
                break;
            }
            line = (vec!["-"; jobs].join(" ") + "\n").into_bytes();
        } else if input.read_until(10, &mut line).unwrap() == 0 {
            println!("script short");
            return;
        }
        if failed {
            continue;
        }
        let fields: Vec<_> = line[..line.len() - 1].split(|b| *b == 32).collect();
        if fields.len() != jobs {
            println!("script arity");
            failed = true;
            continue;
        }
        let mut actions = vec![];
        for part in fields {
            match part {
                b"-" => actions.push(None),
                b"!" => actions.push(Some(None)),
                [b'+', text @ ..] => {
                    if let Some(data) = decode(text) {
                        actions.push(Some(Some(data)))
                    } else {
                        println!("script hex");
                        failed = true;
                        break;
                    }
                }
                _ => {
                    println!("script command");
                    failed = true;
                    break;
                }
            }
        }
        if failed {
            continue;
        }
        peaks[4] = peaks[4].max(actions.iter().flatten().flatten().map(Vec::len).sum());
        let replies = std::thread::scope(|scope| {
            let threads: Vec<_> = states
                .iter_mut()
                .zip(actions)
                .enumerate()
                .map(|(job, (parser, action))| {
                    scope.spawn(move || {
                        let mut rows = vec![];
                        if let Some(chunk) = action {
                            parser.feed(job, chunk, &mut rows)?;
                        }
                        Ok::<_, &'static str>(rows)
                    })
                })
                .collect();
            threads
                .into_iter()
                .map(|h| h.join().unwrap())
                .collect::<Vec<_>>()
        });
        for (j, result) in replies.into_iter().enumerate() {
            match result {
                Ok(rows) => waiting.extend(rows),
                Err(e) => {
                    println!("error {j} {} {e}", states[j].offset);
                    failed = true;
                    break;
                }
            }
        }
        if failed {
            continue;
        }
        let low = states
            .iter()
            .filter(|p| !p.ended)
            .map(|p| u64::from(p.mark))
            .min()
            .unwrap_or(u64::MAX);
        waiting.sort_by_key(|r| (r.tick, r.job, r.id));
        if parts[0] == "stats" {
            peaks[0] = peaks[0].max(states.iter().map(|s| s.pending.len()).sum());
            peaks[1] = peaks[1].max(
                states
                    .iter()
                    .filter_map(|s| s.open.as_ref())
                    .map(|r| r.bytes.len())
                    .sum(),
            );
            peaks[2] = peaks[2].max(waiting.iter().map(|r| r.bytes.len()).sum());
            let offered = (0..jobs)
                .map(|j| {
                    waiting
                        .iter()
                        .filter(|r| r.job == j && u64::from(r.tick) < low)
                        .take(limit)
                        .map(|r| r.bytes.len())
                        .sum::<usize>()
                })
                .sum();
            peaks[3] = peaks[3].max(offered);
        }
        let count = waiting
            .iter()
            .take(limit)
            .take_while(|r| u64::from(r.tick) < low)
            .count();
        for row in waiting.drain(..count) {
            emit(&row)
        }
        if parts[0] == "trace" {
            for job in 0..jobs {
                print!("queue {job}");
                for r in waiting.iter().filter(|r| r.job == job) {
                    print!(" {}", r.id)
                }
                println!();
            }
        }
        println!("step {i} {count}");
    }
    if !failed {
        if states.iter().all(|s| s.ended) {
            assert!(waiting.is_empty());
            if parts[0] == "stats" {
                let [a, b, c, d, e] = peaks;
                println!("peaks {a} {b} {c} {d} {e}");
            }
            println!("done")
        } else {
            println!("script end")
        }
    }
}
