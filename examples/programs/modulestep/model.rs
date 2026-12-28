// Test-only reference. Use wide arithmetic and range checks instead of
// the product's partial-byte masks, including on signed final bytes.
use std::io::{self, Read};
type Fault = (&'static str, usize);
type Answer<T> = Result<T, Fault>;

struct Input<'a> {
    data: &'a [u8],
    offset: usize,
}
impl<'a> Input<'a> {
    fn take(&mut self, n: usize) -> Answer<&'a [u8]> {
        if n > self.data.len() {
            return Err(("Eof", self.offset + self.data.len()));
        }
        let (a, b) = self.data.split_at(n);
        self.data = b;
        self.offset += n;
        Ok(a)
    }
    fn byte(&mut self) -> Answer<u8> {
        Ok(self.take(1)?[0])
    }
    fn int(&mut self, width: usize, signed: bool) -> Answer<i128> {
        let limit = 1i128 << (width - signed as usize);
        let mut value = 0i128;
        for shift in (0..width).step_by(7) {
            let b = self.byte()?;
            value += i128::from(b % 128) << shift;
            if b < 128 {
                if signed && b & 64 != 0 {
                    value -= 128i128 << shift;
                }
                if value >= limit || value < -limit {
                    return Err(("Overflow", self.offset - 1));
                }
                return Ok(value);
            }
        }
        Err(("Overlong", self.offset - 1))
    }
    fn size(&mut self) -> Answer<usize> {
        Ok(self.int(32, false)? as usize)
    }
}
fn request(tag: u8, data: &[u8]) -> Answer<String> {
    let mut r = Input { data, offset: 0 };
    match tag {
        0..=3 => Ok(format!(
            "{} {}",
            r.int(32 << (tag / 2), tag % 2 == 1)?,
            r.offset
        )),
        4 => Ok(sections(data)?
            .iter()
            .fold("sections".to_owned(), |s, (id, r)| {
                format!("{s} {id}@{}+{}", r.offset, r.data.len())
            })),
        5 => Ok(parse(data)?.describe()),
        6 => execute(data),
        8 => series(data),
        7 => {
            validate(&parse(data)?)?;
            Ok("valid".into())
        }
        _ => Err(("Request", 0)),
    }
}
fn main() {
    let mut bytes = Vec::new();
    io::stdin().read_to_end(&mut bytes).unwrap();
    let mut r = Input {
        data: &bytes,
        offset: 0,
    };
    if std::env::args().nth(1).as_deref() == Some("--bench") {
        while !r.data.is_empty() {
            let len = r.size().unwrap();
            let source = r.take(len).unwrap();
            let start = std::time::Instant::now();
            let line = execute(source).unwrap();
            println!("{} {line}", start.elapsed().as_nanos());
        }
        return;
    }
    while !r.data.is_empty() {
        let tag = r.byte().unwrap();
        let len = r.size().unwrap();
        match request(tag, r.take(len).unwrap()) {
            Ok(s) => println!("{s}"),
            Err((kind, at)) => println!("! {kind} {at}"),
        }
    }
}

