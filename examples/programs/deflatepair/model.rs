// Independent bit vector. The model only needs to accept the test vocabulary.
use std::io::{self, BufRead};
fn bytes(s: &str) -> Vec<u8> {
    (0..s.len() / 2)
        .map(|i| u8::from_str_radix(&s[2 * i..2 * i + 2], 16).unwrap())
        .collect()
}
fn hex(d: &[u8]) -> String {
    if d.is_empty() {
        return "-".into();
    }
    d.iter().map(|b| format!("{b:02x}")).collect()
}
fn pack(bits: &[u8]) -> Vec<u8> {
    bits.chunks(8)
        .map(|s| s.iter().rev().fold(0, |v, b| 2 * v + b))
        .collect()
}
fn reference(w: &[&str]) -> String {
    let d = bytes(w[1]);
    match w[0] {
        "store" => {
            let mut out = vec![];
            let mut rest = &d[..];
            loop {
                let n = rest.len().min(65535) as u16;
                out.push((rest.len() <= 65535) as u8);
                out.extend(n.to_le_bytes());
                out.extend((!n).to_le_bytes());
                out.extend(&rest[..n as usize]);
                rest = &rest[n as usize..];
                if rest.is_empty() {
                    break;
                }
            }
            hex(&out)
        }
        "unstore" => {
            let mut out = vec![];
            let mut i = 0;
            loop {
                let n = u16::from_le_bytes([d[i + 1], d[i + 2]]);
                if !n != u16::from_le_bytes([d[i + 3], d[i + 4]]) {
                    return format!("err complement {}", 8 * (i + 3));
                }
                out.extend(&d[i + 5..i + 5 + n as usize]);
                let last = d[i] & 1 != 0;
                i += 5 + n as usize;
                if last {
                    break;
                }
            }
            hex(&out)
        }
        "pack" => {
            let mut bits = vec![];
            let mut rows = d.chunks_exact(3);
            for r in &mut rows {
                let word = u16::from_le_bytes([r[1], r[2]]);
                for i in 0..r[0] {
                    bits.push(((word >> i) & 1) as u8);
                }
            }
            format!(
                "{} {} {}",
                hex(&pack(&bits)),
                bits.len(),
                hex(rows.remainder())
            )
        }
        "read" => {
            let mut pos = 0;
            let mut values = vec![];
            for width in bytes(w[2]) {
                let mut v = 0u16;
                for i in 0..width {
                    if pos >= 8 * d.len() {
                        return format!("err short {pos}");
                    }
                    v |= ((d[pos / 8] >> (pos % 8)) as u16 & 1) << i;
                    pos += 1;
                }
                values.extend(v.to_le_bytes());
            }
            format!("{} {pos} {}", hex(&values), hex(&d[(pos + 7) / 8..]))
        }
        "matches" => hex(&trace(&tokens(&d))),
        "expand" => {
            let mut out = d;
            let (n, dist): (usize, usize) = (w[2].parse().unwrap(), w[3].parse().unwrap());
            if dist == 0 || dist > out.len().min(32768) {
                return format!("err distance {}", out.len());
            }
            for _ in 0..n {
                out.push(out[out.len() - dist])
            }
            hex(&out)
        }
        "codes" => exercise(&d, &bytes(w[2])),
        "fixed" => fixed(&tokens(&d)),
        "fixed-trace" => fixed(
            &d.chunks_exact(4)
                .map(|r| {
                    (
                        r[0] as usize + 256 * r[1] as usize,
                        r[2] as usize + 256 * r[3] as usize,
                    )
                })
                .collect::<Vec<_>>(),
        ),
        "inflate" => hex(&inflate(&d).0),
        "inspect" => inspect(&d),
        "dynamic" => {
            let ts = tokens(&d);
            let (mut lit, dst) = weights(&ts);
            lit.extend(dst);
            format!("{} {}", hex(&lit), hex(&trace(&ts)))
        }
        "limit-tree" => hex(&huffman(
            d.chunks_exact(2)
                .map(|r| u16::from_le_bytes([r[0], r[1]]) as usize)
                .collect(),
            15,
        )),
        "cost" => costs(&d),
        "unzip" => unzip(&d, w[2].parse().unwrap(), w[3].parse().unwrap()),
        "zip" => hex(&d),
        "rows" => {
            let row: usize = w[2].parse().unwrap();
            hex(&d
                .chunks_exact(row)
                .flat_map(|x| std::iter::once(0).chain(x.iter().copied()))
                .collect::<Vec<_>>())
        }
        "pixels" => {
            let row: usize = w[2].parse().unwrap();
            let rows = inflate(&d[2..d.len() - 4]).0;
            assert_eq!(rows.len() % (row + 1), 0);
            let mut pixels = vec![];
            for r in rows.chunks_exact(row + 1) {
                assert_eq!(r[0], 0);
                pixels.extend(&r[1..]);
            }
            hex(&pixels)
        }
        _ => panic!(),
    }
}
fn main() {
    for line in io::stdin().lock().lines() {
        println!(
            "{}",
            reference(&line.unwrap().split_whitespace().collect::<Vec<_>>())
        );
    }
}

