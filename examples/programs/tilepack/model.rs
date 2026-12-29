mod worker;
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
        let s = self
            .tokens
            .next()
            .ok_or_else(|| format!("end {}", self.at))?;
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
        s.bytes()
            .map(|c| match c {
                b'0'..=b'3' => Ok(c - b'0'),
                _ => Err(format!("pixel {i}")),
            })
            .collect()
    }
}

fn digits(p: &[u8]) -> String {
    p.iter().map(|x| (x + 48) as char).collect()
}

fn solve(line: &str) -> Answer<String> {
    let mut r = Reader {
        tokens: line.split_whitespace(),
        at: 0,
    };
    let op = r.next()?;
    if op == "audit" {
        return audit(line.trim_start().strip_prefix("audit").unwrap());
    }
    if op == "play" {
        return playback(&mut r, None);
    }
    if op == "seek" {
        let args = [
            r.num(256)?,
            r.small(usize::MAX)?,
            r.small(usize::MAX)?,
            r.small(usize::MAX)?,
        ];
        return playback(&mut r, Some(args));
    }
    if op == "tiny" {
        let mut out = String::from("cost ");
        for _ in 0..r.num(1000)? {
            let frames: Vec<_> = r
                .next()?
                .as_bytes()
                .chunks(2)
                .map(|row| row.iter().map(|x| vec![x - 48; 4]).collect())
                .collect();
            let plan = schedule(&index(&frames, 2, 2)?, 2, true);
            out += &loads(&plan).to_string();
        }
        return Ok(out);
    }
    let s = r.num(usize::MAX)?;
    if ![2, 8].contains(&s) {
        return Err("side 1".into());
    }
    let w = r.num(64)?;
    let h = r.num(64)?;
    let k = r.num(64)?;
    let n = r.num(256)?;
    if w * h > 1024 {
        return Err("cells 3".into());
    }
    if w * h * n > 8192 || w * h * n * s * s > 65536 || w * h * n * k * n > 4000000 {
        return Err("work 5".into());
    }
    let mut frames = vec![vec![vec![]; w * h]; n];
    for frame in &mut frames {
        for y in 0..s * h {
            for (x, &v) in r.row(s * w)?.iter().enumerate() {
                frame[y / s * w + x / s].push(v);
            }
        }
    }
    if op == "scoped" || op == "serial" {
        return worker::run(&mut r, frames, s, w, h, k, op == "scoped");
    }
    if op == "full" || op == "changed" {
        return timed(&frames, s, w, h, k, op == "changed");
    }
    if op == "batch" {
        r.small(h)?;
        if r.tokens.next().is_some() {
            return Err(format!("extra {}", r.at));
        }
        let b = index(&frames, s, k)?;
        let text = write_file(s, w, h, k, &b, &schedule(&b, k, true));
        return Ok(format!("{} {text}", log_changes(&frames, w, s)));
    }
    if op == "why" {
        return explain(&index(&frames, s, k)?, k, r.small(usize::MAX)?);
    }
    if op == "edit" || op == "history" {
        return edits(&mut r, frames, s, w, h, k, op == "history");
    }
    if op == "pack" || op == "mix" {
        let mut out = String::from("bytes");
        for t in frames.iter().flatten() {
            out += &format!(" {}", hex(&encode(t, s)));
        }
        if op == "mix" {
            let side = 10 - s;
            let mut t = vec![];
            for _ in 0..side {
                t.extend(r.row(side)?);
            }
            out += &format!(" {}", hex(&encode(&t, side)));
        }
        if r.tokens.next().is_some() {
            return Err(format!("extra {}", r.at));
        }
        return Ok(out);
    }
    if r.tokens.next().is_some() {
        return Err(format!("extra {}", r.at));
    }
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
            let (v, f) = canonical(p, s);
            out += &format!(" {} {f} {}", hex(&v), digits(p));
        }
        return Ok(out);
    }
    let book = index(&frames, s, k)?;
    if op == "share" {
        let mut out = String::from("dict");
        for word in &book.dict {
            out += &format!(" {}", hex(word));
        }
        for (ids, need) in book.frames.iter().zip(&book.needs) {
            out += " need";
            for id in need {
                out += &format!(" {id}");
            }
            out += " cells";
            for (id, f) in ids {
                out += &format!(" {id} {f}");
            }
        }
        return Ok(out);
    }
    if op == "lowest" {
        return Ok(describe(&schedule(&book, k, false)));
    }
    if op == "best" {
        return Ok(describe(&schedule(&book, k, true)));
    }
    if op == "file" {
        return Ok(write_file(s, w, h, k, &book, &schedule(&book, k, true)));
    }
    Err("verb 0".into())
}

