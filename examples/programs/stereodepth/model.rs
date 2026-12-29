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

fn solve(line: &str) -> Reply<String> {
    if line.len() > 65536 { return Err((0, "bytes")); }
    let mut fields = Fields { values: line.split(' ').filter(|x| !x.is_empty()).collect(), pos: 0 };
    let mode = fields.get(1, 1, "mode")?;
    let id = fields.get(0, 999999999, "id")?;
    let w = fields.get(1, 256, "width")?;
    let h = fields.get(1, 256, "height")?;
    if w*h > 4096 { return Err((4, "pixels")); }
    let d = fields.get(0, 31.min(w-1), "shift")?;
    if w*h*(d+1) > 32768 { return Err((5, "cells")); }
    let r = fields.get(0, 7.min((w.min(h)-1)/2), "radius")?;
    let margin = fields.get(1, 999999999, "margin")?;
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
