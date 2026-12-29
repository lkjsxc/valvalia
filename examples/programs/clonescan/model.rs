//! Rust comparison for valid framed searches. Compile with rustc --edition 2021 -O.
use std::collections::HashMap;
use std::fmt::Write;
use std::io::{self, Read};
use std::num::Wrapping;
use std::time::Instant;

#[derive(Clone, Copy)]
struct Token<'s> {
    text: &'s str,
    tag: u8,
    start: usize,
    end: usize,
}

fn scan(raw: &[u8]) -> Vec<Token<'_>> {
    assert!(raw.is_ascii());
    let mut tokens = Vec::new();
    let mut it = raw.iter();
    while let Some(&c) = it.next() {
        let start = raw.len() - it.len() - 1;
        match c {
            b' ' | b'\t' | b'\r' | b'\n' => continue,
            b'/' if it.as_slice().first() == Some(&b'/') => {
                it.by_ref().find(|&&x| x == b'\r' || x == b'\n');
                continue;
            }
            _ => {}
        }
        let name = c.is_ascii_alphabetic() || c == b'_';
        let digit = c.is_ascii_digit();
        if name || digit {
            while it.as_slice().first().is_some_and(|x| {
                x.is_ascii_digit() || (name && (x.is_ascii_alphabetic() || *x == b'_'))
            }) {
                it.next();
            }
        } else {
            assert!(b"()+-*=,;{}".contains(&c));
        }
        let end = raw.len() - it.len();
        let text = std::str::from_utf8(&raw[start..end]).unwrap();
        let tag = match text {
            "let" | "if" | "return" => 1,
            _ if name => 0,
            _ if digit => 2,
            _ => 3,
        };
        tokens.push(Token {
            text,
            tag,
            start,
            end,
        });
    }
    tokens
}

#[derive(Default)]
struct Pairs<'s> {
    forward: HashMap<&'s str, &'s str>,
    reverse: HashMap<&'s str, &'s str>,
}

impl<'s> Pairs<'s> {
    fn accept(&mut self, a: Token<'s>, b: Token<'s>) -> bool {
        if a.tag != 0 || b.tag != 0 {
            return a.text == b.text;
        }
        match (self.forward.get(a.text), self.reverse.get(b.text)) {
            (Some(&x), Some(&y)) => x == b.text && y == a.text,
            (None, None) => {
                self.forward.insert(a.text, b.text);
                self.reverse.insert(b.text, a.text);
                true
            }
            _ => false,
        }
    }
}

fn codes(v: &[Token], n: usize) -> Vec<u8> {
    let values: Vec<_> = v
        .iter()
        .map(|t| {
            if t.tag == 0 {
                Wrapping(197u8)
            } else {
                t.text
                    .bytes()
                    .fold(Wrapping(t.tag), |a, b| a * Wrapping(31) + Wrapping(b))
            }
        })
        .collect();
    values
        .windows(n)
        .map(|w| w.iter().copied().sum::<Wrapping<u8>>().0)
        .collect()
}

struct Links {
    before: Vec<usize>,
    after: Vec<usize>,
}

fn links(v: &[Token]) -> Links {
    let mut before = vec![0; v.len()];
    let mut after = vec![0; v.len()];
    let mut last = HashMap::new();
    for (i, t) in v.iter().enumerate() {
        if t.tag == 0 {
            if let Some(j) = last.insert(t.text, i) {
                before[i] = i - j;
                after[j] = i - j;
            }
        }
    }
    Links { before, after }
}

fn same(a: Token, b: Token, x: usize, y: usize, n: usize) -> bool {
    if a.tag != 0 || b.tag != 0 {
        return a.text == b.text;
    }
    let clip = |v| if v <= n { v } else { 0 };
    clip(x) == clip(y)
}

type Hit = (usize, usize, usize);

#[derive(Default)]
struct Run {
    hits: Vec<Hit>,
    pairs: usize,
    compared: usize,
    work: usize,
    resumed: usize,
}

// A boundary every eight steps. A pending prefix is reentered when
// this boundary is after an open or comparison but before the close.
impl Run {
    fn pending_step(&mut self) {
        self.work += 1;
        self.resumed += (self.work % 8 == 0) as usize;
    }
}

