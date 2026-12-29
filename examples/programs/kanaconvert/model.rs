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
fn request(raw: &[u8]) -> Answer<String> {
    if raw.len() > 32768 {
        return Err("line 0".into());
    }
    let text = std::str::from_utf8(raw).map_err(|_| "utf8 0")?;
    let mut r = Reader {
        cells: text.split('\t').enumerate(),
        n: 0,
    };
    let mode = r.take()?;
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
    let book = Book { entries, trans };
    let mut out = String::new();
    match mode {
        "D" => {
            let [a, b, c, d] = book.trans;
            writeln!(out, "costs {a} {b} {c} {d}").unwrap();
            for (i, w) in book.entries.iter().enumerate() {
                writeln!(out, "id {i} {} {}\t{}\t{}", w.class, w.base, w.key, w.value).unwrap();
            }
        }
        _ => return Err("mode 1".into()),
    }
    if r.cells.next().is_some() {
        return Err(format!("extra {}", r.n + 1));
    }
    Ok(out)
}
fn main() {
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
