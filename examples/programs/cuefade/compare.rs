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
    Release(usize, usize),
    Set(usize, Option<usize>),
    Black(bool),
    Inspect(usize),
}
struct Sheet<'a> {
    mode: &'a str,
    width: usize,
    end: usize,
    desks: Vec<(&'a str, usize)>,
    cues: Vec<Cue<'a>>,
    log: Vec<(usize, Step)>,
    jumps: Vec<usize>,
    revision: String,
    late: Option<usize>,
    cut: usize, slots: usize, reverse: bool, retry: bool,
}

fn read(s: &str) -> Answer<Sheet<'_>> {
    let mut sheet = Sheet {
        mode: "", width: 0, end: 0, desks: vec![], cues: vec![], log: vec![], jumps: vec![], revision: String::new(), late: None, cut: 8, slots: 2, reverse: false, retry: false,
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
            sheet.mode = a[0];
            if matches!(a[0], "parallel" | "block" | "active" | "scan") {
                exact(7)?;
                sheet.cut = num(3, 1, 64, "cut")?;
                sheet.slots = num(4, 1, 4, "slots")?;
                sheet.reverse = num(5, 0, 1, "flag")? == 1;
                sheet.retry = num(6, 0, 1, "flag")? == 1;
                if sheet.retry && sheet.slots < 2 { return Err(err(5, "retry")); }
            } else {
                exact(3)?;
            }
            if !matches!(a[0], "play" | "trace" | "jump" | "edit" | "parallel" | "block" | "scan" | "active" | "decode") { return Err(err(1, "mode")); }
            sheet.width = num(1, 1, 16, "channels")?;
            sheet.end = num(2, 0, 4095, "last")?;
            if sheet.width * (sheet.end + 1) > 8192 { return Err(err(3, "frames")); }
        } else if !sheet.revision.is_empty() {
            return Err(err(1, "section"));
        } else if a[0] == "replace" {
            if !matches!(sheet.mode, "edit" | "block" | "parallel") { return Err(err(1, "mode")); }
            let revision = (|| -> Answer<String> {
                if a.len() < 5 || a.len() % 2 == 0 { return Err(err(a.len()+1, "missing")); }
                let mut changes = vec![];
                for i in (3..a.len()).step_by(2) {
                    let ch = num(i, 1, sheet.width, "channel")? - 1;
                    if changes.iter().any(|&(x,_)| x == ch) { return Err(err(i+1, "duplicate")); }
                    changes.push((ch, num(i+1, 0, 255, "level")?));
                }
                let id = sheet.cues.iter().position(|c| c.name == a[2]).ok_or(err(3, "cue"))?;
                if sheet.desks[sheet.cues[id].owner].0 != a[1] { return Err(err(2, "track")); }
                sheet.cues[id].levels = changes;
                let used = sheet.log.iter().find(|(_, op)| matches!(op, Step::Go(i, _) if *i == id));
                let window = sheet.mode != "edit";
                let step = if window { sheet.cut } else { 3 };
                Ok(match used {
                    Some((t,_)) => {
                        if window { sheet.late = Some(t/step*step); }
                        format!("edited {t} {}\n", t/step)
                    }
                    None => {
                        let n = if window { sheet.end/step+1 } else { (sheet.end+1)/3 };
                        format!("edited - {n}\n")
                    }
                })
            })();
            sheet.revision = revision.unwrap_or_else(|msg| msg.replacen("error", "rejected", 1));
        } else if a[0] == "seek" {
            if sheet.mode != "jump" { return Err(err(1, "mode")); }
            exact(2)?;
            if sheet.jumps.len() == 64 || (sheet.jumps.len()+1)*sheet.width > 512 { return Err(err(1, "requests")); }
            sheet.jumps.push(num(1, 0, sheet.end, "tick")?);
        } else if !sheet.jumps.is_empty() {
            return Err(err(1, "section"));
        } else if a[0] == "track" {
            if !sheet.cues.is_empty() || !sheet.log.is_empty() { return Err(err(1, "section")); }
            exact(3)?;
            if sheet.desks.len() == 8 { return Err(err(1, "tracks")); }
            let name = label(1)?;
            if sheet.desks.iter().any(|d| d.0 == name) { return Err(err(2, "duplicate")); }
            let d = match a[2] {
                "snap" => 0, "length" => name.len(), _ => num(2, 0, 1_000_000, "duration")?,
            };
            sheet.desks.push((name, d));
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
                "inspect" => {
                    if sheet.mode == "jump" { return Err(err(1, "mode")); }
                    exact(3)?;
                    Step::Inspect(num(2, 1, sheet.width, "channel")?-1)
                }
                "manual" => {
                    exact(4)?;
                    Step::Set(num(2, 1, sheet.width, "channel")?-1, Some(num(3, 0, 255, "level")?))
                }
                "clear" => {
                    exact(3)?;
                    Step::Set(num(2, 1, sheet.width, "channel")?-1, None)
                }
                "black" => {
                    exact(3)?;
                    Step::Black(num(2, 0, 1, "flag")? == 1)
                }
                "release" => {
                    exact(4)?;
                    let desk = sheet.desks.iter().position(|d| d.0 == a[2]).ok_or(err(3, "track"))?;
                    Step::Release(desk, num(3, 1, sheet.width, "channel")? - 1)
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
    if sheet.mode == "jump" && sheet.jumps.is_empty() { return Err(format!("error {n} 1 seek\n")); }
    if sheet.mode == "edit" && sheet.revision.is_empty() { return Err(format!("error {n} 1 replace\n")); }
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
            Step::Inspect(c) => writeln!(b, "inspect {t} {}", c+1).unwrap(),
            Step::Set(c, Some(n)) => writeln!(b, "manual {t} {} {n}", c+1).unwrap(),
            Step::Set(c, None) => writeln!(b, "clear {t} {}", c+1).unwrap(),
            Step::Black(on) => writeln!(b, "black {t} {}", on as usize).unwrap(),
            Step::Release(i, ch) => writeln!(b, "release {t} {} {}", s.desks[i].0, ch+1).unwrap(),
            Step::Go(i, d) => writeln!(b, "go {t} {} {d}", s.cues[i].name).unwrap(),
        }
    }
    b
}

