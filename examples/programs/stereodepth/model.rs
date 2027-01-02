// Independent scoped Rust witness. Geometry and samples use row-major indexing.
mod bench;
mod slots;
mod stream;
use std::fmt::Write;
use std::io::{self, BufRead};

type Reply<T> = Result<T, (usize, &'static str)>;

struct Fields<'a> {
    values: Vec<&'a str>,
    pos: usize,
}

impl Fields<'_> {
    fn get(&mut self, low: usize, high: usize, kind: &'static str) -> Reply<usize> {
        self.pos += 1;
        let s = *self.values.get(self.pos - 1).ok_or((self.pos, "missing"))?;
        if !s.bytes().all(|x| x.is_ascii_digit()) {
            return Err((self.pos, "number"));
        }
        let n: usize = s.parse().map_err(|_| (self.pos, "number"))?;
        if n > 999999999 {
            return Err((self.pos, "number"));
        }
        if n < low || n > high {
            return Err((self.pos, kind));
        }
        Ok(n)
    }
}

struct Pair {
    w: usize,
    h: usize,
    d: usize,
    r: usize,
    margin: usize,
    images: [Vec<u8>; 2],
}

impl Pair {
    fn centers(&self, side: usize, x: usize, y: usize) -> Vec<(usize, usize)> {
        let inside = |i: usize, n: usize| i >= self.r && i + self.r < n;
        let mut legal = vec![];
        if inside(x, self.w) && inside(y, self.h) {
            for shift in 0..=self.d {
                let j = if side == 1 {
                    Some(x + shift)
                } else {
                    x.checked_sub(shift)
                };
                if let Some(q) = j.filter(|&q| inside(q, self.w)) {
                    legal.push((shift, q));
                }
            }
        }
        legal
    }
}

type Scores = Vec<(usize, usize)>; // cost, shift in ascending shift order

fn top(scores: &Scores) -> String {
    let mut sorted = scores.clone();
    sorted.sort();
    let item = |i: usize| {
        sorted
            .get(i)
            .map_or("-".to_string(), |(c, d)| format!("{d}@{c}"))
    };
    format!("{} {}", item(0), item(1))
}

impl Pair {
    fn samples(&self, side: usize, x: usize, y: usize) -> impl Iterator<Item = u8> + '_ {
        (y - self.r..=y + self.r).flat_map(move |row| {
            let center = row * self.w + x;
            self.images[side][center - self.r..=center + self.r]
                .iter()
                .copied()
        })
    }

    fn scores(&self, side: usize, x: usize, y: usize) -> Scores {
        self.centers(side, x, y)
            .into_iter()
            .map(|(d, q)| {
                let a = self.samples(side, x, y);
                let b = self.samples(1 - side, q, y);
                (a.zip(b).map(|(i, j)| i.abs_diff(j) as usize).sum(), d)
            })
            .collect()
    }

    fn inspect(&self, side: usize, x: usize, y: usize, out: &mut String) {
        let scores = self.scores(side, x, y);
        if scores.is_empty() {
            out.push_str("border\n");
            return;
        }
        for &(cost, d) in &scores {
            let q = if side == 1 { x + d } else { x - d };
            let a: Vec<_> = self.samples(side, x, y).collect();
            let b: Vec<_> = self.samples(1 - side, q, y).collect();
            writeln!(
                out,
                "{d} {cost} {q} {y} {} {} {} {}",
                a[0],
                b[0],
                a.last().unwrap(),
                b.last().unwrap()
            )
            .unwrap();
        }
        writeln!(out, "{}", top(&scores)).unwrap();
    }
}

fn choose(scores: &Scores, margin: usize) -> Result<usize, char> {
    let mut ranked = scores.clone();
    ranked.sort();
    match ranked.as_slice() {
        [] => Err('B'),
        [a, b, ..] if a.0 + margin > b.0 => Err('A'),
        [a, ..] => Ok(a.1),
    }
}

fn decision(result: Result<usize, char>) -> String {
    match result {
        Ok(d) => d.to_string(),
        Err(c) => c.to_string(),
    }
}

type Tables = [Vec<Scores>; 2];

impl Pair {
    fn direction(&self, side: usize) -> Vec<Scores> {
        let mut values = vec![];
        for y in 0..self.h {
            for x in 0..self.w {
                values.push(self.scores(side, x, y));
            }
        }
        values
    }

    fn scan(&self) -> Tables {
        std::thread::scope(|scope| {
            let left = scope.spawn(|| self.direction(0));
            let right = self.direction(1);
            [left.join().unwrap(), right]
        })
    }

    fn winners(&self, scores: &Tables, out: &mut String) {
        for (name, cells) in ["L", "R"].iter().zip(scores) {
            for (i, entries) in cells.iter().enumerate() {
                writeln!(
                    out,
                    "{name} {} {} {} {}",
                    i % self.w,
                    i / self.w,
                    top(entries),
                    decision(choose(entries, self.margin))
                )
                .unwrap();
            }
        }
    }
}

