use std::fmt::Write;
use std::io::{self, Read};
type ErrAt = (&'static str, usize);
type R<T> = Result<T, ErrAt>;
struct Reader<'a>(&'a [u8], usize);
impl<'a> Reader<'a> {
    fn get(&mut self, n: usize) -> R<&'a [u8]> {
        let chunk = self.0.get(self.1..self.1 + n).ok_or(("short", self.1))?;
        self.1 += n;
        Ok(chunk)
    }
    fn num(&mut self, n: usize) -> R<usize> {
        Ok(self
            .get(n)?
            .iter()
            .rev()
            .fold(0, |v, &x| v * 256 + x as usize))
    }
    fn name(&mut self) -> R<String> {
        let p = self.1;
        let n = self.num(1)?;
        let raw = self.get(n)?;
        if n == 0 || !raw.iter().all(u8::is_ascii_graphic) {
            return Err(("name", p));
        }
        Ok(String::from_utf8(raw.to_vec()).unwrap())
    }
    fn frame(&mut self) -> R<&'a [u8]> {
        let n = self.num(4)?;
        self.get(n)
    }
}
struct Obj {
    sec: Vec<(String, usize, Vec<u8>)>,
    sym: Vec<(String, usize, usize, usize)>,
    rel: Vec<(usize, usize, usize, usize, i64)>,
}
fn read(data: &[u8]) -> R<Obj> {
    let mut b = Reader(data, 0);
    if b.num(1)? != 76 {
        return Err(("magic", 0));
    }
    if b.num(1)? != 1 {
        return Err(("version", 1));
    }
    let (s, y, r) = (b.num(1)?, b.num(2)?, b.num(2)?);
    let mut o = Obj {
        sec: vec![],
        sym: vec![],
        rel: vec![],
    };
    for _ in 0..s {
        let name = b.name()?;
        let a = b.num(1)?;
        if a > 15 {
            return Err(("align", b.1 - 1));
        }
        let n = b.num(2)?;
        o.sec.push((name, 1 << a, b.get(n)?.to_vec()));
    }
    for _ in 0..y {
        let name = b.name()?;
        let p = b.1;
        let (k, i, v) = (b.num(1)?, b.num(1)?, b.num(2)?);
        match k {
            0 | 4 if i != 0 || k == 0 && v != 0 => return Err(("reserved", p + 1)),
            1..=3 if i >= s || o.sec[i].2.len() < v => return Err(("definition", p + 1)),
            5.. => return Err(("bind", p)),
            _ => (),
        }
        o.sym.push((name, k, i, v));
    }
    for _ in 0..r {
        let p = b.1;
        let (i, x, k, t, d) = (
            b.num(1)?,
            b.num(2)?,
            b.num(1)?,
            b.num(2)?,
            b.num(2)? as i16 as i64,
        );
        if k > 2 {
            return Err(("kind", p + 3));
        }
        if i >= s || x + [2, 2, 4][k] > o.sec[i].2.len() {
            return Err(("place", p));
        }
        if t >= y {
            return Err(("symbol", p + 4));
        }
        o.rel.push((i, x, k, t, d));
    }
    if b.1 != data.len() {
        return Err(("extra", b.1));
    }
    Ok(o)
}
fn execute(code: &[u8], mut ip: usize) -> R<String> {
    let mut values: Vec<i32> = vec![];
    let mut calls = vec![];
    let mut out = String::new();
    loop {
        let op = code[ip];
        ip += 1;
        match op {
            0 => return Ok(out),
            1 => {
                values.push(i32::from(code[ip]));
                ip += 1;
            }
            2..=4 => {
                let b = values.pop().unwrap();
                let a = values.last_mut().unwrap();
                *a = match op {
                    2 => *a + b,
                    3 => *a - b,
                    _ => *a * b,
                };
            }
            5 | 9 => {
                let d = i16::from_le_bytes([code[ip], code[ip + 1]]);
                if op == 5 {
                    calls.push(ip + 2)
                }
                if op == 5 || values.pop() == Some(0) {
                    ip = ip.checked_add_signed(d as isize).unwrap()
                } else {
                    ip += 2
                }
            }
            6 => ip = calls.pop().unwrap(),
            7 => writeln!(out, "print {}", values.pop().unwrap()).unwrap(),
            8 => {
                let a = u16::from_le_bytes([code[ip], code[ip + 1]]);
                ip += 2;
                values.push(code[a as usize] as i32);
            }
            10 => values.push(*values.last().unwrap()),
            _ => return Err(("bad-instruction", ip - 1)),
        }
    }
}
fn solve(data: &[u8], binary: &mut Vec<u8>) -> R<String> {
    let mut out = String::new();
    if data[0] == 1 {
        let o = read(&data[1..])?;
        writeln!(out, "L 1 {} {} {}", o.sec.len(), o.sym.len(), o.rel.len()).unwrap();
        for (n, a, v) in o.sec {
            writeln!(out, "S {n} {a} {v:?}").unwrap()
        }
        for (n, k, i, v) in o.sym {
            writeln!(out, "Y {n} {k} {i} {v}").unwrap()
        }
        for (i, x, k, t, d) in o.rel {
            writeln!(out, "R {i} {x} {k} {t} {d}").unwrap()
        }
    } else {
        let mut b = Reader(data, 1);
        let mut files: Vec<Obj> = Vec::new();
        let mut ix = 0;
        while b.1 < data.len() {
            let part = b.frame()?;
            if part.first() == Some(&65) {
                let mut a = Reader(part, 1);
                let mut pool = Vec::new();
                while a.1 < part.len() {
                    pool.push((pool.len(), read(a.frame()?)?))
                }
                loop {
                    let mut want = std::collections::BTreeSet::new();
                    for o in &files {
                        for (n, k, _, _) in &o.sym {
                            if *k == 0 {
                                want.insert(n);
                            }
                        }
                    }
                    for o in &files {
                        for (n, k, _, _) in &o.sym {
                            if *k >= 2 {
                                want.remove(n);
                            }
                        }
                    }
                    let Some(j) = pool.iter().position(|(_, o)| {
                        o.sym.iter().any(|(n, k, _, _)| *k >= 2 && want.contains(n))
                    }) else {
                        break;
                    };
                    let (slot, obj) = pool.remove(j);
                    if data[0] == 3 {
                        writeln!(out, "pull {ix} {slot}").unwrap()
                    }
                    files.push(obj);
                }
            } else {
                files.push(read(part)?)
            }
            ix += 1;
        }
        if data[0] == 3 {
            return Ok(out);
        }
        let mut winners = std::collections::BTreeMap::new();
        for (f, o) in files.iter().enumerate() {
            for (j, (n, k, _, _)) in o.sym.iter().enumerate() {
                if *k >= 2 {
                    let current = winners.entry(n).or_insert((0, 0, 0));
                    let score = |k: usize, v: usize| match k {
                        3 => 65538,
                        4 => v + 2,
                        2 => 1,
                        _ => 0,
                    };
                    if current.0 == 0
                        || score(*k, o.sym[j].3)
                            > score(current.0, files[current.1].sym[current.2].3)
                    {
                        *current = (*k, f, j)
                    }
                }
            }
        }
        let mut live = std::collections::BTreeSet::new();
        if data[0] == 6 || (data[0] >= 9 && data[0] != 11) {
            let (_, f, j) = winners[&"_start".to_string()];
            live.insert((f, files[f].sym[j].2));
            loop {
                let n = live.len();
                for (f, o) in files.iter().enumerate() {
                    for &(s, _, _, j, _) in &o.rel {
                        if live.contains(&(f, s)) {
                            let (name, k, _, _) = &o.sym[j];
                            let (_, a, b) = if *k == 1 { (1, f, j) } else { winners[name] };
                            if files[a].sym[b].1 != 4 {
                                live.insert((a, files[a].sym[b].2));
                            }
                        }
                    }
                }
                if n == live.len() {
                    break;
                }
            }
        } else {
            for (f, o) in files.iter().enumerate() {
                for s in 0..o.sec.len() {
                    live.insert((f, s));
                }
            }
        }
        let mut groups = Vec::new();
        let mut base = vec![];
        let mut image = vec![];
        for (f, o) in files.iter().enumerate() {
            base.push(vec![0; o.sec.len()]);
            for (s, (name, _, _)) in o.sec.iter().enumerate() {
                let active = live.contains(&(f, s));
                if data[0] == 6 {
                    writeln!(out, "{} {f} {s}", if active { "keep" } else { "drop" }).unwrap()
                }
                if active {
                    groups.push((name, f, s))
                }
            }
        }
        groups.sort_by_key(|&(name, f, s)| {
            (
                name,
                if name == ".str" && data[0] >= 7 {
                    65535 - files[f].sec[s].2.len()
                } else {
                    0
                },
                f,
                s,
            )
        });
        let mut pool: Vec<(&[u8], usize)> = vec![];
        for (name, f, s) in groups {
            let (_, align, bytes) = &files[f].sec[s];
            if name == ".str" && data[0] >= 7 {
                let addr = pool
                    .iter()
                    .find(|(x, _)| x.ends_with(bytes))
                    .map(|(x, p)| p + x.len() - bytes.len())
                    .unwrap_or_else(|| {
                        let p = image.len();
                        pool.push((bytes, p));
                        image.extend(bytes);
                        p
                    });
                base[f][s] = addr;
                if data[0] == 7 {
                    writeln!(out, "string {f} {s} {addr}").unwrap()
                }
                continue;
            }
            image.resize(image.len().next_multiple_of(*align), 0u8);
            base[f][s] = image.len();
            if data[0] == 4 || data[0] == 9 {
                writeln!(out, "map {name} {f} {s} {} {}", image.len(), bytes.len()).unwrap()
            }
            image.extend(bytes);
        }
        if data[0] == 4 || data[0] == 6 {
            return Ok(out);
        }
        if data[0] >= 5 && data[0] != 8 {
            let mut commons = std::collections::BTreeMap::new();
            for (f, o) in files.iter().enumerate() {
                for (j, (n, k, _, v)) in o.sym.iter().enumerate() {
                    if *k == 4 && winners[n] == (4, f, j) {
                        commons.insert(n, image.len());
                        image.resize(image.len() + v, 0);
                    }
                }
            }
            for (f, o) in files.iter().enumerate() {
                for &(s, x, k, j, add) in &o.rel {
                    if !live.contains(&(f, s)) {
                        continue;
                    }
                    let (name, bind, _, _) = &o.sym[j];
                    let (_, a, b) = if *bind == 1 { (1, f, j) } else { winners[name] };
                    let (_, _, sec, off) = files[a].sym[b];
                    let p = base[f][s] + x;
                    let v = commons
                        .get(name)
                        .copied()
                        .filter(|_| *bind != 1)
                        .unwrap_or_else(|| base[a][sec] + off) as i64
                        + add;
                    let result = match k {
                        0 => u16::try_from(v).ok().map(|x| x.to_le_bytes().to_vec()),
                        1 => i16::try_from(v - p as i64)
                            .ok()
                            .map(|x| x.to_le_bytes().to_vec()),
                        _ if (0..1 << 24).contains(&v) => {
                            let old = u32::from_le_bytes(image[p..p + 4].try_into().unwrap());
                            let raw = (old & 0xf000f000)
                                | (v as u32 & 4095)
                                | ((v as u32 & 0xfff000) << 4);
                            Some(raw.to_le_bytes().to_vec())
                        }
                        _ => None,
                    };
                    if let Some(bytes) = result {
                        image[p..p + bytes.len()].copy_from_slice(&bytes);
                    } else {
                        writeln!(out, "overflow {name} {f} {s} {x}").unwrap()
                    }
                }
            }
            if data[0] >= 9 {
                let mut exports = std::collections::BTreeMap::new();
                for (&n, &(k, f, j)) in &winners {
                    let (_, _, s, x) = files[f].sym[j];
                    if k == 4 {
                        exports.insert(n, commons[n]);
                    } else if live.contains(&(f, s)) {
                        exports.insert(n, base[f][s] + x);
                    }
                }
                let entry = exports[&"_start".to_string()];
                binary.extend(b"LF\x01");
                for n in [entry, image.len(), exports.len()] {
                    binary.extend((n as u32).to_le_bytes());
                }
                for (n, x) in exports {
                    binary.push(n.len() as u8);
                    binary.extend(n.as_bytes());
                    binary.extend((x as u32).to_le_bytes());
                }
                binary.extend(&image);
                let mut scan = Reader(binary, 3);
                let start = scan.num(4)?;
                let len = scan.num(4)?;
                for _ in 0..scan.num(4)? {
                    writeln!(out, "export {} {}", scan.name()?, scan.num(4)?).unwrap();
                }
                let payload = scan.get(len)?;
                assert_eq!(payload, image);
                if data[0] == 11 {
                    return Ok(String::new());
                }
                if data[0] == 10 {
                    let result = execute(payload, start);
                    binary.clear();
                    return result;
                }
                writeln!(out, "image {} {start} {len}", binary.len()).unwrap();
                return Ok(out);
            }
            if out.is_empty() || data[0] == 7 {
                writeln!(out, "bytes {image:?}").unwrap()
            }
            return Ok(out);
        }
        for (f, o) in files.iter().enumerate() {
            for (j, (n, k, _, v)) in o.sym.iter().enumerate() {
                if *k == 1 || winners.get(n) == Some(&(*k, f, j)) {
                    writeln!(out, "def {n} {f} {j} {k} {v}").unwrap()
                } else if *k == 3 {
                    writeln!(out, "duplicate {n} {f} {j}").unwrap()
                } else if !winners.contains_key(n) {
                    writeln!(out, "undefined {n} {f} {j}").unwrap()
                }
            }
        }
    }
    Ok(out)
}
fn main() {
    let mut input = vec![];
    io::stdin().read_to_end(&mut input).unwrap();
    let mut b = Reader(&input, 0);
    while b.1 < input.len() {
        let data = b.frame().unwrap();
        let mut binary = vec![];
        let result = solve(data, &mut binary).unwrap_or_else(|(k, i)| format!("error {k} {i}\n"));
        print!("{result}");
        if !binary.is_empty() {
            std::io::Write::write_all(&mut io::stdout(), &binary).unwrap();
            println!();
        }
        println!(".");
    }
}