fn sections(data: &[u8]) -> Answer<Vec<(u8, Input<'_>)>> {
    let mut r = Input { data, offset: 0 };
    for (i, b) in b"\0asm\x01\0\0\0".iter().enumerate() {
        if r.byte()? != *b {
            return Err(("Header", i));
        }
    }
    let mut list = vec![];
    let mut allowed = 1;
    while !r.data.is_empty() {
        let id = r.byte()?;
        let at = r.offset - 1;
        match id {
            0 => (),
            12.. => return Err(("Section", at)),
            _ if id < allowed => return Err(("Order", at)),
            _ => allowed = id + 1,
        }
        if list.len() >= 64 {
            return Err(("Limit", at));
        }
        let len = r.size()?;
        list.push((
            id,
            Input {
                offset: r.offset,
                data: r.take(len)?,
            },
        ));
    }
    Ok(list)
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum T {
    I32,
    I64,
    F32,
    F64,
    Void,
}
use T::*;
fn val(b: u8, at: usize) -> Answer<T> {
    [F64, F32, I64, I32]
        .get(b.wrapping_sub(124) as usize)
        .copied()
        .ok_or(("Type", at))
}
impl Input<'_> {
    fn ty(&mut self) -> Answer<T> {
        let p = self.offset;
        val(self.byte()?, p)
    }
    fn num(&mut self, max: usize) -> Answer<usize> {
        let p = self.offset;
        let v = self.size()?;
        if v > max {
            Err(("Limit", p))
        } else {
            Ok(v)
        }
    }
    fn idx(&mut self, n: usize) -> Answer<usize> {
        let p = self.offset;
        let v = self.size()?;
        if v < n {
            Ok(v)
        } else {
            Err(("Index", p))
        }
    }
    fn require(&mut self, byte: u8) -> Answer<()> {
        if self.byte()? == byte {
            Ok(())
        } else {
            Err(("Kind", self.offset - 1))
        }
    }
    fn name(&mut self) -> Answer<String> {
        (0..self.num(64)?)
            .map(|_| {
                let b = self.byte()?;
                if !b.is_ascii_graphic() {
                    Err(("Name", self.offset - 1))
                } else {
                    Ok(char::from(b))
                }
            })
            .collect()
    }
}
#[derive(Default)]
struct Wasm<'a> {
    globals: Vec<(T, bool, u64)>,
    table: Option<usize>,
    elems: Vec<(usize, usize, Vec<usize>)>,
    memory: Option<(usize, usize)>,
    segments: Vec<(usize, usize, &'a [u8])>,
    types: Vec<(Vec<T>, T)>,
    import_at: Vec<usize>,
    imports: Vec<(String, String)>,
    funcs: Vec<usize>,
    exports: Vec<(String, usize)>,
    code: Vec<(Vec<T>, usize, &'a [u8])>,
}
impl Wasm<'_> {
    fn describe(&self) -> String {
        let mut s = String::from("module");
        for (a, b) in &self.types {
            s += &format!(" {a:?}->{b:?}");
        }
        for (a, b) in &self.imports {
            s += &format!(" {a}.{b}");
        }
        s += &format!(" fn{:?}", self.funcs);
        for (a, b) in &self.exports {
            s += &format!(" {a}={b}");
        }
        for (a, b, c) in &self.code {
            s += &format!(" {a:?}@{b}+{}", c.len());
        }
        s
    }
}
fn parse(bytes: &[u8]) -> Answer<Wasm<'_>> {
    let mut w = Wasm::default();
    for (id, mut r) in sections(bytes)? {
        if id == 0 {
            continue;
        }
        let p = r.offset;
        let n = r.num(128)?;
        if id == 10 && n != w.funcs.len() - w.imports.len() {
            return Err(("Count", p));
        }
        if !matches!(id,1..=7|9..=11) {
            return Err(("Section", p));
        }
        if (id == 4 && n > 1) || (id == 9 && n > 0 && w.table.is_none()) {
            return Err(("Table", p));
        }
        if (id == 5 && n > 1) || (id == 11 && n > 0 && w.memory.is_none()) {
            return Err(("Memory", p));
        }
        for _ in 0..n {
            match id {
                4 => {
                    r.require(112)?;
                    w.table = Some(bounds(&mut r, 256)?.0);
                }
                6 => {
                    let t = r.ty()?;
                    let mode = r.byte()?;
                    if mode > 1 {
                        return Err(("Kind", r.offset - 1));
                    }
                    let pos = r.offset;
                    let op = r.byte()?;
                    let bits = match (t, op) {
                        (I32, 65) => r.int(32, true)? as u32 as u64,
                        (I64, 66) => r.int(64, true)? as u64,
                        (F32, 67) | (F64, 68) => literal(&mut r, op)?,
                        (_, 65..=68) => return Err(("Type", pos)),
                        _ => return Err(("Opcode", pos)),
                    };
                    w.globals.push((t, mode == 1, bits));
                    r.require(11)?;
                }
                9 => {
                    let at = r.offset;
                    r.require(0)?;
                    let dest = offset(&mut r)?;
                    let funcs = (0..r.num(256)?)
                        .map(|_| r.idx(w.funcs.len()))
                        .collect::<Answer<_>>()?;
                    w.elems.push((at, dest, funcs));
                }
                5 => w.memory = Some(bounds(&mut r, 4)?),
                11 => {
                    let at = r.offset;
                    r.require(0)?;
                    let dest = offset(&mut r)?;
                    let len = r.size()?;
                    w.segments.push((at, dest, r.take(len)?));
                }
                1 => {
                    r.require(96)?;
                    let args = (0..r.num(16)?).map(|_| r.ty()).collect::<Answer<_>>()?;
                    let t = match r.num(1)? {
                        0 => Void,
                        _ => r.ty()?,
                    };
                    w.types.push((args, t));
                }
                2 | 3 => {
                    if id == 2 {
                        w.import_at.push(r.offset);
                        w.imports.push((r.name()?, r.name()?));
                        r.require(0)?;
                    }
                    w.funcs.push(r.idx(w.types.len())?);
                }
                7 => {
                    let pos = r.offset;
                    let key = r.name()?;
                    if w.exports.iter().any(|(k, _)| *k == key) {
                        return Err(("Duplicate", pos));
                    }
                    r.require(0)?;
                    w.exports.push((key, r.idx(w.funcs.len())?));
                }
                10 => {
                    let len = r.size()?;
                    let mut b = Input {
                        offset: r.offset,
                        data: r.take(len)?,
                    };
                    let mut locals = vec![];
                    for _ in 0..b.num(256)? {
                        let k = b.num(256 - locals.len())?;
                        locals.resize(locals.len() + k, b.ty()?);
                    }
                    w.code.push((locals, b.offset, b.data));
                }
                _ => unreachable!(),
            }
        }
        if !r.data.is_empty() {
            return Err(("Trailing", r.offset));
        }
    }
    if w.code.len() != w.funcs.len() - w.imports.len() {
        return Err(("Count", bytes.len()));
    }
    Ok(w)
}

