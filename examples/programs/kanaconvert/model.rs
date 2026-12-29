use std::fmt::Write;
use std::io::{self, Read};

type Answer<T> = Result<T, String>;
struct Word {
    key: String,
    value: String,
    class: usize,
    base: usize,
}
struct Book {
    entries: Vec<Word>,
    trans: [usize; 4],
}

struct Reader<'a> {
    cells: std::iter::Enumerate<std::str::Split<'a, char>>,
    n: usize,
}
impl<'a> Reader<'a> {
    fn take(&mut self) -> Answer<&'a str> {
        self.n += 1;
        self.cells
            .next()
            .map(|(_, x)| x)
            .ok_or_else(|| format!("missing {}", self.n))
    }
    fn int(&mut self, max: usize) -> Answer<usize> {
        let mut n = 0;
        let s = self.take()?;
        if s.is_empty() {
            return Err(format!("number {}", self.n));
        }
        for b in s.bytes() {
            if !b.is_ascii_digit() {
                return Err(format!("number {}", self.n));
            }
            n = n * 10 + usize::from(b - b'0');
            if n > max {
                return Err(format!("range {}", self.n));
            }
        }
        Ok(n)
    }
    fn name(&mut self, max: usize) -> Answer<String> {
        let s = self.take()?;
        if !(1..=max).contains(&s.chars().count()) {
            return Err(format!("word {}", self.n));
        }
        Ok(s.into())
    }
}
#[derive(Clone, Debug, PartialEq)]
struct Edge {
    id: usize,
    lo: usize,
    hi: usize,
    first: usize,
    last: usize,
    key: String,
    value: String,
    class: usize,
    price: usize,
}
impl Edge {
    fn show(&self, fee: usize, out: &mut String) {
        writeln!(
            out,
            "word {} {} {} {} {} {} {} {}\t{}\t{}",
            self.id,
            self.lo,
            self.hi,
            self.first,
            self.last,
            self.class,
            self.price,
            fee,
            self.key,
            self.value
        )
        .unwrap();
    }
}
fn search(book: &Book, text: &str, counts: &[usize]) -> Vec<Vec<Edge>> {
    let mut rows = vec![];
    for (lo, (first, ch)) in text.char_indices().enumerate() {
        let mut row = vec![];
        for (id, w) in book.entries.iter().enumerate() {
            if text[first..].starts_with(&w.key) {
                row.push(Edge {
                    id,
                    lo,
                    hi: lo + w.key.chars().count(),
                    first,
                    last: first + w.key.len(),
                    key: w.key.clone(),
                    value: w.value.clone(),
                    class: w.class,
                    price: w.base.saturating_sub(counts[id]),
                });
            }
        }
        row.push(Edge {
            id: book.entries.len() + lo,
            lo,
            hi: lo + 1,
            first,
            last: first + ch.len_utf8(),
            key: ch.into(),
            value: ch.into(),
            class: 0,
            price: 9,
        });
        rows.push(row);
    }
    rows
}

#[derive(Clone, Default)]
struct Route {
    cost: usize,
    edges: Vec<Edge>,
}
impl Route {
    fn text(&self) -> String {
        self.edges.iter().map(|e| e.value.as_str()).collect()
    }
    fn show(&self, b: &Book, out: &mut String) {
        writeln!(
            out,
            "path {} {}\t{}",
            self.cost,
            self.edges.len(),
            self.text()
        )
        .unwrap();
        let mut prev = None;
        for e in &self.edges {
            e.show(prev.map_or(0, |p: usize| b.trans[p * 2 + e.class]), out);
            prev = Some(e.class);
        }
    }
}
// Right to left. Context 2 denotes the uncharged left boundary.
fn routes(b: &Book, rows: &[Vec<Edge>]) -> Vec<Route> {
    best(b, rows, &mut 0)
}