fn main() {
    for line in io::stdin().lock().lines() {
        let line = line.unwrap();
        if line.len() > 524288 {
            println!("err bytes 524288");
            break;
        }
        println!("{}", solve(&line).unwrap_or_else(|e| format!("err {e}")));
    }
}

fn encode(p: &[u8], s: usize) -> Vec<u8> {
    let mut v = vec![0; 2 * s];
    for (i, value) in p.iter().enumerate() {
        for b in 0..2 {
            if value & (1 << b) != 0 {
                v[b * s + i / s] |= 128 >> (i % s);
            }
        }
    }
    v
}

fn hex(v: &[u8]) -> String {
    v.iter().map(|x| format!("{x:02x}")).collect()
}

fn reflect(p: &[u8], s: usize, f: usize) -> Pixels {
    let mut result = p.to_vec();
    if f & 1 != 0 {
        result.chunks_mut(s).for_each(|row| row.reverse());
    }
    if f & 2 != 0 {
        for y in 0..s / 2 {
            for x in 0..s {
                result.swap(y * s + x, (s - y - 1) * s + x);
            }
        }
    }
    result
}

fn canonical(p: &[u8], s: usize) -> (Vec<u8>, usize) {
    (0..4)
        .map(|f| (encode(&reflect(p, s, f), s), f))
        .min()
        .unwrap()
}

struct Book {
    dict: Vec<Vec<u8>>,
    frames: Vec<Vec<(usize, usize)>>,
    needs: Vec<Vec<usize>>,
}

fn index(frames: &[Vec<Pixels>], s: usize, k: usize) -> Answer<Book> {
    use std::collections::BTreeSet;
    let mut words = BTreeSet::new();
    for tile in frames.iter().flatten() {
        words.insert(canonical(tile, s).0);
    }
    let dict: Vec<_> = words.into_iter().collect();
    let mut ids = vec![];
    let mut needs = vec![];
    for (t, frame) in frames.iter().enumerate() {
        let mut row = vec![];
        let mut seen = BTreeSet::new();
        for tile in frame {
            let (key, f) = canonical(tile, s);
            let id = dict.binary_search(&key).unwrap();
            row.push((id, f));
            seen.insert(id);
        }
        if seen.len() > k {
            return Err(format!("capacity {t} {} {k}", seen.len()));
        }
        needs.push(seen.into_iter().collect());
        ids.push(row);
    }
    Ok(Book {
        dict,
        frames: ids,
        needs,
    })
}

type Pair = (usize, usize);
type Plan = Vec<(Vec<Pair>, Vec<Pair>)>;

fn schedule(book: &Book, k: usize, ahead: bool) -> Plan {
    let mut slots = vec![None; k];
    let mut steps = vec![];
    for (t, need) in book.needs.iter().enumerate() {
        let mut writes = vec![];
        for &id in need {
            if slots.contains(&Some(id)) {
                continue;
            }
            let slot = slots.iter().position(Option::is_none).unwrap_or_else(|| {
                let mut eligible = (0..k).filter(|&i| !need.contains(&slots[i].unwrap()));
                if !ahead {
                    return eligible.next().unwrap();
                }
                eligible
                    .rev()
                    .max_by_key(|&i| {
                        book.needs[t + 1..]
                            .iter()
                            .position(|row| row.contains(&slots[i].unwrap()))
                            .unwrap_or(usize::MAX)
                    })
                    .unwrap()
            });
            slots[slot] = Some(id);
            writes.push((slot, id));
        }
        let draw = book.frames[t]
            .iter()
            .map(|&(id, f)| (slots.iter().position(|&x| x == Some(id)).unwrap(), f))
            .collect();
        steps.push((writes, draw));
    }
    steps
}

fn loads(plan: &Plan) -> usize {
    plan.iter().map(|(w, _)| w.len()).sum()
}

fn describe(plan: &Plan) -> String {
    let mut out = format!("loads {}", loads(plan));
    for (writes, draw) in plan {
        out += " load";
        for (a, b) in writes {
            out += &format!(" {a} {b}");
        }
        out += " draw";
        for (a, b) in draw {
            out += &format!(" {a} {b}");
        }
    }
    out
}

fn write_file(s: usize, w: usize, h: usize, k: usize, book: &Book, plan: &Plan) -> String {
    let mut out = format!("TP1 {s} {w} {h} {k} {} {}", plan.len(), book.dict.len());
    for key in &book.dict {
        out += &format!(" {}", hex(key));
    }
    for (writes, draws) in plan {
        out += &format!(" F {}", writes.len());
        for (a, b) in writes {
            out += &format!(" {a} {b}");
        }
        out += " D";
        for (a, b) in draws {
            out += &format!(" {a} {b}");
        }
    }
    out
}