fn arithmetic(op: u8, stack: &mut Vec<u64>, at: usize) -> Answer<u64> {
    let width = if matches!(op,80..=90|121..=138) {
        64
    } else {
        32
    };
    let modulo = 1i128 << width;
    let signed = |n: i128| if n * 2 >= modulo { n - modulo } else { n };
    let mut pop = || stack.pop().unwrap() as i128;
    let y = if matches!(op,70..=79|81..=90|106..=120|124..=138) {
        pop()
    } else {
        0
    };
    let x = pop();
    let (a, b) = (signed(x), signed(y));
    let count = y % width;
    let v = match op {
        69..=90 => {
            return Ok(match (op - 69) % 11 {
                0 => x == 0,
                1 => x == y,
                2 => x != y,
                3 => a < b,
                4 => x < y,
                5 => a > b,
                6 => x > y,
                7 => a <= b,
                8 => x <= y,
                9 => a >= b,
                _ => x >= y,
            } as u64)
        }
        167 => x & 0xffffffff,
        172 => return Ok(a as u64),
        173 => x,
        _ => match (op - 103) % 18 {
            0 => (x as u64).leading_zeros() as i128 - (64 - width),
            1 => width.min((x as u64).trailing_zeros() as i128),
            2 => x.count_ones() as i128,
            3 => x + y,
            4 => x - y,
            5 => a * b,
            6..=9 if y == 0 => return Err(("DivideByZero", at)),
            6 if a == -modulo / 2 && b == -1 => return Err(("IntegerOverflow", at)),
            6 => a / b,
            7 => x / y,
            8 => a % b,
            9 => x % y,
            10 => x & y,
            11 => x | y,
            12 => x ^ y,
            13 => x << count,
            14 => a >> count,
            15 => x >> count,
            16 => (x << count) | (x >> (width - count)),
            _ => (x >> count) | (x << (width - count)),
        },
    };
    Ok(v.rem_euclid(modulo) as u64)
}

struct Instr {
    pos: usize,
    op: u8,
    arg: u64,
    align: usize,
    targets: Vec<usize>,
    result: T,
    yes: Vec<Instr>,
    no: Vec<Instr>,
    alt: Option<usize>,
    end: usize,
}

