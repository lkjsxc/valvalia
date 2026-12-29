// Independent value witness. Each screen is a vector of unpacked tiles.
use std::io::{self, BufRead};

type Answer<T> = Result<T, String>;
type Pixels = Vec<u8>;

struct Reader<'a> {
    tokens: std::str::SplitWhitespace<'a>,
    at: usize,
}

impl<'a> Reader<'a> {
    fn next(&mut self) -> Answer<&'a str> {
        let s = self.tokens.next().ok_or_else(|| format!("end {}", self.at))?;
        self.at += 1;
        Ok(s)
    }
    fn num(&mut self, hi: usize) -> Answer<usize> {
        let i = self.at;
        let s = self.next()?;
        if !s.bytes().all(|c| c.is_ascii_digit()) {
            return Err(format!("digit {i}"));
        }
        let n = s.parse().map_err(|_| format!("overflow {i}"))?;
        if !(1..=hi).contains(&n) {
            return Err(format!("range {i}"));
        }
        Ok(n)
    }
    fn row(&mut self, width: usize) -> Answer<Pixels> {
        let i = self.at;
        let s = self.next()?;
        if s.len() != width {
            return Err(format!("width {i}"));
        }
        s.bytes().map(|c| match c {
            b'0'..=b'3' => Ok(c-b'0'),
            _ => Err(format!("pixel {i}")),
        }).collect()
    }
}

fn digits(p: &[u8]) -> String {
    p.iter().map(|x| (x+48) as char).collect()
}

fn solve(line: &str) -> Answer<String> {
    let mut r = Reader { tokens: line.split_whitespace(), at: 0 };
    let op = r.next()?;
    if op == "tiny" {
        let mut out = String::from("cost ");
        for _ in 0..r.num(1000)? {
            let frames: Vec<_> = r.next()?.as_bytes().chunks(2)
                .map(|row| row.iter().map(|x| vec![x-48;4]).collect()).collect();
            let plan = schedule(&index(&frames,2,2)?,2,true);
            out += &loads(&plan).to_string();
        }
        return Ok(out);
    }
    let s = r.num(usize::MAX)?;
    if ![2,8].contains(&s) { return Err("side 1".into()); }
    let w = r.num(64)?;
    let h = r.num(64)?;
    let k = r.num(64)?;
    let n = r.num(256)?;
    if w*h > 1024 { return Err("cells 3".into()); }
    if w*h*n > 8192 || w*h*n*s*s > 65536 || w*h*n*k*n > 4000000 {
        return Err("work 5".into());
    }
    let mut frames = vec![vec![vec![]; w*h]; n];
    for frame in &mut frames {
        for y in 0..s*h {
            for (x, &v) in r.row(s*w)?.iter().enumerate() {
                frame[y/s*w+x/s].push(v);
            }
        }
    }
    if op == "pack" || op == "mix" {
        let mut out = String::from("bytes");
        for t in frames.iter().flatten() {
            out += &format!(" {}", hex(&encode(t,s)));
        }
        if op == "mix" {
            let side = 10-s;
            let mut t = vec![];
            for _ in 0..side { t.extend(r.row(side)?); }
            out += &format!(" {}", hex(&encode(&t,side)));
        }
        if r.tokens.next().is_some() { return Err(format!("extra {}", r.at)); }
        return Ok(out);
    }
    if r.tokens.next().is_some() { return Err(format!("extra {}", r.at)); }
    if op == "grid" {
        let mut out = String::from("tiles");
        for tile in frames.iter().flatten() {
            out += " ";
            out += &digits(tile);
        }
        return Ok(out);
    }
    if op == "flip" {
        let mut out = String::from("flips");
        for p in frames.iter().flatten() {
            let (v,f) = canonical(p,s);
            out += &format!(" {} {f} {}",hex(&v),digits(p));
        }
        return Ok(out);
    }
    let book = index(&frames,s,k)?;
    if op == "share" {
        let mut out = String::from("dict");
        for word in &book.dict { out += &format!(" {}",hex(word)); }
        for (ids,need) in book.frames.iter().zip(&book.needs) {
            out += " need";
            for id in need { out += &format!(" {id}"); }
            out += " cells";
            for (id,f) in ids { out += &format!(" {id} {f}"); }
        }
        return Ok(out);
    }
    if op == "lowest" { return Ok(describe(&schedule(&book,k,false))); }
    if op == "best" { return Ok(describe(&schedule(&book,k,true))); }
    Err("verb 0".into())
}