impl Reader<'_> {
    fn tag(&mut self, tag: &str) -> Answer<()> {
        if self.next()? != tag {
            return Err(format!("tag {}", self.at - 1));
        }
        Ok(())
    }
    fn small(&mut self, hi: usize) -> Answer<usize> {
        let i = self.at;
        let x = self.next()?;
        if !x.bytes().all(|b| b.is_ascii_digit()) {
            return Err(format!("digit {i}"));
        }
        let v = x.parse().map_err(|_| format!("overflow {i}"))?;
        if v > hi {
            return Err(format!("range {i}"));
        }
        Ok(v)
    }
}

fn playback(r: &mut Reader, query: Option<[usize; 4]>) -> Answer<String> {
    r.tag("TP1")?;
    let s = r.small(usize::MAX)?;
    if s != 2 && s != 8 {
        return Err(format!("side {}", r.at - 1));
    }
    let w = r.num(64)?;
    let h = r.num(64)?;
    let k = r.num(64)?;
    let n = r.num(256)?;
    if w * h > 1024 {
        return Err(format!("cells {}", r.at - 3));
    }
    if w * h * n > 8192 || w * h * n * s * s > 65536 || w * h * n * k * n > 4000000 {
        return Err(format!("work {}", r.at - 1));
    }
    let count = r.num(w * h * n)?;
    let mut prev = "";
    let mut dict = vec![];
    for _ in 0..count {
        let at = r.at;
        let word = r.next()?;
        if word.len() != 4 * s {
            return Err(format!("length {at}"));
        }
        let mut v = vec![];
        for pair in word.as_bytes().chunks(2) {
            if !pair
                .iter()
                .all(|&b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase())
            {
                return Err(format!("hex {at}"));
            }
            let byte = u8::from_str_radix(std::str::from_utf8(pair).unwrap(), 16).unwrap();
            if s == 2 && byte % 64 != 0 {
                return Err(format!("padding {at}"));
            }
            v.push(byte);
        }
        if word <= prev {
            return Err(format!("order {at}"));
        }
        prev = word;
        let p: Pixels = (0..s * s)
            .map(|i| (v[i / s] >> (7 - i % s) & 1) + 2 * (v[s + i / s] >> (7 - i % s) & 1))
            .collect();
        dict.push(p);
    }
    let mut bank = vec![None; k];
    let mut since = vec![0; k];
    let mut focus = String::new();
    let [period, start, target, cell] = query.unwrap_or([1, 0, 0, 0]);
    if start > target || start % period != 0 {
        return Err("snapshot 2".into());
    }
    if target >= n {
        return Err("frame 3".into());
    }
    if cell >= w * h {
        return Err("cell 4".into());
    }
    let mut output = String::new();
    let mut cost = 0;
    for t in 0..n {
        r.tag("F")?;
        let mut written = vec![];
        for _ in 0..r.small(k)? {
            let j = r.small(k - 1)?;
            if written.contains(&j) {
                return Err(format!("duplicate {}", r.at - 1));
            }
            written.push(j);
            since[j] = t;
            bank[j] = Some(r.small(count - 1)?);
            cost += 1;
        }
        r.tag("D")?;
        output.push(' ');
        for y in 0..h {
            let mut row = vec![];
            for x in 0..w {
                let j = r.small(k - 1)?;
                let id = bank[j].ok_or_else(|| format!("empty {}", r.at - 1))?;
                let flip = r.small(3)?;
                if t == target && y * w + x == cell {
                    let key = hex(&encode(&dict[id], s));
                    focus = format!(
                        "from {start} at {t} slot {j} since {} bytes {key} flip {flip} pixels",
                        since[j]
                    );
                }
                row.push(reflect(&dict[id], s, flip));
            }
            for i in 0..s {
                for p in &row {
                    output += &digits(&p[i * s..i * s + s]);
                }
            }
        }
    }
    if r.tokens.next().is_some() {
        return Err(format!("extra {}", r.at));
    }
    if query.is_some() {
        return Ok(format!(
            "{focus} {}",
            output.split_whitespace().nth(target).unwrap()
        ));
    }
    Ok(format!("pixels {cost}{output}"))
}

