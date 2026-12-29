// Independent scoped Rust witness. Geometry and samples use row-major indexing.
use std::io::{self, BufRead};
use std::fmt::Write;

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
        if n > 999999999 { return Err((self.pos, "number")); }
        if n < low || n > high { return Err((self.pos, kind)); }
        Ok(n)
    }
}

struct Pair {
    w: usize, h: usize, d: usize, r: usize, margin: usize,
    images: [Vec<u8>; 2],
}

impl Pair {
    fn centers(&self, side: usize, x: usize, y: usize) -> Vec<(usize, usize)> {
        let inside = |i: usize, n: usize| i >= self.r && i + self.r < n;
        let mut legal = vec![];
        if inside(x, self.w) && inside(y, self.h) {
            for shift in 0..=self.d {
                let j = if side == 1 { Some(x + shift) } else { x.checked_sub(shift) };
                if let Some(q) = j.filter(|&q| inside(q, self.w)) {
                    legal.push((shift, q));
                }
            }
        }
        legal
    }
}

fn solve(line: &str) -> Reply<String> {
    if line.len() > 65536 { return Err((0, "bytes")); }
    let mut fields = Fields { values: line.split(' ').filter(|x| !x.is_empty()).collect(), pos: 0 };
    let mode = fields.get(1, 3, "mode")?;
    let id = fields.get(0, 999999999, "id")?;
    let w = fields.get(1, 256, "width")?;
    let h = fields.get(1, 256, "height")?;
    if w*h > 4096 { return Err((4, "pixels")); }
    let d = fields.get(0, 31.min(w-1), "shift")?;
    if w*h*(d+1) > 32768 { return Err((5, "cells")); }
    let r = fields.get(0, 7.min((w.min(h)-1)/2), "radius")?;
    let margin = fields.get(1, 999999999, "margin")?;
    let (side, x, y) = if mode == 2 || mode == 3 {
        (fields.get(0, 1, "direction")?, fields.get(0, w-1, "x")?, fields.get(0, h-1, "y")?)
    } else { (0, 0, 0) };
    let mut p = Pair { w, h, d, r, margin, images: [vec![], vec![]] };
    for _ in 0..h {
        for row in &mut p.images {
            for _ in 0..w {
                row.push(fields.get(0, 255, "sample")? as u8);
            }
        }
    }
    if fields.pos != fields.values.len() { return Err((fields.pos+1, "extra")); }
    let mut out = String::new();
    if mode == 1 {
        writeln!(out, "pair {id} {w} {h} {d} {r} {margin}\nL {:?}\nR {:?}", p.images[0], p.images[1]).unwrap();
    }
    if mode == 2 {
        let legal = p.centers(side, x, y);
        if legal.is_empty() { out.push_str("border\n"); }
        for (d,q) in legal { writeln!(out, "{d} {q} {y}").unwrap(); }
    }
    if mode == 3 {
        let legal = p.centers(side, x, y);
        for n in 0..=legal.len() {
            let tail = legal.iter().skip(n);
            writeln!(out, "{n} {} {}", tail.len(), tail.count()).unwrap();
        }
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
