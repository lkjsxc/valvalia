// Standalone witness. The input and output are the only shared implementation boundary.
use std::fmt::Write;
use std::io::{self, Read};

struct Trace<'a> {
    width: usize,
    cores: usize,
    fields: Vec<(&'a str, usize)>,
    events: Vec<(usize, bool, usize)>,
}

type Fault = (usize, &'static str);

fn parse(s: &str) -> Result<Trace<'_>, Fault> {
    let mut words = s.split(' ').filter(|w| !w.is_empty());
    let column = |w: &str| 1 + w.as_ptr() as usize - s.as_ptr() as usize;
    let num = |raw: &str, max: usize| {
        raw.bytes()
            .all(|b| b.is_ascii_digit())
            .then(|| raw.parse::<usize>().ok())
            .flatten()
            .filter(|&n| n <= max)
    };
    let mut header = |key, max| {
        let w = words.next().ok_or((s.len() + 1, key))?;
        num(w, max).filter(|&n| n > 0).ok_or((column(w), key))
    };
    let width = header("width", 1_000_000)?;
    let cores = header("cores", 8)?;
    let mut fields = vec![];
    loop {
        let w = words.next().ok_or((s.len() + 1, "separator"))?;
        let c = column(w);
        if w == "|" {
            if fields.is_empty() {
                return Err((c, "fields"));
            }
            break;
        }
        if fields.len() == 32 {
            return Err((c, "fields"));
        }
        let (name, offset) = w.split_once('=').ok_or((c, "field"))?;
        if !(1..=16).contains(&name.len()) || !name.bytes().all(|b| b.is_ascii_lowercase()) {
            return Err((c, "name"));
        }
        let offset = num(offset, 1_000_000).ok_or((c, "offset"))?;
        for &(other, n) in &fields {
            if other == name {
                return Err((c, "duplicate-name"));
            }
            if n == offset {
                return Err((c, "duplicate-offset"));
            }
        }
        fields.push((name, offset));
    }
    let mut events = vec![];
    let mut configured = false;
    let mut cut = None;
    for w in words {
        let c = column(w);
        if !configured && events.is_empty() && w.starts_with('@') {
            let params = w[1..]
                .split(',')
                .map(|n| num(n, 1024))
                .collect::<Option<Vec<_>>>()
                .ok_or((c, "plan"))?;
            if !matches!(params.as_slice(), [1..=4, 1..=1024, _, 0..=1, 0..=1])
                || params[2] >= params[0]
            {
                return Err((c, "plan"));
            }
            configured = true;
            continue;
        }
        if events.is_empty() && cut.is_none() && w.starts_with('~') {
            cut = Some((num(&w[1..], 1024).ok_or((c, "cut"))?, c));
            configured = true;
            continue;
        }
        if events.len() == 1024 {
            return Err((c, "events"));
        }
        let n = w.find(|b: char| !b.is_ascii_digit()).unwrap_or(w.len());
        let core = num(&w[..n], cores - 1).ok_or((c, "core"))?;
        let write = match w.as_bytes().get(n) {
            Some(b'R') => false,
            Some(b'W') => true,
            _ => return Err((c, "operation")),
        };
        let field = fields
            .iter()
            .position(|&(k, _)| k == &w[n + 1..])
            .ok_or((c, "unknown"))?;
        events.push((core, write, field));
    }
    if let Some((n, c)) = cut {
        if n > events.len() {
            return Err((c, "cut"));
        }
    }
    Ok(Trace {
        width,
        cores,
        fields,
        events,
    })
}

fn render(t: &Trace, id: usize) -> String {
    let mut s = format!(
        "trace {id} {} {} {} {}\n",
        t.width,
        t.cores,
        t.fields.len(),
        t.events.len()
    );
    for (i, (name, offset)) in t.fields.iter().enumerate() {
        writeln!(s, "field {i} {name} {offset} {}", offset / t.width).unwrap();
    }
    for (i, &(c, w, f)) in t.events.iter().enumerate() {
        writeln!(s, "access {i} {c} {} {f}", if w { 'W' } else { 'R' }).unwrap();
    }
    let ((left, a), (right, b)) = std::thread::scope(|scope| {
        let worker = scope.spawn(|| simulate(t, 1));
        (simulate(t, 0), worker.join().unwrap())
    });
    s.push_str(&left);
    s.push_str(&right);
    let changes: Vec<_> = a
        .iter()
        .zip(&b)
        .enumerate()
        .filter_map(|(i, (x, y))| (x != y).then_some(i))
        .collect();
    let first = changes.first().map(|i| i.to_string()).unwrap_or("-".into());
    writeln!(s, "changes {} {first}", changes.len()).unwrap();
    for i in changes {
        writeln!(s, "changed {i}").unwrap();
    }
    s
}

fn process(line: &[u8], id: usize) {
    match parse(std::str::from_utf8(line).unwrap()) {
        Ok(t) => print!("{}", render(&t, id)),
        Err((c, key)) => println!("error {id} {c} {key}"),
    }
}