fn main() {
    let mut batch = String::new();
    io::stdin().read_to_string(&mut batch).unwrap();
    for part in batch.split('%') {
        if std::env::args().nth(1).as_deref() == Some("time") {
            let s = read(part.trim()).unwrap();
            let start = std::time::Instant::now();
            let reply = simulate(&s);
            let elapsed = start.elapsed().as_nanos();
            println!("ns {elapsed}\n{reply}.");
            continue;
        }
        let result = match read(part.trim()) {
            Ok(sheet) if sheet.mode != "decode" => simulate(&sheet),
            Ok(sheet) => render(&sheet),
            Err(e) => e,
        };
        println!("{result}.");
    }
}

#[derive(Copy, Clone)]
struct Point {
    since: usize, start: usize, target: usize, duration: usize, first: usize,
    cue: usize,
    level: usize,
}
type Table = Vec<Vec<Option<Point>>>;

fn expand(s: &Sheet, desk: usize) -> Table {
    let mut table: Table = vec![vec![None; s.width]; s.end+1];
    for &(t, op) in &s.log {
        match op {
            Step::Release(i, ch) if i == desk => {
                for row in &mut table[t..] { row[ch] = None; }
            }
            Step::Go(id, d) if s.cues[id].owner == desk => {
                for &(ch, target) in &s.cues[id].levels {
                    let first = table[t][ch].map_or(id, |p| p.first);
                    let a = table[t][ch].map_or(0, |p| p.level);
                    for (k, row) in table[t..].iter_mut().enumerate() {
                        let value = if k >= d { target } else { ((d-k)*a + k*target) / d };
                        row[ch] = Some(Point { cue: id, level: value, first, since: t, start: a, target, duration: d });
                    }
                }
            }
            _ => (),
        }
    }
    table
}

// Each scoped worker expands whole playback tables. The coordinator checks
// the returned offsets and sorts by playback priority before mixing. The
// expected late-reply diagnostic comes from first use in the uncut log.
fn scoped(s: &Sheet) -> Vec<Table> {
    std::thread::scope(|scope| {
        let mut jobs = Vec::new();
        for slot in 0..s.slots {
            let job = scope.spawn(move || {
                // Distribute by stride to avoid assuming the same partition
                // as the valvalia producer.
                let tables: Vec<_> = (slot..s.desks.len())
                    .step_by(s.slots)
                    .map(|desk| (desk, expand(s, desk)))
                    .collect();
                (slot, tables)
            });
            jobs.push((slot, job));
        }
        if s.reverse { jobs.reverse(); }
        let mut ordered: Vec<Option<Table>> = vec![None; s.desks.len()];
        for (id, job) in jobs {
            let (slot, tables) = job.join().unwrap();
            assert_eq!(id, slot);
            for (desk, table) in tables {
                assert_eq!(desk % s.slots, id);
                assert_eq!(table.len(), s.end + 1);
                assert!(table.iter().all(|row| row.len() == s.width));
                assert!(ordered[desk].replace(table).is_none());
            }
        }
        ordered.into_iter().map(Option::unwrap).collect()
    })
}