fn best(b: &Book, rows: &[Vec<Edge>], extensions: &mut usize) -> Vec<Route> {
    if rows.is_empty() {
        return vec![Route::default()];
    }
    let mut dp = vec![vec![Vec::<(usize, usize, &Edge, usize)>::new(); 3]; rows.len()];
    for i in (0..rows.len()).rev() {
        for prev in 0..3 {
            let mut all = vec![];
            for e in &rows[i] {
                let fee = if prev == 2 {
                    0
                } else {
                    b.trans[prev * 2 + e.class]
                };
                let cost = e.price + fee;
                if e.hi == rows.len() {
                    all.push((cost, 1, e, 0))
                } else {
                    for (rank, (price, depth, _, _)) in dp[e.hi][e.class].iter().enumerate() {
                        all.push((cost + price, depth + 1, e, rank))
                    }
                }
            }
            *extensions += all.len();
            // Equal first IDs imply the same successor row. Its order
            // already breaks equal-cost, equal-depth ties by ID sequence.
            all.sort_by_key(|&(cost, len, e, rank)| (cost, len, e.id, rank));
            all.truncate(2);
            dp[i][prev] = all;
        }
    }
    let mut out = vec![];
    for initial in 0..dp[0][2].len() {
        let mut p = Route {
            cost: dp[0][2][initial].0,
            edges: vec![],
        };
        let (mut pos, mut prev, mut rank) = (0, 2, initial);
        while pos < rows.len() {
            let (_, _, e, next) = dp[pos][prev][rank];
            p.edges.push(e.clone());
            (pos, prev, rank) = (e.hi, e.class, next);
        }
        out.push(p);
    }
    out
}
fn read_book(r: &mut Reader<'_>) -> Answer<Book> {
    let mut trans = [0; 4];
    for t in &mut trans {
        *t = r.int(1_000_000)?
    }
    let mut entries = vec![];
    for _ in 0..r.int(96)? {
        entries.push(Word {
            key: r.name(32)?,
            value: r.name(64)?,
            class: r.int(1)?,
            base: r.int(1_000_000)?,
        });
    }
    Ok(Book { entries, trans })
}
fn request(raw: &[u8]) -> Answer<String> {
    if raw.len() > 32768 {
        return Err("line 0".into());
    }
    let text = std::str::from_utf8(raw).map_err(|e| {
        let field = 1 + raw[..e.valid_up_to()]
            .iter()
            .filter(|&&x| x == b'\t')
            .count();
        format!("utf8 {field}")
    })?;
    let mut r = Reader {
        cells: text.split('\t').enumerate(),
        n: 0,
    };
    let mode = r.take()?;
    let book = read_book(&mut r)?;
    let mut out = String::new();
    match mode {
        "E" | "F" | "B" | "T" => script(&book, &mut r, &mut out, mode)?,
        "D" => {
            let [a, b, c, d] = book.trans;
            writeln!(out, "costs {a} {b} {c} {d}").unwrap();
            for (i, w) in book.entries.iter().enumerate() {
                writeln!(out, "id {i} {} {}\t{}\t{}", w.class, w.base, w.key, w.value).unwrap();
            }
        }
        "V" => {
            let mut old = String::new();
            let mut work = 0;
            let mut num = 0;
            while let Some((_, s)) = r.cells.next() {
                r.n += 1;
                num += 1;
                if num > 128 {
                    return Err(format!("commands {}", r.n));
                }
                let n = s.chars().count();
                if n > 256 {
                    return Err(format!("length {}", r.n));
                }
                let keep = s
                    .chars()
                    .zip(old.chars())
                    .take_while(|(a, b)| a == b)
                    .count();
                work += (n * 2 - keep) * (1 + book.entries.len());
                if work > 65536 {
                    return Err("work 0".into());
                }
                old = s.into();
                for p in routes(&book, &search(&book, s, &vec![0; book.entries.len()])) {
                    p.show(&book, &mut out)
                }
                if out.len() > 1048576 {
                    return Err("output 0".into());
                }
            }
            if num == 0 {
                return Err(format!("missing {}", r.n + 1));
            }
        }
        "P" | "A" | "I" => {
            let text = r.take()?;
            if text.chars().count() > 256 {
                return Err(format!("length {}", r.n));
            }
            let rows = search(&book, text, &vec![0; book.entries.len()]);
            if mode == "I" {
                let mut hits = rows
                    .iter()
                    .flatten()
                    .filter(|e| e.id < book.entries.len())
                    .collect::<Vec<_>>();
                hits.sort_by_key(|e| (e.hi, e.id));
                for e in hits {
                    writeln!(out, "hit {} {} {}\t{}", e.hi, e.id, e.lo, e.value).unwrap();
                }
            }
            if mode == "P" {
                let mut paths = vec![0usize; rows.len() + 1];
                paths[0] = 1;
                let mut work = 0;
                for (i, row) in rows.iter().enumerate() {
                    for e in row {
                        work += paths[i];
                        if work > 4096 {
                            return Err("work 0".into());
                        }
                        paths[e.hi] += paths[i];
                    }
                }
            }
            for p in routes(&book, &rows) {
                p.show(&book, &mut out)
            }
        }
        "M" => {
            let s = r.take()?;
            if s.chars().count() > 256 {
                return Err(format!("length {}", r.n));
            }
            for edge in search(&book, s, &vec![0; book.entries.len()])
                .into_iter()
                .flatten()
            {
                edge.show(0, &mut out);
            }
            out.push_str("end\n");
        }
        _ => return Err("mode 1".into()),
    }
    if r.cells.next().is_some() {
        return Err(format!("extra {}", r.n + 1));
    }
    Ok(out)
}
mod scoped;
mod speed;
fn main() {
    if std::env::args().nth(1).as_deref() == Some("--speed") {
        speed::measure();
        return;
    }
    let mut bytes = vec![];
    io::stdin().take(2097153).read_to_end(&mut bytes).unwrap();
    if bytes.len() > 2097152 {
        println!("error bytes 0\n.");
        return;
    }
    if bytes.is_empty() {
        return;
    }
    let mut budget = 16777216;
    for (i, line) in bytes
        .strip_suffix(b"\n")
        .unwrap_or(&bytes)
        .split(|b| *b == 10)
        .enumerate()
    {
        if i >= 8192 {
            println!("error lines 0\n.");
            return;
        }
        let s = request(line).unwrap_or_else(|e| format!("error {e}\n"));
        if s.len() + 2 > budget {
            println!("error output 0\n.");
            return;
        }
        budget -= s.len() + 2;
        println!("{s}.");
    }
}