fn tokens(d: &[u8]) -> Vec<(usize, usize)> {
    let hash = |i: usize| (289 * d[i] as usize + 17 * d[i + 1] as usize + d[i + 2] as usize) % 4096;
    let mut result = vec![];
    let mut i = 0;
    while i < d.len() {
        let mut best = (d[i] as usize, 0);
        if i + 3 <= d.len() {
            for j in (i.saturating_sub(32768)..i)
                .rev()
                .filter(|&j| hash(j) == hash(i))
                .take(64)
            {
                let n = d[i..]
                    .iter()
                    .zip(&d[j..])
                    .take(258)
                    .take_while(|(a, b)| a == b)
                    .count();
                if n >= 3 && (best.1 == 0 || n > best.0) {
                    best = (n, i - j);
                }
            }
        }
        result.push(best);
        i += if best.1 == 0 { 1 } else { best.0 };
    }
    result
}
fn trace(ts: &[(usize, usize)]) -> Vec<u8> {
    ts.iter()
        .flat_map(|&(v, d)| [v as u16, d as u16])
        .flat_map(u16::to_le_bytes)
        .collect()
}

#[derive(Default)]
struct Node {
    child: [Option<Box<Node>>; 2],
    leaf: Option<usize>,
}
impl Node {
    fn read(&self, bits: &[u8], pos: &mut usize) -> usize {
        let mut node = self;
        while node.leaf.is_none() {
            let edge = bits[*pos] as usize;
            *pos += 1;
            node = node.child[edge].as_ref().unwrap();
        }
        node.leaf.unwrap()
    }
}
fn tree(lengths: &[u8]) -> Result<(Node, Vec<Vec<u8>>), String> {
    let mut root = Node::default();
    let mut codes = vec![vec![]; lengths.len()];
    let mut free = 0usize;
    let max = *lengths.iter().max().unwrap_or(&0);
    if let Some(i) = lengths.iter().position(|&n| n > 15) {
        return Err(format!("err width {i}"));
    }
    for n in 1..=max {
        for (sym, &width) in lengths.iter().enumerate().filter(|&(_, &w)| w == n) {
            if free >= 32768 {
                return Err(format!("err oversubscribed {n}"));
            }
            let mut node = &mut root;
            for shift in (15 - width..15).rev() {
                let edge = (free >> shift) & 1;
                codes[sym].push(edge as u8);
                node = node.child[edge].get_or_insert_with(Default::default);
            }
            node.leaf = Some(sym);
            free += 32768 >> width;
        }
    }
    if free != 32768 && max != 1 {
        return Err(format!("err incomplete {max}"));
    }
    Ok((root, codes))
}
fn exercise(lengths: &[u8], syms: &[u8]) -> String {
    let (root, codes) = match tree(lengths) {
        Ok(x) => x,
        Err(e) => return e,
    };
    let mut bits = vec![];
    for &s in syms {
        if codes.get(s as usize).map_or(true, Vec::is_empty) {
            return format!("err symbol {s}");
        }
        bits.extend_from_slice(&codes[s as usize]);
    }
    let mut pos = 0;
    let decoded = syms
        .iter()
        .map(|_| root.read(&bits, &mut pos) as u8)
        .collect::<Vec<_>>();
    format!("{} {pos} {}", hex(&pack(&bits)), hex(&decoded))
}