impl Pair {
    fn mutual(&self, scores: &Tables, out: &mut String) {
        let mut histogram = vec![0; self.d + 1];
        let mut counts = [0; 5];
        for y in 0..self.h {
            write!(out, "row {y}").unwrap();
            for i in y * self.w..(y + 1) * self.w {
                let choice = choose(&scores[0][i], self.margin).and_then(|d| {
                    match choose(&scores[1][i - d], self.margin) {
                        Ok(back) if d == back => Ok(d),
                        Ok(_) => Err('D'),
                        Err(_) => Err('R'),
                    }
                });
                match choice {
                    Ok(d) => {
                        histogram[d] += 1;
                        counts[4] += 1;
                    }
                    Err(c) => counts["BARD".find(c).unwrap()] += 1,
                }
                write!(out, " {}", decision(choice)).unwrap();
            }
            out.push('\n');
        }
        writeln!(
            out,
            "counts {} {} {} {} {}\nhist {histogram:?}",
            counts[0], counts[1], counts[2], counts[3], counts[4]
        )
        .unwrap();
    }
}

impl Pair {
    fn report(&self, scores: &Tables, out: &mut String) {
        for y in 0..self.h {
            for (name, cells) in ["L", "R"].iter().zip(scores) {
                for x in 0..self.w {
                    write!(out, "costs {name} {x} {y}").unwrap();
                    for &(cost, d) in &cells[y * self.w + x] {
                        write!(out, " {d}@{cost}").unwrap();
                    }
                    out.push('\n');
                }
            }
        }
        self.winners(scores, out);
        self.mutual(scores, out);
    }
}

fn solve(line: &str) -> Reply<String> {
    if line.len() > 65536 {
        return Err((0, "bytes"));
    }
    let mut fields = Fields {
        values: line.split(' ').filter(|x| !x.is_empty()).collect(),
        pos: 0,
    };
    let mode = fields.get(1, 13, "mode")?;
    if mode == 12 {
        return Err((1, "mode"));
    }
    let id = fields.get(0, 999999999, "id")?;
    let w = fields.get(1, 256, "width")?;
    let h = fields.get(1, 256, "height")?;
    if w * h > 4096 {
        return Err((4, "pixels"));
    }
    let d = fields.get(0, 31.min(w - 1), "shift")?;
    if w * h * (d + 1) > 32768 {
        return Err((5, "cells"));
    }
    let r = fields.get(0, 7.min((w.min(h) - 1) / 2), "radius")?;
    let margin = fields.get(1, 999999999, "margin")?;
    let (side, x, y) = if mode >= 2 && mode <= 4 {
        (
            fields.get(0, 1, "direction")?,
            fields.get(0, w - 1, "x")?,
            fields.get(0, h - 1, "y")?,
        )
    } else {
        (0, 0, 0)
    };
    let variant = if mode == 11 {
        fields.get(0, 2, "variant")?
    } else {
        0
    };
    let mut p = Pair {
        w,
        h,
        d,
        r,
        margin,
        images: [vec![], vec![]],
    };
    if (8..=10).contains(&mode) || mode == 13 {
        return stream::read(&mut fields, &mut p, mode);
    }
    for _ in 0..h {
        for row in &mut p.images {
            for _ in 0..w {
                row.push(fields.get(0, 255, "sample")? as u8);
            }
        }
    }
    if fields.pos != fields.values.len() {
        return Err((fields.pos + 1, "extra"));
    }
    let mut out = String::new();
    if mode == 1 {
        writeln!(
            out,
            "pair {id} {w} {h} {d} {r} {margin}\nL {:?}\nR {:?}",
            p.images[0], p.images[1]
        )
        .unwrap();
    }
    if mode == 2 {
        let legal = p.centers(side, x, y);
        if legal.is_empty() {
            out.push_str("border\n");
        }
        for (d, q) in legal {
            writeln!(out, "{d} {q} {y}").unwrap();
        }
    }
    if mode == 3 {
        let legal = p.centers(side, x, y);
        for n in 0..=legal.len() {
            let tail = legal.iter().skip(n);
            writeln!(out, "{n} {} {}", tail.len(), tail.count()).unwrap();
        }
    }
    if mode == 4 {
        p.inspect(side, x, y, &mut out);
    }
    if mode == 5 {
        p.winners(&p.scan(), &mut out);
    }
    if mode == 6 {
        p.mutual(&p.scan(), &mut out);
    }
    if mode == 7 {
        p.report(&p.scan(), &mut out);
    }
    if mode == 11 {
        bench::describe(
            &p,
            variant,
            &mut out,
            std::env::args().nth(1).as_deref() == Some("--profile"),
        );
    }
    Ok(out)
}

fn main() {
    for line in io::stdin().lock().split(b'\n') {
        match solve(&String::from_utf8_lossy(&line.unwrap())) {
            Ok(text) => print!("{text}"),
            Err((i, kind)) => println!("error {i} {kind}"),
        }
        println!(".");
    }
}