fn main() {
    for line in io::stdin().lock().lines() {
        let line = line.unwrap();
        if line.len() > 524288 { println!("err bytes 524288"); break; }
        println!("{}", solve(&line).unwrap_or_else(|e| format!("err {e}")));
    }
}

fn encode(p: &[u8], s: usize) -> Vec<u8> {
    let mut v = vec![0;2*s];
    for (i,value) in p.iter().enumerate() {
        for b in 0..2 {
            if value & (1<<b) != 0 { v[b*s+i/s] |= 128 >> (i%s); }
        }
    }
    v
}

fn hex(v: &[u8]) -> String {
    v.iter().map(|x| format!("{x:02x}")).collect()
}

fn reflect(p: &[u8], s: usize, f: usize) -> Pixels {
    let mut result = p.to_vec();
    if f&1 != 0 { result.chunks_mut(s).for_each(|row| row.reverse()); }
    if f&2 != 0 {
        for y in 0..s/2 {
            for x in 0..s { result.swap(y*s+x,(s-y-1)*s+x); }
        }
    }
    result
}

fn canonical(p: &[u8], s: usize) -> (Vec<u8>,usize) {
    (0..4).map(|f| (encode(&reflect(p,s,f),s),f)).min().unwrap()
}

struct Book {
    dict: Vec<Vec<u8>>,
    frames: Vec<Vec<(usize,usize)>>,
    needs: Vec<Vec<usize>>,
}

fn index(frames: &[Vec<Pixels>], s: usize, k: usize) -> Answer<Book> {
    use std::collections::BTreeSet;
    let mut words = BTreeSet::new();
    for tile in frames.iter().flatten() {
        words.insert(canonical(tile,s).0);
    }
    let dict: Vec<_> = words.into_iter().collect();
    let mut ids = vec![];
    let mut needs = vec![];
    for (t, frame) in frames.iter().enumerate() {
        let mut row = vec![];
        let mut seen = BTreeSet::new();
        for tile in frame {
            let (key,f) = canonical(tile,s);
            let id = dict.binary_search(&key).unwrap();
            row.push((id,f));
            seen.insert(id);
        }
        if seen.len()>k { return Err(format!("capacity {t} {} {k}",seen.len())); }
        needs.push(seen.into_iter().collect());
        ids.push(row);
    }
    Ok(Book { dict, frames: ids, needs })
}

type Pair = (usize,usize);
type Plan = Vec<(Vec<Pair>,Vec<Pair>)>;

fn schedule(book: &Book, k: usize, ahead: bool) -> Plan {
    let mut slots = vec![None; k];
    let mut steps = vec![];
    for (t,need) in book.needs.iter().enumerate() {
        let mut writes = vec![];
        for &id in need {
            if slots.contains(&Some(id)) { continue; }
            let slot = slots.iter().position(Option::is_none).unwrap_or_else(|| {
                let mut eligible = (0..k).filter(|&i| !need.contains(&slots[i].unwrap()));
                if !ahead { return eligible.next().unwrap(); }
                eligible.rev().max_by_key(|&i| {
                    book.needs[t+1..].iter().position(|row| row.contains(&slots[i].unwrap()))
                        .unwrap_or(usize::MAX)
                }).unwrap()
            });
            slots[slot] = Some(id);
            writes.push((slot,id));
        }
        let draw = book.frames[t].iter().map(|&(id,f)| {
            (slots.iter().position(|&x| x==Some(id)).unwrap(),f)
        }).collect();
        steps.push((writes,draw));
    }
    steps
}

fn loads(plan: &Plan) -> usize {
    plan.iter().map(|(w,_)| w.len()).sum()
}

fn describe(plan: &Plan) -> String {
    let mut out = format!("loads {}",loads(plan));
    for (writes,draw) in plan {
        out += " load";
        for (a,b) in writes { out += &format!(" {a} {b}"); }
        out += " draw";
        for (a,b) in draw { out += &format!(" {a} {b}"); }
    }
    out
}