fn edits(
    r: &mut Reader,
    mut frames: Vec<Vec<Pixels>>,
    s: usize,
    w: usize,
    h: usize,
    k: usize,
    detail: bool,
) -> Answer<String> {
    let mut out = String::from("edit");
    let mut book = index(&frames, s, k)?;
    let mut plan = schedule(&book, k, true);
    for _ in 0..r.num(8)? {
        let mut next = frames.clone();
        let t = r.small(frames.len() - 1)?;
        let x0 = r.small(w * s - 1)?;
        let y0 = r.small(h * s - 1)?;
        let dx = r.num(w * s - x0)?;
        let dy = r.num(h * s - y0)?;
        for y in y0..y0 + dy {
            for (x, pixel) in (x0..).zip(r.row(dx)?) {
                next[t][y / s * w + x / s][y % s * s + x % s] = pixel;
            }
        }
        match index(&next, s, k) {
            Err(e) => out += &format!(" reject {e}"),
            Ok(new) => {
                let after = schedule(&new, k, true);
                let writes = |b: &Book, p: &Plan, j: usize| -> Vec<_> {
                    p[j].0
                        .iter()
                        .map(|&(i, v)| (i, b.dict[v].clone()))
                        .collect()
                };
                let diff =
                    (0..frames.len()).find(|&j| writes(&new, &after, j) != writes(&book, &plan, j));
                if detail {
                    out += &format!(
                        " {} loads {}",
                        history(&book, &plan, &new, &after),
                        loads(&after)
                    );
                } else {
                    out += &format!(
                        " first {} loads {}",
                        diff.unwrap_or(frames.len()),
                        loads(&after)
                    );
                }
                frames = next;
                plan = after;
                book = new;
            }
        }
    }
    if r.tokens.next().is_some() {
        return Err(format!("extra {}", r.at));
    }
    Ok(format!("{out} {}", write_file(s, w, h, k, &book, &plan)))
}

fn log_changes(frames: &[Vec<Pixels>], w: usize, s: usize) -> String {
    let mut out = String::from("batch");
    for (t, row) in frames.iter().enumerate() {
        let mut changes = vec![];
        for (i, p) in row.iter().enumerate() {
            if t == 0 || *p != frames[t - 1][i] {
                let (key, f) = canonical(p, s);
                changes.push(format!(" {} {} {} {f}", i / w, i % w, hex(&key)));
            }
        }
        out += &format!(" frame {t} {}{}", changes.len(), changes.concat());
    }
    out
}

// Timing only. The ordinary witness above always scans later frames.
fn timed(
    frames: &[Vec<Pixels>],
    s: usize,
    w: usize,
    h: usize,
    k: usize,
    indexed: bool,
) -> Answer<String> {
    let begin = std::time::Instant::now();
    let mut keys: Vec<Vec<(Pixels, usize)>> = vec![];
    let mut packed = 0;
    let mut words = std::collections::BTreeSet::new();
    for (t, row) in frames.iter().enumerate() {
        let mut encoded = vec![];
        for (i, p) in row.iter().enumerate() {
            let key = if indexed && t > 0 && p == &frames[t - 1][i] {
                keys[t - 1][i].clone()
            } else {
                packed += 1;
                canonical(p, s)
            };
            words.insert(key.0.clone());
            encoded.push(key);
        }
        keys.push(encoded);
    }
    let dict: Vec<_> = words.into_iter().collect();
    let mut cells = vec![];
    let mut needs = vec![];
    for row in keys {
        let line: Vec<_> = row
            .into_iter()
            .map(|(p, f)| (dict.binary_search(&p).unwrap(), f))
            .collect();
        let mut ids: Vec<_> = line.iter().map(|x| x.0).collect();
        ids.sort();
        ids.dedup();
        if ids.len() > k {
            return Err(format!("capacity {} {} {k}", needs.len(), ids.len()));
        }
        cells.push(line);
        needs.push(ids);
    }
    let book = Book {
        dict,
        frames: cells,
        needs,
    };
    let mut uses = vec![std::collections::VecDeque::new(); book.dict.len()];
    if indexed {
        for (t, ids) in book.needs.iter().enumerate() {
            for &i in ids {
                uses[i].push_back(t);
            }
        }
    }
    let mut slots = vec![None; k];
    let mut visits = 0;
    let mut steps = vec![];
    for (t, ids) in book.needs.iter().enumerate() {
        let mut writes = vec![];
        for &id in ids {
            if slots.contains(&Some(id)) {
                continue;
            }
            let j = slots.iter().position(Option::is_none).unwrap_or_else(|| {
                (0..k)
                    .rev()
                    .filter(|&j| !ids.contains(&slots[j].unwrap()))
                    .max_by_key(|&j| {
                        if t + 1 == frames.len() {
                            return usize::MAX;
                        }
                        let v = slots[j].unwrap();
                        if indexed {
                            while uses[v].front().is_some_and(|&u| u <= t) {
                                visits += 1;
                                uses[v].pop_front();
                            }
                            visits += usize::from(!uses[v].is_empty());
                            return uses[v].front().copied().unwrap_or(usize::MAX);
                        }
                        for u in t + 1..frames.len() {
                            for &future in &book.needs[u] {
                                visits += 1;
                                if future == v {
                                    return u;
                                }
                            }
                        }
                        usize::MAX
                    })
                    .unwrap()
            });
            writes.push((j, id));
            slots[j] = Some(id);
        }
        let draw = book.frames[t]
            .iter()
            .map(|&(i, f)| (slots.iter().position(|x| *x == Some(i)).unwrap(), f))
            .collect();
        steps.push((writes, draw));
    }
    let text = write_file(s, w, h, k, &book, &steps);
    let elapsed = begin.elapsed().as_nanos();
    Ok(format!(
        "{elapsed} {packed} {visits} {} {} {text}",
        loads(&steps),
        text.len()
    ))
}