// Parse a tree. The interpreter returns branch depths through Rust recursion.
fn tree(r: &mut Input, level: usize, count: &mut usize) -> Answer<(Vec<Instr>, u8, usize)> {
    let mut out = vec![];
    loop {
        let pos = r.offset;
        if r.data.is_empty() {
            return Err(("End", pos));
        }
        let op = r.byte()?;
        *count += 1;
        if *count > 4096 {
            return Err(("Limit", pos));
        }
        if op == 5 || op == 11 {
            return Ok((out, op, pos));
        }
        let mut i = Instr {
            pos,
            op,
            arg: 0,
            align: 0,
            targets: vec![],
            result: Void,
            yes: vec![],
            no: vec![],
            alt: None,
            end: pos,
        };
        match op {
            2..=4 => {
                let t = r.byte()?;
                if t != 64 {
                    i.result = val(t, pos + 1)?;
                }
                if level == 128 {
                    return Err(("Limit", pos));
                }
                let (yes, delim, mut end) = tree(r, level + 1, count)?;
                i.yes = yes;
                if delim == 5 {
                    if op != 4 {
                        return Err(("Else", end));
                    }
                    i.alt = Some(end);
                    let (no, last, q) = tree(r, level + 1, count)?;
                    if last != 11 {
                        return Err(("Else", q));
                    }
                    i.no = no;
                    end = q;
                }
                i.end = end;
            }
            14 => {
                for _ in 0..r.num(128)? {
                    i.targets.push(r.size()?);
                }
                i.arg = r.size()? as u64;
            }
            40..=62 => {
                i.align = r.size()?;
                i.arg = r.size()? as u64;
            }
            63 | 64 => r.require(0)?,
            17 => {
                i.arg = r.size()? as u64;
                r.require(0)?;
            }
            12 | 13 | 16 | 32..=36 => i.arg = r.size()? as u64,
            67 | 68 => i.arg = literal(r, op)?,
            91..=102 | 139..=166 | 168..=171 | 174..=191 => (),
            65 => i.arg = r.int(32, true)? as u32 as u64,
            66 => i.arg = r.int(64, true)? as u64,
            0 | 1 | 15 | 26 | 27 | 69..=90 | 103..=138 | 167 | 172 | 173 => (),
            _ => return Err(("Opcode", pos)),
        }
        out.push(i);
    }
}

fn sequence(
    vm: &mut Machine,
    w: &Wasm,
    depth: usize,
    ops: &[Instr],
    s: &mut Vec<u64>,
    vars: &mut [u64],
) -> Answer<Option<usize>> {
    for i in ops {
        let (op, at, n) = (i.op, i.pos, i.arg as usize);
        vm.charge(at)?;
        match op {
            0 => return Err(("Unreachable", at)),
            1 => (),
            2..=4 => {
                let alternative = op == 4 && s.pop() == Some(0);
                let body = if alternative { &i.no } else { &i.yes };
                let len = s.len();
                loop {
                    match sequence(vm, w, depth, body, s, vars)? {
                        Some(0) if op == 3 => {
                            s.truncate(len);
                            continue;
                        }
                        Some(0) => {
                            let v = if i.result != Void { s.pop() } else { None };
                            s.truncate(len);
                            s.extend(v);
                        }
                        Some(k) => return Ok(Some(k - 1)),
                        None if !alternative => {
                            if let Some(alt) = i.alt {
                                vm.charge(alt)?;
                            }
                        }
                        None => (),
                    }
                    vm.charge(i.end)?;
                    break;
                }
            }
            12 => return Ok(Some(n)),
            13 => {
                if s.pop() != Some(0) {
                    return Ok(Some(n));
                }
            }
            14 => {
                let k = s.pop().unwrap() as usize;
                return Ok(Some(i.targets.get(k).copied().unwrap_or(n)));
            }
            15 => return Ok(Some(usize::MAX)),
            16 | 17 => {
                let f = if op == 16 {
                    n
                } else {
                    let slot = s.pop().unwrap() as usize;
                    let f = vm
                        .table
                        .get(slot)
                        .ok_or(("Table", at))?
                        .ok_or(("Uninitialized", at))?;
                    if w.types[w.funcs[f]] != w.types[n] {
                        return Err(("Signature", at));
                    }
                    f
                };
                if depth == 32 {
                    return Err(("Depth", at));
                }
                let (args, out) = &w.types[w.funcs[f]];
                let values = s.split_off(s.len() - args.len());
                let v = if f < w.imports.len() {
                    imported(vm, w, f, &values, at)?
                } else {
                    call(vm, w, depth + 1, f, values)?
                };
                if *out != Void {
                    s.push(v);
                }
            }
            35 => s.push(vm.globals[n]),
            36 => vm.globals[n] = s.pop().unwrap(),
            26 => {
                s.pop().unwrap();
            }
            27 => {
                let test = s.pop().unwrap();
                let y = s.pop().unwrap();
                if test == 0 {
                    *s.last_mut().unwrap() = y;
                }
            }
            32 => s.push(vars[n]),
            33 => vars[n] = s.pop().unwrap(),
            34 => vars[n] = *s.last().unwrap(),
            40..=62 => {
                let (len, t, sign) = layout(op);
                let value = if op >= 54 { s.pop() } else { None };
                let start = s.pop().unwrap() as usize + n;
                let dst = vm.bytes.get_mut(start..start + len).ok_or(("Bounds", at))?;
                if let Some(v) = value {
                    dst.copy_from_slice(&v.to_le_bytes()[..len]);
                } else {
                    let mut buf = [if sign && dst[len - 1] >= 128 { 255 } else { 0 }; 8];
                    buf[..len].copy_from_slice(dst);
                    let raw = u64::from_le_bytes(buf);
                    s.push(if t == I32 { raw as u32 as u64 } else { raw });
                }
            }
            63 => s.push((vm.bytes.len() / 65536) as u64),
            64 => {
                let pages = vm.bytes.len() / 65536;
                let new = pages + s.pop().unwrap() as usize;
                if new > vm.max {
                    s.push(0xffffffff);
                } else {
                    vm.bytes.resize(new * 65536, 0);
                    s.push(pages as u64);
                }
            }
            65..=68 => s.push(i.arg),
            91..=102 | 139..=166 | 168..=171 | 174..=191 => {
                let b = if fp(op).2 { s.pop().unwrap() } else { 0 };
                let a = s.pop().unwrap();
                s.push(floating(op, a, b, at)?);
            }
            _ => {
                let z = arithmetic(op, s, at)?;
                s.push(z);
            }
        }
    }
    Ok(None)
}