fn classes(dist: bool) -> Vec<(usize, usize)> {
    let mut base = if dist { 1 } else { 3 };
    (0..if dist { 30 } else { 29 })
        .map(|i: usize| {
            let extra = if dist {
                (i / 2).saturating_sub(1)
            } else {
                (i / 4).saturating_sub(1)
            };
            if !dist && i == 28 {
                return (258, 0);
            }
            let b = base;
            base += 1 << extra;
            (b, extra)
        })
        .collect()
}
fn put(b: &mut Vec<u8>, v: usize, n: usize) {
    b.extend((0..n).map(|i| ((v >> i) & 1) as u8));
}
fn fixed_lens() -> Vec<u8> {
    (0..288)
        .map(|s| match s {
            0..=143 => 8,
            144..=255 => 9,
            256..=279 => 7,
            _ => 8,
        })
        .collect()
}
fn fixed(ts: &[(usize, usize)]) -> String {
    let mut b = vec![1, 1, 0];
    let (_, lit) = tree(&fixed_lens()).unwrap();
    let (_, dist) = tree(&[5; 32]).unwrap();
    for &(v, d) in ts {
        if d == 0 {
            b.extend(&lit[v]);
            continue;
        }
        for (value, is_dist) in [(v, false), (d, true)] {
            let (i, (base, width)) = classes(is_dist)
                .into_iter()
                .enumerate()
                .rev()
                .find(|(_, x)| x.0 <= value)
                .unwrap();
            b.extend(if is_dist { &dist[i] } else { &lit[257 + i] });
            put(&mut b, value - base, width);
        }
    }
    b.extend(&lit[256]);
    format!("{} {}", hex(&pack(&b)), b.len())
}
fn get(bits: &[u8], pos: &mut usize, n: usize) -> usize {
    *pos += n;
    bits[*pos - n..*pos]
        .iter()
        .rev()
        .fold(0, |v, &bit| 2 * v + bit as usize)
}
fn inflate(data: &[u8]) -> (Vec<u8>, Vec<(usize, usize)>, Vec<u8>) {
    let mut b = vec![];
    for byte in data {
        put(&mut b, *byte as usize, 8)
    }
    let mut p = 0;
    let mut out = vec![];
    let mut ts = vec![];
    let mut lengths = vec![];
    let l = classes(false);
    let d = classes(true);
    loop {
        let last = get(&b, &mut p, 1);
        let kind = get(&b, &mut p, 2);
        if kind == 0 {
            p = p.div_ceil(8) * 8;
            let n = get(&b, &mut p, 16);
            assert_eq!(get(&b, &mut p, 16), 65535 - n);
            for _ in 0..n {
                out.push(get(&b, &mut p, 8) as u8)
            }
        } else {
            let (ll, dd) = match kind {
                1 => (fixed_lens(), vec![5; 32]),
                2 => read_lengths(&b, &mut p),
                _ => panic!("type"),
            };
            lengths.extend(&ll);
            lengths.extend(&dd);
            let lit = tree(&ll).unwrap().0;
            let dist = tree(&dd).unwrap().0;
            loop {
                match lit.read(&b, &mut p) {
                    256 => break,
                    v @ 0..=255 => {
                        out.push(v as u8);
                        ts.push((v, 0));
                    }
                    s => {
                        let (base, n) = l[s - 257];
                        let len = base + get(&b, &mut p, n);
                        let (base, n) = d[dist.read(&b, &mut p)];
                        let distance = base + get(&b, &mut p, n);
                        ts.push((len, distance));
                        for _ in 0..len {
                            out.push(out[out.len() - distance])
                        }
                    }
                }
            }
        }
        if last == 1 {
            break;
        }
    }
    (out, ts, lengths)
}

fn read_lengths(bits: &[u8], p: &mut usize) -> (Vec<u8>, Vec<u8>) {
    let a = get(bits, p, 5) + 257;
    let b = get(bits, p, 5) + 1;
    let c = get(bits, p, 4) + 4;
    let mut header = [0u8; 19];
    for &i in [
        16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15,
    ]
    .iter()
    .take(c)
    {
        header[i] = get(bits, p, 3) as u8;
    }
    let root = tree(&header).unwrap().0;
    let mut vec = vec![];
    while vec.len() < a + b {
        let (n, v) = match root.read(bits, p) {
            16 => (get(bits, p, 2) + 3, *vec.last().unwrap()),
            17 => (get(bits, p, 3) + 3, 0),
            18 => (get(bits, p, 7) + 11, 0),
            x => (1, x as u8),
        };
        vec.resize(vec.len() + n, v);
    }
    assert_eq!(vec.len(), a + b);
    let dist = vec.split_off(a);
    (vec, dist)
}
fn huffman(mut freq: Vec<usize>, bound: u8) -> Vec<u8> {
    use std::cmp::Reverse;
    use std::collections::BinaryHeap;
    loop {
        let mut heap = BinaryHeap::new();
        let mut lengths = vec![0u8; freq.len()];
        for (s, &n) in freq.iter().enumerate().filter(|x| *x.1 > 0) {
            heap.push(Reverse((n, s, vec![s])));
        }
        if heap.len() == 1 {
            lengths[heap.pop().unwrap().0 .1] = 1;
            return lengths;
        }
        let mut serial = freq.len();
        while heap.len() > 1 {
            let Reverse((x, _, mut a)) = heap.pop().unwrap();
            let Reverse((y, _, b)) = heap.pop().unwrap();
            a.extend(b);
            for &s in &a {
                lengths[s] += 1
            }
            heap.push(Reverse((x + y, serial, a)));
            serial += 1;
        }
        if *lengths.iter().max().unwrap() <= bound {
            return lengths;
        }
        for n in &mut freq {
            *n = n.div_ceil(2)
        }
    }
}
fn weights(ts: &[(usize, usize)]) -> (Vec<u8>, Vec<u8>) {
    let mut lit = vec![0; 286];
    let mut dst = vec![0; 30];
    lit[256] = 1;
    for &(v, d) in ts {
        if d == 0 {
            lit[v] += 1
        } else {
            lit[257 + classes(false).iter().rposition(|&(b, _)| b <= v).unwrap()] += 1;
            dst[classes(true).iter().rposition(|&(b, _)| b <= d).unwrap()] += 1;
        }
    }
    if dst.iter().sum::<usize>() == 0 {
        dst[0] = 1
    }
    while lit.last() == Some(&0) {
        lit.pop();
    }
    while dst.last() == Some(&0) {
        dst.pop();
    }
    (huffman(lit, 15), huffman(dst, 15))
}
fn inspect(d: &[u8]) -> String {
    let (out, ts, lens) = inflate(d);
    format!("{} {} {}", hex(&out), hex(&lens), hex(&trace(&ts)))
}

