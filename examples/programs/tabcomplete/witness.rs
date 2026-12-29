use std::fmt::Write;
use std::io::{self, BufRead};

type Failure = (&'static str, usize);
type Answer<T> = Result<T, Failure>;

struct Reader<'a> {
    data: &'a str,
    at: usize,
}

impl<'a> Reader<'a> {
    fn tag(&mut self) -> Answer<u8> {
        let b = *self
            .data
            .as_bytes()
            .get(self.at)
            .ok_or(("short", self.at))?;
        self.at += 1;
        Ok(b)
    }
    fn num(&mut self, bound: usize) -> Answer<usize> {
        let start = self.at;
        let mut value = 0;
        loop {
            match self.tag()? {
                b':' if self.at > start + 1 => return Ok(value),
                d @ b'0'..=b'9' => value = value * 10 + usize::from(d - b'0'),
                _ => return Err(("digit", self.at - 1)),
            }
            if value > bound {
                return Err(("limit", start));
            }
        }
    }
    fn text(&mut self, limit: usize, empty: bool) -> Answer<&'a str> {
        let start = self.at;
        let n = self.num(limit)?;
        if !empty && n == 0 {
            return Err(("empty", start));
        }
        let s = self
            .data
            .get(self.at..self.at + n)
            .ok_or(("short", self.at))?;
        self.at += n;
        Ok(s)
    }
}

#[derive(Clone)]
struct Row<'a> {
    cmd: &'a str,
    arg: usize,
    name: &'a str,
}

struct Source<'a> {
    id: usize,
    label: &'a str,
    rows: Vec<Row<'a>>,
}

fn source<'a>(r: &mut Reader<'a>) -> Answer<Source<'a>> {
    let id = r.num(1000000)?;
    let label = r.text(128, false)?;
    let mut rows = vec![];
    for _ in 0..r.num(128)? {
        let at = r.at;
        let cmd = r.text(128, true)?;
        let arg = r.num(512)?;
        if cmd.is_empty() != (arg == 0) {
            return Err(("route", at));
        }
        rows.push(Row {
            cmd,
            arg,
            name: r.text(128, false)?,
        });
    }
    Ok(Source { id, label, rows })
}

fn field(s: &str) -> String {
    format!("{}:{s}", s.len())
}

#[derive(Default)]
struct Word {
    start: usize,
    end: usize,
    ends: Vec<usize>,
    forbidden: Vec<usize>,
    text: String,
}

fn scan(line: &str) -> Answer<Vec<Word>> {
    let mut raw = line.char_indices().peekable();
    let mut words = vec![];
    while let Some((start, c)) = raw.next() {
        if c == ' ' {
            continue;
        }
        let mut word = Word {
            start,
            ..Word::default()
        };
        let mut quote = None;
        let mut next = Some((start, c));
        while let Some((i, ch)) = next {
            match ch {
                ' ' if quote.is_none() => break,
                '"' => quote = if quote.is_some() { None } else { Some(i) },
                _ => {
                    let (pos, value) = if ch == '\\' {
                        word.forbidden.push(i + 1);
                        raw.next().ok_or(("escape", i))?
                    } else {
                        (i, ch)
                    };
                    word.text.push(value);
                    word.ends.push(pos + 1);
                }
            }
            word.end = raw.peek().map_or(line.len(), |p| p.0);
            next = raw.next();
        }
        if let Some(at) = quote {
            return Err(("quote", at));
        }
        words.push(word);
    }
    Ok(words)
}

struct Query<'a> {
    index: usize,
    start: usize,
    end: usize,
    cmd: &'a str,
    left: &'a str,
    right: &'a str,
}

fn locate(words: &[Word], pos: usize) -> Answer<Query<'_>> {
    let index = words.partition_point(|word| word.end < pos);
    let cmd = if index == 0 { "" } else { &words[0].text };
    if let Some(w) = words.get(index).filter(|w| w.start <= pos) {
        if w.forbidden.contains(&pos) {
            return Err(("split", pos));
        }
        let (left, right) = w.text.split_at(w.ends.partition_point(|&end| end <= pos));
        Ok(Query {
            index,
            start: w.start,
            end: w.end,
            cmd,
            left,
            right,
        })
    } else {
        Ok(Query {
            index,
            start: pos,
            end: pos,
            cmd,
            left: "",
            right: "",
        })
    }
}

type Winner<'a> = (&'a str, usize, usize);