fn search(a: &[Token], b: &[Token], n: usize, variant: u8, rows: std::ops::Range<usize>) -> Run {
    let mut run = Run::default();
    let mut buckets: HashMap<u8, Vec<usize>> = HashMap::new();
    let mut sums = Vec::new();
    let mut all = Vec::new();
    if variant == 11 {
        all.extend(0..(b.len() + 1).saturating_sub(n));
    } else {
        sums = codes(a, n);
        for (i, s) in codes(b, n).into_iter().enumerate() {
            buckets.entry(s).or_default().push(i);
        }
    }
    let distances = (variant == 31).then(|| (links(a), links(b)));
    for i in rows {
        run.work += 1;
        let choices = if variant == 11 {
            &all
        } else {
            let Some(v) = buckets.get(&sums[i]) else {
                continue;
            };
            v
        };
        for &j in choices {
            run.pairs += 1;
            run.pending_step();
            let mut pairs = Pairs::default();
            let mut k = 0;
            while i + k < a.len() && j + k < b.len() {
                run.compared += 1;
                run.pending_step();
                let ok = if let Some((u, v)) = &distances {
                    same(a[i + k], b[j + k], u.before[i + k], v.before[j + k], k)
                } else {
                    pairs.accept(a[i + k], b[j + k])
                };
                if !ok {
                    break;
                }
                k += 1;
            }
            run.work += 1;
            if k < n {
                continue;
            }
            if i > 0 && j > 0 {
                run.compared += 1;
                let grows = if let Some((u, v)) = &distances {
                    same(a[i - 1], b[j - 1], u.after[i - 1], v.after[j - 1], k)
                } else {
                    pairs.accept(a[i - 1], b[j - 1])
                };
                if grows {
                    continue;
                }
            }
            run.hits.push((i, j, k));
        }
    }
    if variant != 31 {
        run.resumed = 0
    }
    run
}

fn evidence(a: &[Token], b: &[Token], hits: &[Hit]) -> String {
    let mut text = String::new();
    for &(i, j, k) in hits {
        write!(
            text,
            "match {} {} {} {} {} {} {} {} {}",
            i,
            i + k,
            j,
            j + k,
            a[i].start,
            a[i + k - 1].end,
            b[j].start,
            b[j + k - 1].end,
            k
        )
        .unwrap();
        let mut pairs = Pairs::default();
        for (x, y) in a[i..i + k].iter().zip(&b[j..j + k]) {
            let fresh = x.tag == 0 && !pairs.forward.contains_key(x.text);
            assert!(pairs.accept(*x, *y));
            if fresh {
                write!(text, " {}={}", x.text, y.text).unwrap()
            }
        }
        text.push('\n');
    }
    writeln!(text, "complete {}", hits.len()).unwrap();
    text
}

fn word(s: &mut &[u8]) -> usize {
    let (w, tail) = s.split_at(4);
    *s = tail;
    u32::from_le_bytes(w.try_into().unwrap()) as usize
}

fn frame<'a>(s: &mut &'a [u8]) -> &'a [u8] {
    let n = word(s);
    let (data, tail) = s.split_at(n);
    *s = tail;
    data
}

fn main() {
    let mut bytes = Vec::new();
    io::stdin().read_to_end(&mut bytes).unwrap();
    let mut batch = bytes.as_slice();
    while !batch.is_empty() {
        let (variant, mut body) = frame(&mut batch).split_first().unwrap();
        let n = word(&mut body);
        let a = scan(frame(&mut body));
        let b = scan(frame(&mut body));
        assert!(body.is_empty() && n > 0);
        let end = (a.len() + 1).saturating_sub(n);
        if *variant == 5 {
            let hits = std::thread::scope(|s| {
                let job = s.spawn(|| search(&a, &b, n, 11, 0..end / 2));
                let local = search(&a, &b, n, 11, end / 2..end);
                let mut result = job.join().unwrap().hits;
                result.extend(local.hits);
                result
            });
            print!("{}.\n", evidence(&a, &b, &hits));
        } else {
            assert!(matches!(*variant, 11 | 21 | 31));
            let start = Instant::now();
            let run = search(&a, &b, n, *variant, 0..end);
            let text = evidence(&a, &b, &run.hits);
            let ns = start.elapsed().as_nanos();
            println!(
                "sample {} {} {} {} {} {}",
                run.pairs,
                run.compared,
                run.resumed,
                (run.resumed != 0) as usize,
                text.len(),
                ns
            );
            print!("{}.\n", text);
        }
    }
}