fn function(w: &Wasm, f: usize) -> Answer<(Vec<Instr>, usize)> {
    let (_, offset, data) = &w.code[f - w.imports.len()];
    let mut r = Input {
        data,
        offset: *offset,
    };
    let (ops, last, end) = tree(&mut r, 0, &mut 0)?;
    if last != 11 {
        return Err(("Else", end));
    }
    if !r.data.is_empty() {
        return Err(("Trailing", r.offset));
    }
    Ok((ops, end))
}
fn call(vm: &mut Machine, w: &Wasm, depth: usize, f: usize, mut vars: Vec<u64>) -> Answer<u64> {
    if vars.len() != w.types[w.funcs[f]].0.len() {
        return Err(("Type", 0));
    }
    let (ops, end) = function(w, f)?;
    vars.resize(vars.len() + w.code[f - w.imports.len()].0.len(), 0);
    let mut s = vec![];
    sequence(vm, w, depth, &ops, &mut s, &mut vars)?;
    vm.charge(end)?;
    Ok(if w.types[w.funcs[f]].1 == Void {
        0
    } else {
        s.pop().unwrap()
    })
}
fn execute(data: &[u8]) -> Answer<String> {
    named(data, "run")
}
fn named(data: &[u8], name: &str) -> Answer<String> {
    let w = parse(data)?;
    validate(&w)?;
    let f = w
        .exports
        .iter()
        .find(|(k, _)| k == name)
        .ok_or(("Export", 0))?
        .1;
    let mut vm = instantiate(&w)?;
    let v = call(&mut vm, &w, 1, f, vec![])?;
    report(vm, &w, format!("= {v}"))
}
fn instantiate(w: &Wasm) -> Answer<Machine> {
    for (i, (ns, name)) in w.imports.iter().enumerate() {
        let p = w.import_at[i];
        if ns != "env" || w.memory.is_none() {
            return Err(("Import", p));
        }
        if w.types[w.funcs[i]] != (vec![I32, I32], I32) {
            return Err(("Signature", p));
        }
        if name != "sum" && name != "weighted" {
            return Err(("Import", p));
        }
    }
    let (min, max) = w.memory.unwrap_or_default();
    let globals = w.globals.iter().map(|g| g.2).collect();
    let mut table = vec![None; w.table.unwrap_or(0)];
    for (p, start, funcs) in &w.elems {
        if start + funcs.len() > table.len() {
            return Err(("Table", *p));
        }
        for (dst, &n) in table[*start..].iter_mut().zip(funcs) {
            *dst = Some(n);
        }
    }
    let mut vm = Machine {
        fuel: 100000,
        reads: 0,
        count: 0,
        bytes: vec![0; min * 65536],
        max,
        globals,
        table,
    };
    for &(at, addr, src) in &w.segments {
        vm.bytes
            .get_mut(addr..addr + src.len())
            .ok_or(("Bounds", at))?
            .copy_from_slice(src);
    }
    Ok(vm)
}
fn report(vm: Machine, w: &Wasm, mut text: String) -> Answer<String> {
    if w.memory.is_some() {
        text += &format!(
            " mem{} {:?}",
            vm.bytes.len() / 65536,
            &vm.bytes[..16.min(vm.bytes.len())]
        );
    }
    if !w.imports.is_empty() {
        text += &format!(" host {} {}", vm.reads, vm.count);
    }
    Ok(text)
}

