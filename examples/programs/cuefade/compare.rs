// Standalone Rust comparison. Inputs and IDs stay local to each request.
use std::fmt::Write;
use std::io::{self, Read};

type Answer<T> = Result<T, String>;
struct Cue<'a> {
    owner: usize,
    name: &'a str,
    levels: Vec<(usize, usize)>,
}
#[derive(Copy, Clone)]
enum Step {
    Go(usize, usize),
}
struct Sheet<'a> {
    mode: &'a str,
    width: usize,
    end: usize,
    desks: Vec<(&'a str, usize)>,
    cues: Vec<Cue<'a>>,
    log: Vec<(usize, Step)>,
}

fn read(s: &str) -> Answer<Sheet<'_>> {
    let mut sheet = Sheet {
        mode: "", width: 0, end: 0, desks: vec![], cues: vec![], log: vec![],
    };
    let mut line = 0;
    for row in s.lines() {
        line += 1;
        let a: Vec<_> = row.split_ascii_whitespace().collect();
        let err = |pos, tag: &str| format!("error {line} {pos} {tag}\n");
        let exact = |n: usize| {
            if a.len() < n { Err(err(a.len()+1, "missing")) }
            else if a.len() > n { Err(err(n+1, "extra")) }
            else { Ok(()) }
        };
        let num = |k: usize, min, max, why: &str| {
            a[k].parse::<usize>().ok().filter(|x| !a[k].starts_with('+') && (min..=max).contains(x))
                .ok_or_else(|| err(k+1, why))
        };
        let label = |k: usize| {
            if a[k].len() <= 16 && a[k].bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_') {
                Ok(a[k])
            } else { Err(err(k+1, "name")) }
        };
        if a.is_empty() { return Err(err(1, "missing")); }
        if a.len() > 35 { return Err(err(36, "extra")); }
        if line == 1 {
            exact(3)?;
            sheet.mode = a[0];
            if !matches!(a[0], "decode") { return Err(err(1, "mode")); }
            sheet.width = num(1, 1, 16, "channels")?;
            sheet.end = num(2, 0, 4095, "last")?;
            if sheet.width * (sheet.end + 1) > 8192 { return Err(err(3, "frames")); }
        } else if a[0] == "track" {
            if !sheet.cues.is_empty() || !sheet.log.is_empty() { return Err(err(1, "section")); }
            exact(3)?;
            if sheet.desks.len() == 8 { return Err(err(1, "tracks")); }
            let name = label(1)?;
            if sheet.desks.iter().any(|d| d.0 == name) { return Err(err(2, "duplicate")); }
            sheet.desks.push((name, num(2, 0, 1_000_000, "duration")?));
        } else if a[0] == "cue" {
            if !sheet.log.is_empty() { return Err(err(1, "section")); }
            if sheet.cues.len() == 128 { return Err(err(1, "cues")); }
            if a.len() < 5 || a.len() % 2 == 0 { return Err(err(a.len()+1, "missing")); }
            let mut levels = vec![];
            for i in (3..a.len()).step_by(2) {
                let ch = num(i, 1, sheet.width, "channel")? - 1;
                if levels.iter().any(|&(x,_)| x == ch) { return Err(err(i+1, "duplicate")); }
                levels.push((ch, num(i+1, 0, 255, "level")?));
            }
            let owner = sheet.desks.iter().position(|d| d.0 == a[1]).ok_or(err(2, "track"))?;
            let name = label(2)?;
            if sheet.cues.iter().any(|c| c.name == name) { return Err(err(3, "duplicate")); }
            sheet.cues.push(Cue { owner, name, levels });
        } else {
            if sheet.log.len() == 512 { return Err(err(1, "events")); }
            if a.len() < 2 { return Err(err(2, "missing")); }
            let t = num(1, 0, sheet.end, "tick")?;
            if sheet.log.last().is_some_and(|x| x.0 > t) { return Err(err(2, "order")); }
            let op = match a[0] {
                "go" => {
                    if a.len() != 3 { exact(4)?; }
                    let id = sheet.cues.iter().position(|c| c.name == a[2]).ok_or(err(3, "cue"))?;
                    let d = if a.len() == 3 { sheet.desks[sheet.cues[id].owner].1 }
                            else { num(3, 0, 1_000_000, "duration")? };
                    Step::Go(id, d)
                }
                _ => return Err(err(1, "command")),
            };
            sheet.log.push((t, op));
        }
    }
    if line == 0 { return Err("error 1 1 missing\n".into()); }
    let n = line + 1;
    if sheet.desks.is_empty() { return Err(format!("error {n} 1 track\n")); }
    if sheet.cues.is_empty() { return Err(format!("error {n} 1 cue\n")); }
    Ok(sheet)
}

fn render(s: &Sheet) -> String {
    let mut b = format!("show {} {}\n", s.width, s.end);
    for (name, ticks) in &s.desks { writeln!(b, "track {name} {ticks}").unwrap(); }
    for c in &s.cues {
        write!(b, "cue {} {}", s.desks[c.owner].0, c.name).unwrap();
        for &(ch, value) in &c.levels { write!(b, " {} {value}", ch+1).unwrap(); }
        b.push('\n');
    }
    for &(t, op) in &s.log {
        match op {
            Step::Go(i, d) => writeln!(b, "go {t} {} {d}", s.cues[i].name).unwrap(),
        }
    }
    b
}

fn main() {
    let mut batch = String::new();
    io::stdin().read_to_string(&mut batch).unwrap();
    for part in batch.split('%') {
        let result = match read(part.trim()) {
            Ok(sheet) => render(&sheet),
            Err(e) => e,
        };
        println!("{result}.");
    }
}