fn simulate(s: &Sheet) -> String {
    let mut counts = Counts::default();
    let timing = matches!(s.mode, "scan" | "active");
    let tables: Vec<_> = if timing { measured(s, &mut counts) }
        else if s.mode == "parallel" { scoped(s) }
        else { (0..s.desks.len()).map(|i| expand(s, i)).collect() };
    let mut output = s.revision.clone();
    let mut frames = vec![];
    let mut manual = vec![None; s.width];
    let mut last = vec![String::new(); s.width];
    let mut black = false;
    for t in 0..=s.end {
        let offset = output.len();
        if s.late == Some(t) {
            writeln!(output, "rejected revision {t} {}", (t+s.cut).min(s.end+1)).unwrap();
        }
        if s.retry && t == (if s.cut <= s.end { s.cut } else { 0 }) {
            for fault in ["missing", "repeated", "range", "identity", "revision", "contents", "messages", "count"] {
                writeln!(output, "rejected {fault} {t} {}", (t+s.cut).min(s.end+1)).unwrap();
            }
        }
        for &(_, op) in s.log.iter().filter(|x| x.0 == t) {
            match op {
                Step::Set(ch, value) => manual[ch] = value,
                Step::Black(on) => black = on,
                _ => (),
            }
        }
        for ch in 0..s.width {
            let best = tables.iter().rev().filter_map(|table| table[t][ch]).max_by_key(|p| p.level);
            let (v, desk, name) = match best {
                None => (0, "-", "-"),
                Some(p) => {
                    let c = &s.cues[p.cue];
                    (p.level, s.desks[c.owner].0, c.name)
                }
            };
            let value = if black { 0 } else { manual[ch].unwrap_or(v) };
            let m = manual[ch].map_or("-".to_string(), |x| x.to_string());
            let row = format!("{value} {v} {desk} {name} {m} {}", black as usize);
            if s.mode == "jump" || s.mode == "play" || row != last[ch] {
                writeln!(output, "F {t} {} {row}", ch+1).unwrap();
                last[ch] = row;
            }
        }
        let mut requests: Vec<_> = s.log.iter().filter(|x| x.0 == t).map(|x| x.1).collect();
        if s.mode == "jump" { requests.extend((0..s.width).map(Step::Inspect)); }
        for op in requests {
            if let Step::Inspect(ch) = op {
                writeln!(output, "I {t} {}", ch+1).unwrap();
                for (i, table) in tables.iter().enumerate() {
                    if let Some(p) = table[t][ch] {
                        writeln!(output, "C {} {} {} {} {} {} {} {}", s.desks[i].0, p.level,
                            p.start, p.target, p.since, p.duration, s.cues[p.first].name,
                            s.cues[p.cue].name).unwrap();
                    }
                }
            }
        }
        if s.mode == "jump" { frames.push(output.split_off(offset)); }
    }
    if timing {
        let changes = output.lines().filter(|row| row.starts_with("F ")).count();
        writeln!(output, "counts {} {changes} {} {}", counts.evaluations, counts.checkpoints, counts.messages).unwrap();
    }
    for &t in &s.jumps { output.push_str(&frames[t]); }
    output
}

// The timing comparison also materializes each full desk table. This
// variant fills a row from the previous row, visiting a work list or
// every channel before applying that tick's commands.
#[derive(Default)]
struct Counts {
    evaluations: usize,
    checkpoints: usize,
    messages: usize,
}

fn measured(s: &Sheet, counts: &mut Counts) -> Vec<Table> {
    let mut result = vec![];
    let sparse = s.mode == "active";
    for desk in 0..s.desks.len() {
        let mut table = Vec::new();
        let mut moving = vec![false; s.width];
        let mut cells: Vec<Option<Point>> = vec![None; s.width];
        let mut agenda: Vec<usize> = Vec::new();
        for t in 0..=s.end {
            let mut visit = |i: usize| {
                if let Some(p) = &mut cells[i] {
                    counts.evaluations += 1;
                    let k = t - p.since;
                    let old = p.level;
                    p.level = if k >= p.duration { p.target } else {
                        (k * p.target + (p.duration-k) * p.start) / p.duration
                    };
                    if old != p.level { counts.messages += 5; }
                    if k >= p.duration { moving[i] = false; }
                }
            };
            if sparse {
                for &i in &agenda { visit(i); }
            } else {
                for i in 0..s.width { visit(i); }
            }
            for &(_, op) in s.log.iter().filter(|x| x.0 == t) {
                match op {
                    Step::Go(cue, duration) if s.cues[cue].owner == desk => {
                        for &(i, target) in &s.cues[cue].levels {
                            let start = cells[i].map_or(0, |p| p.level);
                            let first = cells[i].map_or(cue, |p| p.first);
                            let level = if duration == 0 { target } else { start };
                            cells[i] = Some(Point { cue, level, start, first, target, duration, since: t });
                            moving[i] = duration != 0 && start != target;
                            counts.messages += 14;
                        }
                    }
                    Step::Release(id, i) if id == desk => {
                        if cells[i].take().is_some() { counts.messages += 4; }
                        moving[i] = false;
                    }
                    _ => (),
                }
            }
            if sparse && (s.log.iter().any(|x| x.0 == t) || !agenda.is_empty()) {
                agenda.clear();
                agenda.extend((0..s.width).filter(|&i| moving[i]));
            }
            if (t+1) % s.cut == 0 || t == s.end {
                counts.checkpoints += cells.iter().map(|x| if x.is_some() { 10 } else { 1 }).sum::<usize>();
                if desk == 0 {
                    counts.checkpoints += 3 + s.width*2;
                    counts.messages += 8 * s.slots;
                }
            }
            table.push(cells.clone());
        }
        result.push(table);
    }
    result
}