fn search<'a>(sources: &[Source<'a>], q: &Query) -> Vec<Winner<'a>> {
    std::thread::scope(|scope| {
        let jobs: Vec<_> = sources
            .iter()
            .map(|s| {
                scope.spawn(move || {
                    s.rows
                        .iter()
                        .enumerate()
                        .filter_map(|(j, row)| {
                            if row.cmd != q.cmd || row.arg != q.index {
                                return None;
                            }
                            row.name.strip_prefix(q.left)?.strip_suffix(q.right)?;
                            Some((row.name, s.id, j))
                        })
                        .collect::<Vec<_>>()
                })
            })
            .collect();
        let mut hits: Vec<_> = jobs.into_iter().flat_map(|j| j.join().unwrap()).collect();
        hits.sort_unstable();
        hits.dedup_by_key(|h| h.0);
        hits
    })
}

fn describe(out: &mut String, q: &Query, hit: Winner) {
    let (name, id, row) = hit;
    let middle = &name[q.left.len()..name.len() - q.right.len()];
    writeln!(
        out,
        "hit {} {id} {row} {} {} {}",
        field(name),
        field(middle),
        q.start,
        q.end
    )
    .unwrap();
}

fn edit(text: &str, q: &Query, name: &str) -> Answer<String> {
    let token = format!("{name:?}");
    let mut line = text.to_owned();
    line.replace_range(q.start..q.end, &token);
    if line.len() > 512 {
        return Err(("length", line.len()));
    }
    Ok(format!("edit {} {}\n", q.start + token.len(), field(&line)))
}

fn run(line: &[u8]) -> Answer<String> {
    if line.len() > 65536 {
        return Err(("frame", 65536));
    }
    if let Some(i) = line.iter().position(|c| !(32..=126).contains(c)) {
        return Err(("byte", i));
    }
    let mut r = Reader {
        data: std::str::from_utf8(line).unwrap(),
        at: 0,
    };
    let mode = r.tag()?;
    let mut sources: Vec<Source> = vec![];
    for _ in 0..r.num(8)? {
        let at = r.at;
        let cat = source(&mut r)?;
        if sources.iter().any(|old| old.id == cat.id) {
            return Err(("duplicate", at));
        }
        sources.push(cat);
    }
    if mode == b'M' || mode == b'E' {
        let mut out = String::new();
        for _ in 0..r.num(256)? {
            let pos = r.num(1000000)?;
            let text = r.text(512, true)?;
            if pos > text.len() {
                return Err(("cursor", pos));
            }
            let words = scan(text)?;
            let q = locate(&words, pos)?;
            let hits = search(&sources, &q);
            writeln!(out, "matches {}", hits.len()).unwrap();
            for hit in hits {
                describe(&mut out, &q, hit);
                if mode == b'E' {
                    out.push_str(&edit(text, &q, hit.0)?);
                }
            }
        }
        if r.at != r.data.len() {
            return Err(("tail", r.at));
        }
        return Ok(out);
    }
    let cursor = r.num(1000000)?;
    let line = r.text(512, true)?;
    if cursor > line.len() {
        return Err(("cursor", cursor));
    }
    if r.at != r.data.len() {
        return Err(("tail", r.at));
    }
    let mut out = String::new();
    if mode == b'I' {
        writeln!(out, "line {cursor} {}", field(line)).unwrap();
        for src in sources {
            writeln!(out, "provider {} {}", src.id, field(src.label)).unwrap();
            for row in src.rows {
                writeln!(
                    out,
                    "row {} {} {}",
                    field(row.cmd),
                    row.arg,
                    field(row.name)
                )
                .unwrap();
            }
        }
        return Ok(out);
    }
    let words = scan(line)?;
    if mode == b'W' {
        for word in &words {
            write!(
                out,
                "word {} {} {}",
                word.start,
                word.end,
                field(&word.text)
            )
            .unwrap();
            for end in &word.ends {
                write!(out, " {end}").unwrap();
            }
            out.push('\n');
        }
        return Ok(out);
    }
    let q = locate(&words, cursor)?;
    if mode == b'C' {
        return Ok(format!(
            "cursor {} {} {} {} {}\n",
            q.index,
            q.start,
            q.end,
            field(q.left),
            field(q.right)
        ));
    }
    if mode == b'P' {
        for s in &sources {
            for (j, row) in s.rows.iter().enumerate() {
                if row.cmd == q.cmd && row.arg == q.index && row.name.starts_with(q.left) {
                    writeln!(
                        out,
                        "prefix {} {j} {} {}",
                        s.id,
                        field(row.name),
                        field(q.left)
                    )
                    .unwrap();
                }
            }
        }
        return Ok(out);
    }
    Err(("mode", 0))
}

mod speed;

fn main() {
    if std::env::args().nth(1).as_deref() == Some("--speed") {
        return speed::benchmark().unwrap();
    }
    for frame in io::stdin().lock().split(b'\n') {
        match run(&frame.unwrap()) {
            Ok(s) if s.len() <= 262144 => print!("{s}"),
            Ok(_) => println!("error output 262144"),
            Err((kind, at)) => println!("error {kind} {at}"),
        }
        println!(".");
    }
}
