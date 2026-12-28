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
    if data.starts_with(b"GP1") {
        page(&data);
        return;
    }
    let mut b = &data[..];
    while b.len() >= 2 {
        let n = u16::from_le_bytes([b[0], b[1]]) as usize;
        match parse(&b[2..2 + n]) {
            Ok(f) => {
                fields(&f);
                lines(&f); // stage 3
                transforms(&f); // stage 4
                areas(&f); // stage 5
                trace(&f); // stage 6
                pens(&f); // stage 7
                breaks(&f); // stage 8
                composite(&f); // stage 9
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
// Clip each polygon independently against a pixel. The fixture's only
// same-winding overlap is two rectangles, whose intersection is subtracted.
#[derive(Copy, Clone, PartialEq, Eq)]
struct R(i128, i128);
fn rat(n: i128, d: i128) -> R {
    assert_ne!(d, 0);
    let (mut a, mut b) = (n.abs(), d.abs());
    while b != 0 {
        (a, b) = (b, a % b)
    }
    let g = a * d.signum();
    R(n / g, d / g)
}
impl std::ops::Add for R {
    type Output = R;
    fn add(self, r: R) -> R {
        rat(self.0 * r.1 + self.1 * r.0, self.1 * r.1)
    }
}
impl std::ops::Sub for R {
    type Output = R;
    fn sub(self, r: R) -> R {
        self + R(-r.0, r.1)
    }
}
impl std::ops::Mul for R {
    type Output = R;
    fn mul(self, r: R) -> R {
        rat(self.0 * r.0, self.1 * r.1)
    }
}
impl std::ops::Div for R {
    type Output = R;
    fn div(self, r: R) -> R {
        rat(self.0 * r.1, self.1 * r.0)
    }
}
fn r(x: i32) -> R {
    R(x as i128, 1)
}
fn area(points: &[P], x: i32, y: i32) -> R {
    let mut poly: Vec<_> = points.iter().map(|&(u, v)| [r(u), r(v)]).collect();
    for (axis, pos, sign) in [(0, x, 1), (0, x + 64, -1), (1, y, 1), (1, y + 64, -1)] {
        let old = std::mem::take(&mut poly);
        for (a, b) in old.iter().zip(old.iter().cycle().skip(1)) {
            let d = a[axis] - r(pos);
            let e = b[axis] - r(pos);
            if d.0 * sign >= 0 {
                poly.push(*a)
            }
            if d.0.signum() * e.0.signum() < 0 {
                let t = d / (d - e);
                poly.push([a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])]);
            }
        }
    }
    poly.iter()
        .zip(poly.iter().cycle().skip(1))
        .fold(r(0), |s, (a, b)| s + a[0] * b[1] - a[1] * b[0])
        / r(2)
}
fn bitmap(f: &Face, id: usize, size: i32, phase: i32, w: usize, h: usize) -> Vec<u8> {
    let project = |(x, y): P| {
        (
            rounded((x * size) as i64, 8) + phase,
            rounded((y * size) as i64, 8),
        )
    };
    let mut contours = vec![];
    let mut poly = vec![];
    for (a, b) in flatten(f.shapes[id].1) {
        poly.push(project(a));
        if poly.first() == Some(&project(b)) {
            contours.push(std::mem::take(&mut poly));
        }
    }
    if id == 3 {
        contours.push(
            [(128, 64), (128, 192), (192, 192), (192, 64)]
                .map(project)
                .to_vec(),
        );
    }
    (0..h * w)
        .map(|i| {
            let s = contours.iter().fold(r(0), |s, p| {
                s + area(p, 64 * (i % w) as i32, 64 * (i / w) as i32)
            });
            let c = s * r(255) / r(4096);
            ((c.0 * 2 + c.1) / (c.1 * 2)) as u8
        })
        .collect()
}
fn areas(f: &Face) {
    println!("MASK");
    for (i, (a, _)) in f.shapes.iter().enumerate() {
        std::io::stdout()
            .write_all(&bitmap(f, i, 8, 0, *a as usize, 6))
            .unwrap()
    }
}
fn actual(f: &Face, id: usize, size: i32, phase: i32) -> (usize, usize, Vec<u8>) {
    let (mut w, mut h) = (0, 0);
    for ((x, y), _) in flatten(f.shapes[id].1) {
        w = w.max((rounded((x * size) as i64, 8) + phase + 63) as usize / 64);
        h = h.max((rounded((y * size) as i64, 8) + 63) as usize / 64);
    }
    (w, h, bitmap(f, id, size, phase, w, h))
}
fn trace(f: &Face) {
    let mut lru: Vec<((usize, i32, i32), usize)> = vec![];
    let mut saved = vec![];
    for (clock, k) in [
        (1, 8, 0),
        (2, 9, 0),
        (1, 8, 0),
        (1, 8, 17),
        (1, 9, 17),
        (1, 8, 17),
        (3, 11, 31),
    ]
    .into_iter()
    .enumerate()
    {
        let gen = if let Some(i) = lru.iter().position(|(key, _)| *key == k) {
            println!("H");
            lru.remove(i).1
        } else {
            if lru.len() == 2 {
                let ((a, b, c), _) = lru.remove(0);
                println!("E {a} {b} {c}")
            } else {
                println!("M")
            }
            clock
        };
        lru.push((k, gen));
        saved.push(gen);
        for g in &saved {
            print!(
                "{}",
                if lru.iter().any(|(_, n)| n == g) {
                    "+"
                } else {
                    "-"
                }
            )
        }
        std::io::stdout()
            .write_all(&actual(f, k.0, k.1, k.2).2)
            .unwrap();
    }
}
fn shape(f: &Face, size: i32, track: i32, text: &[u8]) -> Vec<(usize, i32, i32)> {
    let mut prev = None;
    let mut pen = 0;
    text.iter()
        .map(|&ch| {
            let g = f
                .chars
                .chunks(2)
                .find(|p| p[0] == ch)
                .map_or(0, |p| p[1] as usize);
            if let Some(pair) = f
                .kern
                .chunks(3)
                .find(|p| Some(p[0]) == prev && p[1] as usize == g)
            {
                pen += (pair[2] as i32 - 16) * size * 8;
            }
            let x = pen;
            pen += f.shapes[g].0 * size * 8 + if ch == 32 { 0 } else { track };
            prev = Some(g as u8);
            (g, x, pen)
        })
        .collect()
}
fn pens(f: &Face) {
    for size in [7, 10, 13] {
        for (id, x, end) in shape(f, size, 3, b"AVAO V?B") {
            println!(
                "P {id} {x} {end} {} {}",
                (x - 13).div_euclid(64),
                (x - 13).rem_euclid(64)
            )
        }
    }
}
type Positions = Vec<(usize, i32, i32)>;
struct Row<'a> {
    start: usize,
    text: &'a [u8],
    offset: i32,
    last: bool,
    width: i32,
    items: Positions,
}
fn wrap<'a>(f: &Face, size: i32, track: i32, text: &'a [u8], limit: i32, mode: u8) -> Vec<Row<'a>> {
    let mut result = vec![];
    let mut begin = 0;
    for part in text.split(|&c| c == 10) {
        let mut pos = 0;
        loop {
            while part.get(pos) == Some(&32) {
                pos += 1;
            }
            let src = &part[pos..];
            let all = shape(f, size, track, src);
            let mut len = all.iter().take_while(|p| p.2 <= limit).count();
            if len < src.len() {
                len = src[..=len]
                    .iter()
                    .rposition(|&c| c == 32)
                    .unwrap_or(len)
                    .max(1);
            }
            while len > 0 && src[len - 1] == 32 {
                len -= 1
            }
            let last = src[len..].iter().all(|&c| c == 32);
            let line = &src[..len];
            let mut items = all[..len].to_vec();
            let mut width = items.last().map_or(0, |p| p.2);
            let space = limit - width;
            let offset = match mode {
                1 => space,
                2 => space / 2,
                _ => 0,
            };
            if mode == 3 && !last && space > 0 {
                let n = line.iter().filter(|&&c| c == 32).count() as i32;
                if n > 0 {
                    let mut seen = 0;
                    for (c, p) in line.iter().zip(&mut items) {
                        p.1 += seen * (space / n) + seen.min(space % n);
                        seen += i32::from(*c == 32);
                        p.2 += seen * (space / n) + seen.min(space % n);
                    }
                    width = limit;
                }
            }
            result.push(Row {
                start: begin + pos,
                text: line,
                offset,
                last,
                width,
                items,
            });
            if last {
                break;
            }
            pos += len;
        }
        begin += part.len() + 1;
    }
    result
}
fn breaks(f: &Face) {
    for n in 0..4 {
        for row in wrap(f, 8, 1, b"  A V B   AVAVAVAV  O\n\nV A  ", 28 * 64, n) {
            print!(
                "W {} {} {} {} {}",
                row.start,
                row.offset,
                row.width,
                row.last,
                std::str::from_utf8(row.text).unwrap()
            );
            for (_, x, _) in row.items {
                print!(" {x}")
            }
            println!()
        }
    }
}
fn stamp(
    dst: &mut [u8],
    stride: usize,
    src: &(usize, usize, Vec<u8>),
    x: i32,
    y: i32,
    grey: i32,
    opacity: i32,
) {
    for (i, p) in src.2.iter().enumerate() {
        let sx = x + (i % src.0) as i32;
        let sy = y + (i / src.0) as i32;
        if sx >= 0 && sy >= 0 && sx < stride as i32 && sy < (dst.len() / stride) as i32 {
            let v = &mut dst[sy as usize * stride + sx as usize];
            let change = rounded(
                (grey - *v as i32) as i64 * opacity as i64 * (*p as i64),
                65025,
            );
            *v = (*v as i32 + change) as u8;
        }
    }
}
fn composite(f: &Face) {
    let mut dst = vec![213; 63];
    let src = actual(f, 2, 9, 25);
    for (x, y) in [(-3, -4), (5, -3), (-2, 3), (6, 4), (1, 0), (-20, 0)] {
        stamp(&mut dst, 9, &src, x, y, 17, 183);
    }
    stamp(&mut dst, 9, &src, 0, 1, 255, 71);
    std::io::stdout().write_all(&dst).unwrap()
}
fn page(b: &[u8]) {
    let word = |i: usize| u16::from_le_bytes([b[i], b[i + 1]]) as usize;
    let (w, h) = (word(3), word(5));
    let mut dst = vec![b[7]; w * h];
    let mut pos = 11 + word(9);
    let f = parse(&b[11..pos]).unwrap();
    for _ in 0..b[8] {
        let x = word(pos) as i16 as i32;
        let mut y = word(pos + 2) as i16 as i32;
        let measure = word(pos + 4) as i32 * 64;
        let size = b[pos + 6] as i32;
        let n = word(pos + 12);
        let text = &b[pos + 14..pos + 14 + n];
        for line in wrap(&f, size, b[pos + 8] as i32, text, measure, b[pos + 9]) {
            for (id, pen, _) in line.items {
                let origin = pen + line.offset;
                let mask = actual(&f, id, size, origin.rem_euclid(64));
                stamp(
                    &mut dst,
                    w,
                    &mask,
                    x + origin.div_euclid(64),
                    y,
                    b[pos + 10] as i32,
                    b[pos + 11] as i32,
                );
            }
            y += b[pos + 7] as i32;
        }
        pos += 14 + n;
    }
    print!("P5\n{w} {h}\n255\n");
    std::io::stdout().write_all(&dst).unwrap();
}
