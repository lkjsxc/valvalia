mod schedule;
// Independent, optional comparison program. Read the same requests over stdin.
use std::fmt::Write;
use std::io::{self, Read};

type Answer<T> = Result<T, String>;

struct Row<'a> {
    fields: std::str::SplitAsciiWhitespace<'a>,
    line: usize,
    column: usize,
}

impl<'a> Row<'a> {
    fn new(line: usize, text: &'a str) -> Self {
        Self { fields: text.split_ascii_whitespace(), line, column: 0 }
    }

    fn fail(&self, reason: &str) -> String {
        format!("error {} {} {reason}\n", self.line, self.column)
    }

    fn take(&mut self) -> Answer<&'a str> {
        self.column += 1;
        self.fields.next().ok_or_else(|| self.fail("missing"))
    }

    fn number(&mut self) -> Answer<u32> {
        let n = self.take()?;
        if !n.as_bytes().iter().all(u8::is_ascii_digit) {
            return Err(self.fail("number"));
        }
        n.parse::<u32>().map_err(|_| self.fail("overflow"))
    }

    fn label(&mut self) -> Answer<String> {
        let s = self.take()?;
        if s.len() > 64 || !s.bytes().all(|b| b.is_ascii_alphanumeric() || b"._-".contains(&b)) {
            return Err(self.fail("name"));
        }
        Ok(s.to_owned())
    }

    fn finish(&mut self) -> Answer<()> {
        self.column += 1;
        if self.fields.next().is_some() { Err(self.fail("extra")) } else { Ok(()) }
    }
}

enum Event {
    Map(usize, Vec<(u32, Option<(u32, String)>)>),
    Hit(usize, u32, u32, Vec<u32>),
}

fn request(text: &str) -> Answer<String> {
    if let Some((mode @ ("track" | "replay" | "private" | "shared"), rest)) = text.split_once('\n') {
        return schedule::replay(rest, mode);
    }
    if let Some(rest) = text.strip_prefix("diff\n") { return changes(rest); }
    let mut lines = text.lines();
    let mode = lines.next().unwrap_or_default();
    let mut h = Row::new(1, lines.next().unwrap_or_default());
    if h.take()? != "run" { return Err(h.fail("run")); }
    let mut out = format!("run {}\n", h.label()?);
    h.finish()?;
    let mut threads = std::collections::HashSet::new();
    let mut events = Vec::new();
    let mut seq = 0;
    for (i, line) in lines.enumerate() {
        let mut r = Row::new(i + 2, line);
        match r.take()? {
            "thread" => {
                let id = r.number()?;
                if !threads.insert(id) { return Err(r.fail("duplicate")); }
                writeln!(out, "thread {id} {}", r.label()?).unwrap();
            }
            "map" => {
                let mut edits = Vec::new();
                loop {
                    let op = r.take()?;
                    match op {
                        "+" => edits.push((r.number()?, Some((r.number()?, r.label()?)))),
                        "-" => edits.push((r.number()?, None)),
                        _ => return Err(r.fail("edit")),
                    }
                    if r.fields.clone().next().is_none() { break; }
                }
                events.push(Event::Map(r.line, edits));
            }
            "sample" => {
                if seq == 65536 { return Err(r.fail("samples")); }
                let id = r.number()?;
                if !threads.contains(&id) { return Err(r.fail("thread")); }
                let weight = r.number()?;
                if weight == 0 { return Err(r.fail("weight")); }
                let n = r.number()?;
                if !(1..=256).contains(&n) { return Err(r.fail("depth")); }
                let stack = (0..n).map(|_| r.number()).collect::<Answer<Vec<_>>>()?;
                events.push(Event::Hit(seq, id, weight, stack));
                seq += 1;
            }
            _ => return Err(r.fail("command")),
        }
        r.finish()?;
    }
    if mode != "read" { return analyze(mode, events); }
    for event in events {
        match event {
            Event::Map(_, edits) => {
                out.push_str("map");
                for (lo, load) in edits {
                    match load {
                        None => write!(out, " - {lo}").unwrap(),
                        Some((hi, name)) => write!(out, " + {lo} {hi} {name}").unwrap(),
                    }
                }
            }
            Event::Hit(seq, id, weight, stack) => {
                write!(out, "sample {seq} {id} {weight}").unwrap();
                for ip in stack { write!(out, " {ip}").unwrap(); }
            }
        }
        out.push('\n');
    }
    Ok(out)
}

fn main() {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input).unwrap();
    for part in input.split("\n%%\n") {
        let start = std::time::Instant::now();
        let reply = request(part).unwrap_or_else(|e| e);
        let elapsed = start.elapsed();
        if std::env::var_os("TRACE_TIMING").is_some() { eprintln!("{}", elapsed.as_nanos()); }
        print!("{reply}%%\n");
    }
}

type Symbols = std::collections::BTreeMap<u32, (u32, String)>;