fn script(b: &Book, r: &mut Reader<'_>, out: &mut String, mode: &str) -> Answer<()> {
    let width = if mode == "B" || mode == "T" {
        let n = r.int(4)?;
        if n == 0 {
            return Err(format!("range {}", r.n));
        }
        n
    } else {
        0
    };
    let mut workers = if mode == "T" {
        Some(scoped::Workers::new(b, width, r.int(1)? == 1))
    } else {
        None
    };
    let mut revision = 0;
    let mut version = 0;
    let mut held = None;
    let mut reading = String::new();
    let mut history = Vec::new();
    let mut counts = vec![0; b.entries.len()];
    let mut steps = 0;
    let mut work = 0;
    while let Some((_, op)) = r.cells.next() {
        r.n += 1;
        steps += 1;
        if steps > 128 {
            return Err(format!("commands {}", r.n));
        }
        let (op, delivery) = if op == "X" && width > 0 {
            let kind = r.take()?;
            if !matches!(
                kind,
                "revision"
                    | "version"
                    | "range"
                    | "slot"
                    | "missing"
                    | "duplicate"
                    | "price"
                    | "hit"
                    | "omission"
                    | "tail"
                    | "replay"
            ) {
                return Err(format!("delivery {}", r.n));
            }
            (r.take()?, kind)
        } else {
            (op, "")
        };
        let previous = revision;
        let start = reading.chars().count();
        match op {
            "+" => {
                let add = r.take()?;
                reading += add;
                if reading.chars().count() > 256 {
                    return Err(format!("length {}", r.n));
                }
                work += if mode == "F" {
                    reading.chars().count()
                } else {
                    add.chars().count()
                };
                revision += 1;
            }
            "-" => {
                let n = r.int(1000000)?;
                if n > reading.chars().count() {
                    out.push_str("reject erase\n")
                } else {
                    for _ in 0..n {
                        reading.pop();
                    }
                    if mode == "F" {
                        work += reading.chars().count()
                    }
                    revision += 1;
                }
            }
            "!" => {
                let rank = r.int(1000000)?;
                let claimed = r.int(1000000)?;
                let best = match &workers {
                    Some(w) => routes(b, &w.rows),
                    None => routes(b, &search(b, &reading, &counts)),
                };
                if claimed != revision {
                    out.push_str("reject stale\n")
                } else if !(1..=best.len()).contains(&rank) {
                    out.push_str("reject rank\n")
                } else {
                    history.push((reading.clone(), counts.clone()));
                    let path = &best[rank - 1];
                    writeln!(out, "commit\t{}", path.text()).unwrap();
                    out.push_str("learn");
                    let mut changed = std::collections::BTreeSet::new();
                    for edge in &path.edges {
                        if let Some(n) = counts.get_mut(edge.id) {
                            *n += 1;
                            changed.insert(edge.id);
                        }
                    }
                    for id in changed {
                        write!(out, "\t{}", b.entries[id].value).unwrap()
                    }
                    out.push('\n');
                    reading.clear();
                    revision += 1;
                }
            }
            "~" => {
                if !reading.is_empty() {
                    out.push_str("reject busy\n")
                } else if let Some((s, old)) = history.pop() {
                    reading = s;
                    counts = old;
                    work += reading.chars().count();
                    revision += 1;
                    out.push_str("undo\n");
                } else {
                    out.push_str("reject history\n")
                }
            }
            "?" => (),
            _ => return Err(format!("command {}", r.n)),
        }
        if work * (counts.len() + 1) > 65536 {
            return Err("work 0".into());
        }
        if revision != previous && matches!(op, "!" | "~") {
            version += 1
        }
        if width > 0 && revision != previous {
            let prefix = match op {
                "+" => start,
                "-" => reading.chars().count(),
                _ => 0,
            };
            let len = reading.chars().count();
            if !delivery.is_empty() {
                if (delivery == "duplicate" && width < 2)
                    || (delivery == "replay"
                        && !matches!(held,Some((size,epoch)) if size==len && epoch!=version && prefix==0))
                    || (matches!(delivery, "hit" | "price" | "omission")
                        && !search(b, &reading, &counts)
                            .iter()
                            .flatten()
                            .any(|e| e.hi > prefix && e.id < b.entries.len()))
                {
                    return Err("fixture 0".into());
                }
                writeln!(
                    out,
                    "reject batch {}",
                    if delivery == "replay" {
                        "version"
                    } else {
                        delivery
                    }
                )
                .unwrap();
            }
            if prefix == 0 && len > 0 {
                held = Some((len, version))
            }
            if let Some(w) = &mut workers {
                w.update(b, &reading, &counts, prefix, revision, version, out);
            } else {
                report_batches(b, &reading, &counts, width, prefix, revision, version, out);
            }
        }
        writeln!(
            out,
            "state {revision} {} {version}",
            reading.chars().count()
        )
        .unwrap();
        out.push_str("uses");
        for n in &counts {
            write!(out, " {n}").unwrap()
        }
        out.push('\n');
        let answers = match &workers {
            Some(w) => routes(b, &w.rows),
            None => routes(b, &search(b, &reading, &counts)),
        };
        for route in answers {
            route.show(b, out)
        }
        if out.len() > 1048576 {
            return Err("output 0".into());
        }
    }
    if steps == 0 {
        return Err(format!("missing {}", r.n + 1));
    }
    Ok(())
}

fn report_batches(
    b: &Book,
    text: &str,
    counts: &[usize],
    width: usize,
    prefix: usize,
    revision: usize,
    version: usize,
    out: &mut String,
) {
    let rows = search(b, text, counts);
    for slot in 0..width {
        let longest = b
            .entries
            .iter()
            .skip(slot)
            .step_by(width)
            .map(|w| w.key.chars().count())
            .max()
            .unwrap_or(0);
        let suffix: String = text
            .chars()
            .skip(rows.len().saturating_sub(longest))
            .collect();
        let mut hits = rows
            .iter()
            .flatten()
            .filter(|e| e.id < b.entries.len() && e.id % width == slot && e.hi > prefix)
            .collect::<Vec<_>>();
        hits.sort_by_key(|e| (e.hi, e.id));
        writeln!(
            out,
            "batch {slot} {revision} {version} {prefix} {} {}\t{suffix}",
            rows.len(),
            hits.len()
        )
        .unwrap();
        for e in hits {
            writeln!(out, "match {} {} {} {}", e.hi, e.id, e.lo, e.price).unwrap();
        }
    }
}