fn require(stack: &mut Vec<T>, dead: bool, t: T, at: usize) -> Answer<T> {
    match stack.pop() {
        None if !dead => Err(("Stack", at)),
        Some(x) if x != Void && t != Void && x != t => Err(("Type", at)),
        None | Some(Void) => Ok(t),
        Some(x) => Ok(x),
    }
}

fn verify(
    w: &Wasm,
    ops: &[Instr],
    end: usize,
    result: T,
    locals: &[T],
    labels: &mut Vec<T>,
) -> Answer<()> {
    // Each recursive arm gets a private stack. Its parent is inaccessible.
    let mut s = vec![];
    let mut dead = false;
    for i in ops {
        let (n, p) = (i.arg as usize, i.pos);
        let mut pop = |t| require(&mut s, dead, t, p);
        match i.op {
            0 => {
                dead = true;
                s.clear();
            }
            1 => (),
            2..=4 => {
                if i.op == 4 {
                    pop(I32)?;
                }
                labels.push(if i.op == 3 { Void } else { i.result });
                verify(w, &i.yes, i.alt.unwrap_or(i.end), i.result, locals, labels)?;
                if i.alt.is_some() {
                    verify(w, &i.no, i.end, i.result, locals, labels)?;
                } else if i.op == 4 && i.result != Void {
                    return Err(("Else", i.end));
                }
                labels.pop();
                if i.result != Void {
                    s.push(i.result);
                }
            }
            12..=15 => {
                let target = |d| labels.iter().rev().nth(d).copied().ok_or(("Label", p));
                let expected = if i.op == 15 { labels[0] } else { target(n)? };
                if matches!(i.op, 13 | 14) {
                    pop(I32)?;
                }
                for &d in &i.targets {
                    if target(d)? != expected {
                        return Err(("Type", p));
                    }
                }
                if expected != Void {
                    pop(expected)?;
                }
                if i.op != 13 {
                    s.clear();
                    dead = true;
                } else if expected != Void {
                    s.push(expected);
                }
            }
            16 | 17 => {
                let k = if i.op == 16 {
                    *w.funcs.get(n).ok_or(("Index", p))?
                } else {
                    if w.table.is_none() {
                        return Err(("Table", p));
                    }
                    if n >= w.types.len() {
                        return Err(("Index", p));
                    }
                    pop(I32)?;
                    n
                };
                let (args, t) = &w.types[k];
                for &a in args.iter().rev() {
                    pop(a)?;
                }
                if *t != Void {
                    s.push(*t);
                }
            }
            35 | 36 => {
                let &(t, mutable, _) = w.globals.get(n).ok_or(("Index", p))?;
                if i.op == 35 {
                    s.push(t);
                } else if !mutable {
                    return Err(("Immutable", p));
                } else {
                    pop(t)?;
                }
            }
            26 => {
                pop(Void)?;
            }
            27 => {
                pop(I32)?;
                let a = pop(Void)?;
                let b = pop(a)?;
                s.push(b);
            }
            32..=34 => {
                let t = *locals.get(n).ok_or(("Index", p))?;
                if i.op != 32 {
                    pop(t)?;
                }
                if i.op != 33 {
                    s.push(t);
                }
            }
            40..=64 => {
                if w.memory.is_none() {
                    return Err(("Memory", p));
                }
                if i.op < 63 {
                    let (size, t, _) = layout(i.op);
                    if i.align > size.ilog2() as usize {
                        return Err(("Alignment", p));
                    }
                    if i.op >= 54 {
                        pop(t)?;
                    }
                    pop(I32)?;
                    if i.op < 54 {
                        s.push(t);
                    }
                } else {
                    if i.op == 64 {
                        pop(I32)?;
                    }
                    s.push(I32);
                }
            }
            67 => s.push(F32),
            68 => s.push(F64),
            91..=102 | 139..=166 | 168..=171 | 174..=191 => {
                let (t, v, two) = fp(i.op);
                pop(t)?;
                if two {
                    pop(t)?;
                }
                s.push(v);
            }
            65 => s.push(I32),
            66 => s.push(I64),
            op => {
                let t = if matches!(op,80..=90|121..=138|167) {
                    I64
                } else {
                    I32
                };
                if matches!(op,70..=79|81..=90|106..=120|124..=138) {
                    pop(t)?;
                }
                pop(t)?;
                s.push(if matches!(op, 121..=138 | 172 | 173) {
                    I64
                } else {
                    I32
                });
            }
        }
    }
    if result != Void {
        require(&mut s, dead, result, end)?;
    }
    if s.is_empty() {
        Ok(())
    } else {
        Err(("Stack", end))
    }
}
fn validate(w: &Wasm) -> Answer<()> {
    for f in w.imports.len()..w.funcs.len() {
        let (ops, end) = function(w, f)?;
        let (params, t) = &w.types[w.funcs[f]];
        let mut vars = params.clone();
        vars.extend(&w.code[f - w.imports.len()].0);
        verify(w, &ops, end, *t, &vars, &mut vec![*t])?;
    }
    Ok(())
}