mod speed;
fn main() {
    if std::env::args().nth(1).as_deref() == Some("--measure") {
        speed::measure();
        return;
    }
    let mut line = vec![];
    let mut id = 1;
    for (i, byte) in io::stdin().lock().bytes().enumerate() {
        let Ok(b) = byte else {
            println!("error 0 0 io");
            return;
        };
        if i >= 1048576 || id > 1024 || (line.len() == 65536 && b != 10) {
            println!("error {id} {} limit", line.len() + 1);
            return;
        }
        if b == 10 {
            process(&line, id);
            line.clear();
            id += 1;
        } else if !(32..=126).contains(&b) {
            println!("error {id} {} ascii", line.len() + 1);
            return;
        } else {
            line.push(b);
        }
    }
    if !line.is_empty() {
        process(&line, id);
    }
}

#[derive(Default)]
struct CopyState {
    dirty: bool,
    touches: Vec<(usize, usize)>,
}

#[derive(PartialEq)]
struct Outcome {
    hit: bool,
    source: Option<usize>,
    victims: Vec<(usize, (usize, usize), Option<usize>)>,
}

fn tag(n: Option<usize>) -> String {
    n.map_or_else(|| "-".into(), |v| v.to_string())
}

fn simulate(t: &Trace, layout: usize) -> (String, Vec<Outcome>) {
    use std::collections::BTreeMap;
    let mut tables: Vec<BTreeMap<usize, CopyState>> =
        (0..t.cores).map(|_| BTreeMap::new()).collect();
    let mut cores = vec![[0usize; 5]; t.cores];
    let mut fields = vec![[0usize; 5]; t.fields.len()];
    let mut pairs = vec![vec![[0usize; 3]; t.cores]; t.cores];
    let mut report = String::new();
    let mut outcomes = vec![];
    let mut closed = BTreeMap::new();
    let mut lost = BTreeMap::new();
    for (i, &(c, write, f)) in t.events.iter().enumerate() {
        let line = if layout == 0 {
            t.fields[f].1 / t.width
        } else {
            f
        };
        let mut source = None;
        let mut victims = vec![];
        for (v, table) in tables.iter_mut().enumerate() {
            if v == c {
                continue;
            }
            if let Some(old) = table.get_mut(&line) {
                if std::mem::take(&mut old.dirty) {
                    source = Some(v);
                    pairs[v][c][0] += 1;
                }
                if write {
                    let last = *old.touches.last().unwrap();
                    let same = old
                        .touches
                        .iter()
                        .rev()
                        .find(|(_, word)| *word == f)
                        .map(|p| p.0);
                    victims.push((v, last, same));
                    pairs[c][v][if same.is_some() { 1 } else { 2 }] += 1;
                    lost.insert((v, line), i);
                    let log = table.remove(&line).unwrap().touches;
                    closed.insert(log[0].0, (v, line, Some(i), log));
                }
            }
        }
        let local = tables[c].entry(line).or_default();
        let hit = !local.touches.is_empty();
        let state = if hit { "hit" } else { "miss" };
        local.dirty |= write;
        local.touches.push((i, f));
        writeln!(report, "event {layout} {i} {line} {state} {}", tag(source)).unwrap();
        if !hit {
            let why = lost
                .remove(&(c, line))
                .map_or_else(|| "first".into(), |j| j.to_string());
            writeln!(report, "fill {layout} {i} {why}").unwrap();
        }
        for &(victim, (last, word), same) in &victims {
            writeln!(
                report,
                "lost {layout} {i} {line} {c} {victim} {} {} {} {last} {}",
                t.fields[f].1,
                same.is_some(),
                tag(same),
                t.fields[word].1
            )
            .unwrap();
        }
        for row in [&mut cores[c], &mut fields[f]] {
            row[usize::from(!hit)] += 1;
            row[2] += usize::from(source.is_some());
            for (_, _, same) in &victims {
                row[if same.is_some() { 3 } else { 4 }] += 1;
            }
        }
        outcomes.push(Outcome {
            hit,
            source,
            victims,
        });
    }
    for (v, table) in tables.into_iter().enumerate() {
        for (line, copy) in table {
            closed.insert(copy.touches[0].0, (v, line, None, copy.touches));
        }
    }
    for (start, (core, line, end, log)) in closed {
        writeln!(
            report,
            "retire {layout} {start} {core} {line} {} {} {}",
            tag(end),
            log.last().unwrap().0,
            log.len()
        )
        .unwrap();
        for run in log.chunk_by(|a, b| a.1 == b.1) {
            writeln!(
                report,
                "run {layout} {start} {} {} {} {}",
                run[0].1,
                run[0].0,
                run.last().unwrap().0,
                run.len()
            )
            .unwrap();
        }
    }
    for (key, group) in [("core", cores), ("word", fields)] {
        for (j, [a, b, c, d, e]) in group.into_iter().enumerate() {
            writeln!(report, "{key} {layout} {j} {a} {b} {c} {d} {e}").unwrap();
        }
    }
    for i in 0..t.cores {
        for j in i + 1..t.cores {
            for (a, b) in [(i, j), (j, i)] {
                let [d, e, f] = pairs[a][b];
                writeln!(report, "pair {layout} {a} {b} {d} {e} {f}").unwrap();
            }
        }
    }
    (report, outcomes)
}