fn change(old: &Symbols, edits: Vec<(u32, Option<(u32, String)>)>) -> Answer<Symbols> {
    let mut draft = old.clone();
    for (lo, load) in edits {
        if let Some((hi, name)) = load {
            if hi <= lo { return Err("range".into()); }
            if draft.iter().any(|(&a, (b, _))| lo < *b && a < hi) {
                return Err("overlap".into());
            }
            draft.insert(lo, (hi, name));
        } else if draft.remove(&lo).is_none() {
            return Err("unload".into());
        }
    }
    Ok(draft)
}

fn symbol(table: &Symbols, pc: u32) -> String {
    match table.range(..=pc).next_back() {
        Some((_, (end, name))) if pc < *end => name.clone(),
        _ => format!("@{pc}"),
    }
}

fn analyze(mode: &str, events: Vec<Event>) -> Answer<String> {
    let mut out = String::new();
    let mut window = None;
    if mode.starts_with("select ") {
        let mut row = Row::new(0, mode);
        row.take()?;
        let t = row.take()?;
        let id = if t == "*" { None } else { Some(t.parse::<u32>().map_err(|_| row.fail("thread"))?) };
        let first = row.number()? as usize;
        let end = row.number()? as usize;
        if first > end { return Err(row.fail("window")); }
        row.finish()?;
        window = Some((id, first..end));
    }
    let mut paths = std::collections::BTreeMap::<String, u64>::new();
    let mut heat = Heat::default();
    let mut table = Symbols::new();
    let mut version = 0;
    for event in events {
        match event {
            Event::Map(line, edits) => {
                match change(&table, edits) {
                    Ok(next) => {
                        table = next;
                        version += 1;
                    }
                    Err(msg) if mode != "maps" => return Err(format!("error {line} 1 {msg}\n")),
                    Err(msg) => writeln!(out, "error {line} 1 {msg}").unwrap(),
                }
                if mode != "maps" { continue; }
                write!(out, "version {version}").unwrap();
                for (lo, (hi, name)) in &table { write!(out, " {lo}..{hi}={name}").unwrap(); }
                out.push('\n');
            }
            Event::Hit(seq, id, weight, stack) => {
                if mode != "maps" {
                    let names: Vec<_> = stack.iter().map(|&pc| symbol(&table, pc)).collect();
                    if mode == "hot" { heat.hit(&names, u64::from(weight)); continue; }
                    if let Some((thread, range)) = &window {
                        if !range.contains(&seq) || thread.is_some_and(|t| t != id) { continue; }
                    }
                    if mode == "folded" || window.is_some() {
                        *paths.entry(names.join(";")).or_default() += u64::from(weight);
                        continue;
                    }
                    writeln!(out, "frame {seq} {version} {id} {weight} {}", names.join(" ")).unwrap();
                    continue;
                }
                for pc in stack { writeln!(out, "at {pc} {}", symbol(&table, pc)).unwrap(); }
            }
        }
    }
    if mode == "hot" { return Ok(heat.report()); }
    for (name, n) in paths { writeln!(out, "{name} {n}").unwrap(); }
    Ok(out)
}

#[derive(Default)]
struct Heat {
    count: usize,
    weight: u64,
    functions: std::collections::BTreeMap<String, (u64, u64)>,
    edges: std::collections::BTreeMap<(String, String), (usize, u64)>,
}

impl Heat {
    fn hit(&mut self, names: &[String], w: u64) {
        self.count += 1;
        self.weight += w;
        for (index, name) in names.iter().enumerate() {
            let costs = self.functions.entry(name.clone()).or_default();
            if index + 1 == names.len() { costs.0 += w; }
            if !names[..index].contains(name) { costs.1 += w; }
        }
        for pair in names.windows(2) {
            let edge = self.edges.entry((pair[0].clone(), pair[1].clone())).or_default();
            edge.0 += 1;
            edge.1 += w;
        }
    }

    fn report(self) -> String {
        let mut out = format!("total {} {}\n", self.count, self.weight);
        let mut costs: Vec<_> = self.functions.into_iter().collect();
        costs.sort_by_key(|(_, (own, _))| std::cmp::Reverse(*own));
        for (name, (own, incl)) in costs {
            writeln!(out, "hot {name} {own} {incl}").unwrap();
        }
        for ((a, b), (n, w)) in self.edges {
            writeln!(out, "edge {a} {b} {n} {w}").unwrap();
        }
        out
    }
}

fn changes(body: &str) -> Answer<String> {
    let (a, b) = body.split_once("\n---\n").ok_or("error 0 1 pair\n")?;
    let mut union = std::collections::BTreeMap::<String, [i64; 2]>::new();
    for (i, text) in [a, b].iter().enumerate() {
        for line in request(&format!("folded\n{text}"))?.lines() {
            let (path, n) = line.split_once(' ').unwrap();
            union.entry(path.into()).or_default()[i] = n.parse().unwrap();
        }
    }
    let mut rows: Vec<_> = union.into_iter().collect();
    rows.sort_by_key(|(_, [x, y])| x - y);
    let mut out = String::new();
    for (p, [x, y]) in rows { writeln!(out, "{p} {x} {y} {:+}", y - x).unwrap(); }
    Ok(out)
}