impl Machine {
    fn charge(&mut self, at: usize) -> Answer<()> {
        self.fuel = self.fuel.checked_sub(1).ok_or(("Fuel", at))?;
        Ok(())
    }
}

struct Machine {
    fuel: usize,
    reads: usize,
    count: usize,
    globals: Vec<u64>,
    table: Vec<Option<usize>>,
    bytes: Vec<u8>,
    max: usize,
}
fn layout(op: u8) -> (usize, T, bool) {
    let widths = [
        4, 8, 4, 8, 1, 1, 2, 2, 1, 1, 2, 2, 4, 4, 4, 8, 4, 8, 1, 2, 1, 2, 4,
    ];
    let t = match op {
        41 | 48..=53 | 55 | 60..=62 => I64,
        42 | 56 => F32,
        43 | 57 => F64,
        _ => I32,
    };
    (
        widths[(op - 40) as usize],
        t,
        matches!(op, 44 | 46 | 48 | 50 | 52),
    )
}
fn offset(r: &mut Input) -> Answer<usize> {
    r.require(65)?;
    let n = r.int(32, true)? as u32;
    r.require(11)?;
    Ok(n as usize)
}
fn bounds(r: &mut Input, cap: usize) -> Answer<(usize, usize)> {
    let p = r.offset;
    let flag = r.byte()?;
    if flag > 1 {
        return Err(("Limits", p));
    }
    let min = r.num(cap)?;
    let max = if flag == 0 { cap } else { r.num(cap)? };
    if min > max {
        return Err(("Limits", p));
    }
    Ok((min, max))
}

