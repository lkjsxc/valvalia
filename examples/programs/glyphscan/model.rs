// Independent reference for the GS1 fixtures.
use std::io::{Read, Write};
struct Face<'a> {
    chars: &'a [u8],
    shapes: Vec<(i32, &'a [u8])>,
    kern: &'a [u8],
}
fn parse(b: &[u8]) -> Result<Face<'_>, (i32, usize)> {
    if b.len() < 10 {
        return Err((1, b.len()));
    }
    if !b.starts_with(b"GS1") {
        return Err((2, 0));
    }
    let u = |i: usize| u16::from_le_bytes([b[i], b[i + 1]]) as usize;
    let (n, g, k) = (b[3], u(6), u(8));
    if n == 0
        || u(4) != 10
        || !(10..=k).contains(&g)
        || k > b.len()
        || b.len() > 65535
        || g % 2 != 0
        || (b.len() - k) % 3 != 0
    {
        return Err((3, 4));
    }
    let chars = &b[10..g];
    let mut last = None;
    for (i, p) in chars.chunks(2).enumerate() {
        if p[1] >= n || last >= Some(p[0]) {
            return Err((4, 10 + 2 * i));
        }
        last = Some(p[0]);
    }
    let mut shapes = vec![];
    let mut i = g;
    for _ in 0..n {
        if i + 3 > k || !(1..=64).contains(&b[i]) || i + 3 + u(i + 1) > k {
            return Err((5, i));
        }
        let stop = i + 3 + u(i + 1);
        shapes.push((b[i] as i32, &b[i + 3..stop]));
        i += 3;
        while i < stop {
            if b[i] != 0 {
                return Err((6, i));
            }
            let mut first = true;
            loop {
                if i == stop {
                    return Err((6, i));
                }
                let size = match b[i] {
                    0 if first => 3,
                    1 => 3,
                    2 => 5,
                    3 => {
                        i += 1;
                        break;
                    }
                    _ => return Err((6, i)),
                };
                if i + size > stop {
                    return Err((6, i));
                }
                for j in i + 1..i + size {
                    if b[j] > 32 {
                        return Err((7, j));
                    }
                }
                first = false;
                i += size;
            }
        }
    }
    if i != k {
        return Err((5, i));
    }
    let mut prev = None;
    for (j, p) in b[k..].chunks(3).enumerate() {
        let key = (p[1], p[0]);
        if p[0] >= n || p[1] >= n || p[2] > 32 || prev >= Some(key) {
            return Err((8, k + j * 3));
        }
        prev = Some(key);
    }
    Ok(Face {
        chars,
        shapes,
        kern: &b[k..],
    })
}
fn fields(f: &Face) {
    for p in f.chars.chunks(2) {
        println!("map {} {}", p[0], p[1])
    }
    for (a, s) in &f.shapes {
        println!("glyph {} {}", a, s.len());
        std::io::stdout().write_all(s).unwrap();
    }
    for p in f.kern.chunks(3) {
        println!("pair {} {} {}", p[0], p[1], p[2] as i32 - 16)
    }
}
fn main() {
    let mut data = vec![];
    std::io::stdin().read_to_end(&mut data).unwrap();
    let mut b = &data[..];
    while b.len() >= 2 {
        let n = u16::from_le_bytes([b[0], b[1]]) as usize;
        match parse(&b[2..2 + n]) {
            Ok(f) => {
                fields(&f);
                lines(&f); // stage 3
                transforms(&f); // stage 4
            }
            Err((c, i)) => println!("error {c} {i}"),
        }
        b = &b[2 + n..];
    }
}
type P = (i32, i32);
type Line = (P, P);
fn flatten(bytes: &[u8]) -> Vec<Line> {
    let mut result = Vec::new();
    let mut b = bytes.iter().copied();
    let mut start = (0, 0);
    let mut a = start;
    while let Some(tag) = b.next() {
        let mut point = || (b.next().unwrap() as i32 * 64, b.next().unwrap() as i32 * 64);
        let c = if tag == 2 { Some(point()) } else { None };
        let z = if tag == 3 { start } else { point() };
        if tag == 0 {
            start = z
        } else if let Some(c) = c {
            let half = |t: i32| t / 2 + if t % 4 == 3 { 1 } else { 0 };
            let avg = |p: P, q: P| (half(p.0 + q.0), half(p.1 + q.1));
            let mut stack = vec![(a, c, z)];
            while let Some((x, y, z)) = stack.pop() {
                if (x.0 + z.0 - 2 * y.0).abs().max((x.1 + z.1 - 2 * y.1).abs()) <= 16 {
                    result.push((x, z));
                } else {
                    let (l, r) = (avg(x, y), avg(y, z));
                    let center = avg(l, r);
                    stack.extend([(center, r, z), (x, l, center)]);
                }
            }
        } else {
            result.push((a, z))
        }
        a = z;
    }
    result
}
fn lines(f: &Face) {
    for (_, g) in &f.shapes {
        for ((x, y), (u, v)) in flatten(g) {
            println!("L {x} {y} {u} {v}")
        }
    }
}
fn rounded(n: i64, d: i64) -> i32 {
    let q = n.div_euclid(d);
    let r = n.rem_euclid(d);
    (q + i64::from(2 * r > d || 2 * r == d && q % 2 != 0)) as i32
}
fn transforms(f: &Face) {
    let map = |(x, y): P| {
        (
            rounded((12 * x - y - 184) as i64, 8),
            rounded((3 * y + 82) as i64, 2),
        )
    };
    for (_, g) in &f.shapes {
        for (a, b) in flatten(g) {
            let ((x, y), (u, v)) = (map(a), map(b));
            println!("T {x} {y} {u} {v}")
        }
    }
}
