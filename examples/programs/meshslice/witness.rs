// Independent OBJ reader. Keep the witness on the same external wire format.
use std::fmt::Write;
use std::io::{self, Read};
type P = [i64; 3];
type Tri = [usize; 3];
type Error = (usize, &'static str);
type Model = (Vec<P>, Vec<(usize, Tri)>);
fn parse(source: &str) -> Result<Model, Error> {
    let mut points: Vec<P> = vec![];
    let mut triangles = vec![];
    for (line, raw) in source.lines().enumerate() {
        let n = line + 1;
        let fields: Vec<_> = raw.split('#').next().unwrap().split_whitespace().collect();
        if fields.is_empty() {
            continue;
        }
        if !matches!(fields[0], "v" | "f") {
            return Err((n, "record"));
        }
        if fields.len() != 4 {
            return Err((n, "arity"));
        }
        let number = |i: usize| fields[i].parse::<i64>().map_err(|_| (n, "integer"));
        match fields[0] {
            "v" => {
                if points.len() >= 512 {
                    return Err((n, "vertex-limit"));
                }
                let mut p = [0; 3];
                for i in 0..3 {
                    p[i] = number(i + 1)?;
                    if !(-64..=64).contains(&p[i]) {
                        return Err((n, "coordinate"));
                    }
                }
                points.push(p);
            }
            _ => {
                if triangles.len() >= 1024 {
                    return Err((n, "face-limit"));
                }
                let mut idx = [0; 3];
                for i in 0..3 {
                    let id = number(i + 1)?;
                    if !(1..=points.len() as i64).contains(&id) {
                        return Err((n, "reference"));
                    }
                    idx[i] = id as usize - 1;
                }
                let mut sorted = idx;
                sorted.sort();
                if sorted.windows(2).any(|w| w[0] == w[1]) {
                    return Err((n, "repeated-index"));
                }
                let [a, b, c] = idx.map(|i| points[i]);
                let area = (0..3).any(|i| {
                    let j = (i + 1) % 3;
                    a[i] * (b[j] - c[j]) + b[i] * (c[j] - a[j]) + c[i] * (a[j] - b[j]) != 0
                });
                if !area {
                    return Err((n, "zero-area"));
                }
                triangles.push((n, idx));
            }
        }
    }
    if triangles.is_empty() {
        return Err((0, "no-faces"));
    }
    Ok((points, triangles))
}
fn request(block: &str) -> Result<String, Error> {
    let (command, source) = block.split_once('\n').ok_or((0, "header"))?;
    let words = command.split_whitespace().collect::<Vec<_>>();
    let [mode, k, count] = words.as_slice() else {
        return Err((0, "header"));
    };
    let k = k.parse::<i64>().map_err(|_| (0, "layers"))?;
    let count = count.parse::<i64>().map_err(|_| (0, "layers"))?;
    if !(-64..64).contains(&k) || !(1..=64).contains(&count) || k + count > 64 {
        return Err((0, "layers"));
    }
    let (p, f) = parse(source)?;
    if *mode != "model" {
        return Err((0, "mode"));
    }
    let mut out = format!("model {} {}\n", p.len(), f.len());
    for [x, y, z] in p {
        writeln!(out, "v {x} {y} {z}").unwrap()
    }
    for (n, [i, j, k]) in f {
        writeln!(out, "f {n} {} {} {}", i + 1, j + 1, k + 1).unwrap()
    }
    Ok(out)
}
fn main() {
    let mut s = String::new();
    io::stdin().read_to_string(&mut s).unwrap();
    for block in s.split("\n%%\n") {
        match request(block) {
            Ok(text) => print!("{text}"),
            Err((n, msg)) => println!("error {n} {msg}"),
        }
        println!(".");
    }
}