fn dynamic_cost(ts: &[(usize, usize)]) -> usize {
    let (lit, dist) = weights(ts);
    let mut bits = 17 + lit[256] as usize;
    for &(v, d) in ts {
        if d == 0 {
            bits += lit[v] as usize;
            continue;
        }
        for (x, is_dist) in [(v, false), (d, true)] {
            let (i, (_, extra)) = classes(is_dist)
                .into_iter()
                .enumerate()
                .rev()
                .find(|(_, x0)| x0.0 <= x)
                .unwrap();
            bits += extra + if is_dist { dist[i] } else { lit[257 + i] } as usize;
        }
    }
    let lens = [lit, dist].concat();
    let mut freq = vec![0; 19];
    for group in lens.chunk_by(|a, b| a == b) {
        let code = group[0] as usize;
        let mut n = group.len();
        if code == 0 {
            while n >= 11 {
                freq[18] += 1;
                bits += 7;
                n = n.saturating_sub(138)
            }
            if n >= 3 {
                freq[17] += 1;
                bits += 3;
                n = 0
            }
        } else {
            n -= 1;
            freq[code] += 1;
            while n >= 3 {
                freq[16] += 1;
                bits += 2;
                n = n.saturating_sub(6)
            }
        }
        freq[code] += n;
    }
    let h = huffman(freq.clone(), 7);
    let used = [
        16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15,
    ]
    .iter()
    .rposition(|&i| h[i] != 0)
    .unwrap()
        + 1;
    bits + 3 * used.max(4)
        + freq
            .iter()
            .zip(h)
            .map(|(n, w)| n * w as usize)
            .sum::<usize>()
}
fn costs(d: &[u8]) -> String {
    let ts = tokens(d);
    let a = 40 * d.len().div_ceil(65535).max(1) + 8 * d.len();
    let b = fixed(&ts)
        .split_whitespace()
        .nth(1)
        .unwrap()
        .parse::<usize>()
        .unwrap();
    let c = dynamic_cost(&ts);
    let (_, win) = [(a, 0), (b, 1), (c, 2)].into_iter().min().unwrap();
    format!("{a} {b} {c} {win}")
}

fn adler(d: &[u8]) -> u32 {
    let mut a = 1;
    let mut b = 0;
    for x in d {
        a = (a + *x as u32) % 65521;
        b = (b + a) % 65521
    }
    b * 65536 + a
}
fn unzip(d: &[u8], limit: usize, stride: usize) -> String {
    let data: Vec<_> = d.chunks(stride).flatten().copied().collect();
    if data.len() < 6 {
        return format!("err frame {}", data.len());
    }
    if data[0] & 15 != 8 {
        return "err method 0".into();
    }
    if data[0] > 127 {
        return "err window 0".into();
    }
    if u16::from_be_bytes([data[0], data[1]]) % 31 != 0 {
        return "err check 1".into();
    }
    if data[1] & 32 != 0 {
        return "err dictionary 1".into();
    }
    let n = data.len() - 4;
    let (out, ts, _) = inflate(&data[2..n]);
    if out.len() > limit {
        let mut used = 0;
        for (v, d) in ts {
            let next = used + if d > 0 { v } else { 1 };
            if next > limit {
                break;
            }
            used = next;
        }
        return format!("err limit {used}");
    }
    if adler(&out).to_be_bytes() != data[n..] {
        return format!("err adler {n}");
    }
    hex(&out)
}