fn literal(r: &mut Input, op: u8) -> Answer<u64> {
    let mut bytes = [0; 8];
    let width = if op == 67 { 4 } else { 8 };
    bytes[..width].copy_from_slice(r.take(width)?);
    Ok(u64::from_le_bytes(bytes))
}
fn fp(op: u8) -> (T, T, bool) {
    match op {
        91..=96 => (F32, I32, true),
        97..=102 => (F64, I32, true),
        139..=152 => (F32, F32, op >= 146),
        153..=166 => (F64, F64, op >= 160),
        168 | 169 | 188 => (F32, I32, false),
        170 | 171 => (F64, I32, false),
        174 | 175 => (F32, I64, false),
        176 | 177 | 189 => (F64, I64, false),
        178 | 179 | 190 => (I32, F32, false),
        180 | 181 => (I64, F32, false),
        182 => (F64, F32, false),
        183 | 184 => (I32, F64, false),
        185 | 186 | 191 => (I64, F64, false),
        187 => (F32, F64, false),
        _ => unreachable!(),
    }
}
fn floating(op: u8, a: u64, b: u64, at: usize) -> Answer<u64> {
    let (input, out, _) = fp(op);
    macro_rules! math {
        ($t:ty, $u:ty, $x:expr, $y:expr) => {{
            let x = $x;
            let y = $y;
            if op <= 102 {
                return Ok(match (op - 91) % 6 {
                    0 => x == y,
                    1 => x != y,
                    2 => x < y,
                    3 => x > y,
                    4 => x <= y,
                    _ => x >= y,
                } as u64);
            }
            let v = match (op - 139) % 14 {
                0 => return Ok(x.abs().to_bits() as u64),
                1 => return Ok((-x).to_bits() as u64),
                2 => x.ceil(),
                3 => x.floor(),
                4 => x.trunc(),
                5 => x.round_ties_even(),
                6 => x.sqrt(),
                7 => x + y,
                8 => x - y,
                9 => x * y,
                10 => x / y,
                11 | 12 if x.is_nan() || y.is_nan() => <$t>::NAN,
                11 => {
                    if x.total_cmp(&y).is_lt() {
                        x
                    } else {
                        y
                    }
                }
                12 => {
                    if x.total_cmp(&y).is_gt() {
                        x
                    } else {
                        y
                    }
                }
                _ => return Ok(x.copysign(y).to_bits() as u64),
            };
            if v.is_nan() {
                <$t>::NAN.to_bits() as u64
            } else {
                v.to_bits() as u64
            }
        }};
    }
    let x = f32::from_bits(a as u32);
    let y = f64::from_bits(a);
    Ok(match op {
        91..=102 | 139..=166 if input == F32 => math!(f32, u32, x, f32::from_bits(b as u32)),
        91..=102 | 139..=166 => math!(f64, u64, y, f64::from_bits(b)),
        168..=177 => {
            let v = if input == F32 { x as f64 } else { y };
            if v.is_nan() {
                return Err(("InvalidConversion", at));
            }
            let n = v as i128;
            let valid = match (out, op % 2) {
                (I32, 0) => i32::try_from(n).is_ok(),
                (I32, _) => u32::try_from(n).is_ok(),
                (_, 0) => i64::try_from(n).is_ok(),
                _ => u64::try_from(n).is_ok(),
            };
            if !valid {
                return Err(("IntegerOverflow", at));
            }
            if out == I32 {
                n as u32 as u64
            } else {
                n as u64
            }
        }
        178..=182 => match op {
            178 => a as i32 as f32,
            179 => a as u32 as f32,
            180 => a as i64 as f32,
            181 => a as f32,
            _ if y.is_nan() => f32::NAN,
            _ => y as f32,
        }
        .to_bits() as u64,
        183..=187 => match op {
            183 => a as i32 as f64,
            184 => a as u32 as f64,
            185 => a as i64 as f64,
            186 => a as f64,
            _ if x.is_nan() => f64::NAN,
            _ => x as f64,
        }
        .to_bits(),
        _ => a,
    })
}

fn imported(vm: &mut Machine, w: &Wasm, f: usize, args: &[u64], at: usize) -> Answer<u64> {
    let p = args[0] as usize;
    let len = args[1] as usize;
    let data = vm.bytes.get(p..p + len).ok_or(("Bounds", at))?;
    vm.reads += 1;
    vm.count += len;
    let k = if w.imports[f].1 == "sum" { 1 } else { 31 };
    Ok(data
        .iter()
        .fold(0u32, |acc, b| acc.wrapping_mul(k).wrapping_add(*b as u32)) as u64)
}

fn series(data: &[u8]) -> Answer<String> {
    let mut r = Input { data, offset: 0 };
    let n = r.size()?;
    let w = parse(r.take(n)?)?;
    validate(&w)?;
    let mut jobs = vec![];
    for _ in 0..r.num(64)? {
        let pos = r.offset;
        let key = r.name()?;
        let f = w
            .exports
            .iter()
            .find(|(k, _)| k == &key)
            .ok_or(("Export", pos))?
            .1;
        let args = &w.types[w.funcs[f]].0;
        let at = r.offset;
        if r.size()? != args.len() {
            return Err(("Signature", at));
        }
        let mut values = vec![];
        for &t in args {
            let p = r.offset;
            if r.ty()? != t {
                return Err(("Type", p));
            }
            let value = match t {
                I32 | F32 => u32::from_le_bytes(r.take(4)?.try_into().unwrap()) as u64,
                _ => u64::from_le_bytes(r.take(8)?.try_into().unwrap()),
            };
            values.push(value);
        }
        jobs.push((pos, f, values));
    }
    if !r.data.is_empty() {
        return Err(("Trailing", r.offset));
    }
    let mut vm = instantiate(&w)?;
    let mut text = String::from("=");
    for (p, f, args) in jobs {
        let v = if f < w.imports.len() {
            imported(&mut vm, &w, f, &args, p)?
        } else {
            call(&mut vm, &w, 1, f, args)?
        };
        if w.types[w.funcs[f]].1 == Void {
            text += " void";
        } else {
            text += &format!(" {v}");
        }
    }
    report(vm, &w, text)
}