fn history(before: &Book, a: &Plan, after: &Book, b: &Plan) -> String {
    let show = |book: &Book, entry: Option<&Pair>| {
        entry.map_or_else(
            || "-".into(),
            |&(j, id)| format!("{j} {}", hex(&book.dict[id])),
        )
    };
    for (t, ((u, _), (v, _))) in a.iter().zip(b).enumerate() {
        for i in 0..u.len().max(v.len()) {
            let old = show(before, u.get(i));
            let new = show(after, v.get(i));
            if old != new {
                return format!("first {t} write {i} old {old} new {new}");
            }
        }
    }
    "same".into()
}

fn audit(text: &str) -> Answer<String> {
    let pixels = playback(
        &mut Reader {
            tokens: text.split_whitespace(),
            at: 1,
        },
        None,
    )?;
    let mut r = Reader {
        tokens: text.split_whitespace(),
        at: 1,
    };
    r.tag("TP1")?;
    let s = r.num(8)?;
    let w = r.num(64)?;
    let h = r.num(64)?;
    let k = r.num(64)?;
    let n = r.num(256)?;
    let mut original = Book {
        dict: vec![],
        frames: vec![],
        needs: vec![],
    };
    for _ in 0..r.num(w * h * n)? {
        let word = r.next()?;
        original.dict.push(
            (0..word.len())
                .step_by(2)
                .map(|i| u8::from_str_radix(&word[i..i + 2], 16).unwrap())
                .collect(),
        );
    }
    let mut plan = vec![];
    for _ in 0..n {
        r.tag("F")?;
        let mut writes = vec![];
        for _ in 0..r.small(k)? {
            writes.push((r.small(k - 1)?, r.small(w * h * n - 1)?));
        }
        r.tag("D")?;
        for _ in 0..2 * w * h {
            r.next()?;
        }
        plan.push((writes, vec![]));
    }
    let mut frames = vec![];
    for screen in pixels.split_whitespace().skip(2) {
        let mut tiles = vec![vec![]; w * h];
        for (i, v) in screen.bytes().enumerate() {
            tiles[(i / (w * s)) / s * w + (i % (w * s)) / s].push(v - 48);
        }
        frames.push(tiles);
    }
    let book = index(&frames, s, k)?;
    let best = schedule(&book, k, true);
    Ok(format!(
        "audit loads {} minimum {} extra {} {}",
        loads(&plan),
        loads(&best),
        loads(&plan) - loads(&best),
        history(&original, &plan, &book, &best)
    ))
}

fn explain(book: &Book, k: usize, t: usize) -> Answer<String> {
    if t >= book.frames.len() {
        return Err(format!("frame {t}"));
    }
    let plan = schedule(book, k, true);
    let mut slots = vec![None; k];
    for (writes, _) in &plan[..t] {
        for &(j, id) in writes {
            slots[j] = Some(id);
        }
    }
    let mut out = format!("at {t} writes {}", plan[t].0.len());
    for &(j, id) in &plan[t].0 {
        out += &format!(" load {} into {j}", hex(&book.dict[id]));
        for (slot, v) in slots.iter().enumerate() {
            out += &format!(" slot {slot} ");
            if let Some(x) = *v {
                out += &hex(&book.dict[x]);
                if book.needs[t].contains(&x) {
                    out += " pinned";
                } else if let Some(u) =
                    (t + 1..book.needs.len()).find(|&u| book.needs[u].contains(&x))
                {
                    out += &format!(" next {u}");
                } else {
                    out += " never";
                }
            } else {
                out += "empty";
            }
        }
        slots[j] = Some(id);
    }
    Ok(out)
}
