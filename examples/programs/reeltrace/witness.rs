//! Independent Rust log comparison.
use std::collections::BTreeMap;
use std::io::{self, Read};
type Reply = Result<String, &'static str>;

fn number(s: &str) -> Result<usize, &'static str> {
    let n = coordinate(s)?;
    if n > 1_000_000_000_000 {
        return Err("number");
    }
    Ok(n)
}

fn coordinate(s: &str) -> Result<usize, &'static str> {
    if !s.bytes().all(|b| b.is_ascii_digit()) {
        return Err("number");
    }
    s.parse::<usize>()
        .ok()
        .filter(|x| *x <= 128_000_000_000_000)
        .ok_or("number")
}

fn name(s: &str) -> Result<&str, &'static str> {
    if s.len() > 16 || s.is_empty() || !s.bytes().all(|b| b == b'_' || b.is_ascii_alphanumeric()) {
        return Err("name");
    }
    Ok(s)
}

#[derive(Clone)]
struct Edge {
    parent: String,
    start: usize,
    size: usize,
    reversed: bool,
}

#[derive(Clone)]
struct Reel {
    size: usize,
    live: bool,
    parts: Vec<Edge>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
struct Piece {
    label: String,
    start: usize,
    end: usize,
    master: String,
    low: usize,
    high: usize,
    rev: bool,
}

impl Piece {
    fn text(&self) -> String {
        format!(
            "{}@{}-{}={}@{}-{}{}",
            self.label,
            self.start,
            self.end,
            self.master,
            self.low,
            self.high,
            if self.rev { "-" } else { "+" }
        )
    }
}

fn interval(a: &str, b: &str, n: usize) -> Result<(usize, usize), &'static str> {
    let (x, y) = (coordinate(a)?, coordinate(b)?);
    if x >= y || y > n {
        return Err("range");
    }
    Ok((x, y))
}

#[derive(Clone, Default)]
struct Shop {
    masters: BTreeMap<String, usize>,
    rolls: BTreeMap<String, Reel>,
    boxes: BTreeMap<String, Vec<String>>,
    scrap: BTreeMap<usize, (String, String)>,
    count: usize,
    revision: usize,
}

impl Shop {
    fn live(&self, key: &str) -> Result<usize, &'static str> {
        let reel = self.rolls.get(key).ok_or("unknown")?;
        if !reel.live {
            return Err("consumed");
        }
        Ok(reel.size)
    }

    fn origin<'a>(&'a self, mut key: &'a str, mut pos: usize) -> (&'a str, usize, bool) {
        let mut d = false;
        loop {
            let reel = &self.rolls[key];
            if reel.parts.is_empty() {
                return (key, pos, d);
            }
            for edge in &reel.parts {
                if pos < edge.size {
                    d ^= edge.reversed;
                    pos = edge.start
                        + if edge.reversed {
                            edge.size - 1 - pos
                        } else {
                            pos
                        };
                    key = &edge.parent;
                    break;
                }
                pos -= edge.size;
            }
        }
    }

    fn continuous(&self, left: &str, x: usize, right: &str, y: usize) -> bool {
        let (a, lo, d) = self.origin(left, x);
        let (b, hi, e) = self.origin(right, y);
        a == b && d == e && if d { hi + 1 == lo } else { lo + 1 == hi }
    }

    // Descend only through material in the requested part. After repeated
    // splits and rejoins the history is a DAG, so revisiting discarded
    // ranges would turn a short log into an exponential walk.
    fn cuts(&self, key: &str, lo: usize, hi: usize) -> Vec<usize> {
        let mut cuts = vec![];
        let mut offset = 0;
        for edge in &self.rolls[key].parts {
            let a = lo.max(offset);
            let b = hi.min(offset + edge.size);
            if lo < offset && offset < hi {
                cuts.push(offset);
            }
            if a < b {
                let mut x = a - offset;
                let mut y = b - offset;
                if edge.reversed {
                    (x, y) = (edge.size - y, edge.size - x);
                }
                for boundary in self.cuts(&edge.parent, edge.start + x, edge.start + y) {
                    let t = boundary - edge.start;
                    cuts.push(offset + if edge.reversed { edge.size - t } else { t });
                }
            }
            offset += edge.size;
        }
        cuts
    }

    fn boundaries(&self, key: &str) -> Vec<usize> {
        let mut cuts = self.cuts(key, 0, self.rolls[key].size);
        cuts.sort_unstable();
        cuts
    }

    fn locate(&self, kind: &str, key: &str) -> Result<(String, Vec<String>), &'static str> {
        match kind {
            "roll" => {
                self.live(name(key)?)?;
                Ok((format!("roll:{key}"), vec![key.into()]))
            }
            "box" => Ok((
                format!("box:{key}"),
                self.boxes.get(name(key)?).ok_or("unknown")?.clone(),
            )),
            "scrap" => {
                let n = number(key)?;
                let (reason, roll) = self.scrap.get(&n).ok_or("unknown")?;
                Ok((format!("scrap:{n}:{reason}"), vec![roll.clone()]))
            }
            _ => Err("kind"),
        }
    }

    fn pieces(&self, label: &str, rolls: &[String], x: usize, y: usize) -> Vec<Piece> {
        let mut parts: Vec<Piece> = Vec::new();
        let mut offset = 0;
        for roll in rolls {
            let size = self.rolls[roll].size;
            let mut cuts = self.boundaries(roll);
            cuts.push(size);
            let mut start = 0;
            for end in cuts {
                let a = x.max(offset + start);
                let b = y.min(offset + end);
                start = end;
                if a >= b {
                    continue;
                }
                let (m, i, rev) = self.origin(roll, a - offset);
                let (_, j, _) = self.origin(roll, b - offset - 1);
                let (low, high) = (i.min(j), i.max(j) + 1);
                if let Some(last) = parts.last_mut() {
                    if last.master == m
                        && last.rev == rev
                        && (if rev {
                            high == last.low
                        } else {
                            low == last.high
                        })
                    {
                        last.end = b;
                        last.low = last.low.min(low);
                        last.high = last.high.max(high);
                        continue;
                    }
                }
                parts.push(Piece {
                    label: label.into(),
                    start: a,
                    end: b,
                    master: m.into(),
                    low,
                    high,
                    rev,
                });
            }
            offset += size;
        }
        parts
    }

    fn destinations(&self) -> Vec<(String, Vec<String>)> {
        let mut bins = vec![];
        for (key, reel) in &self.rolls {
            if reel.live {
                bins.push(self.locate("roll", key).unwrap());
            }
        }
        for key in self.boxes.keys() {
            bins.push(self.locate("box", key).unwrap());
        }
        for line in self.scrap.keys() {
            bins.push(self.locate("scrap", &line.to_string()).unwrap());
        }
        bins
    }

    fn find(&self, key: &str, x: usize, y: usize) -> Vec<Piece> {
        let mut hits = vec![];
        for (label, seq) in self.destinations() {
            for mut p in self.pieces(&label, &seq, 0, usize::MAX) {
                if p.master != key || p.high <= x || y <= p.low {
                    continue;
                }
                let left = x.saturating_sub(p.low);
                let right = p.high.saturating_sub(y);
                p.start += if p.rev { right } else { left };
                p.end -= if p.rev { left } else { right };
                p.low += left;
                p.high -= right;
                hits.push(p);
            }
        }
        hits.sort_by_key(|p| p.low);
        hits
    }

    fn execute(&mut self, row: &[&str], _line: usize) -> Reply {
        match row {
            ["new", key, n] => {
                let key = name(key)?;
                let length = number(n)?;
                if length == 0 {
                    return Err("length");
                }
                if self.rolls.contains_key(key) {
                    return Err("used");
                }
                if self.count == 128 {
                    return Err("runs");
                }
                self.masters.insert(key.to_owned(), length);
                self.rolls.insert(
                    key.to_owned(),
                    Reel {
                        size: length,
                        live: true,
                        parts: vec![],
                    },
                );
                self.count += 1;
            }
            ["cut", old, n, left, right] => {
                let (old, at, left, right) =
                    (name(old)?, coordinate(n)?, name(left)?, name(right)?);
                let length = self.live(old)?;
                if at == 0 || at >= length {
                    return Err("range");
                }
                if left == right || self.rolls.contains_key(left) || self.rolls.contains_key(right)
                {
                    return Err("used");
                }
                let extra = self.continuous(old, at - 1, old, at) as usize;
                if self.count + extra > 128 {
                    return Err("runs");
                }
                self.rolls.get_mut(old).unwrap().live = false;
                for (key, start, size) in [(left, 0, at), (right, at, length - at)] {
                    let edge = Edge {
                        parent: old.to_owned(),
                        start,
                        size,
                        reversed: false,
                    };
                    self.rolls.insert(
                        key.to_owned(),
                        Reel {
                            size,
                            live: true,
                            parts: vec![edge],
                        },
                    );
                }
                self.count += extra;
            }
            ["rewind", old, new] => {
                let (old, new) = (name(old)?, name(new)?);
                let size = self.live(old)?;
                if self.rolls.contains_key(new) {
                    return Err("used");
                }
                self.rolls.get_mut(old).unwrap().live = false;
                let edge = Edge {
                    parent: old.to_owned(),
                    start: 0,
                    size,
                    reversed: true,
                };
                self.rolls.insert(
                    new.to_owned(),
                    Reel {
                        size,
                        live: true,
                        parts: vec![edge],
                    },
                );
            }
            ["splice", a, b, new] => {
                let (a, b, new) = (name(a)?, name(b)?, name(new)?);
                let (x, y) = (self.live(a)?, self.live(b)?);
                if a == b {
                    return Err("same");
                }
                if self.rolls.contains_key(new) {
                    return Err("used");
                }
                self.count -= self.continuous(a, x - 1, b, 0) as usize;
                let mut parts = vec![];
                for (parent, size) in [(a, x), (b, y)] {
                    self.rolls.get_mut(parent).unwrap().live = false;
                    parts.push(Edge {
                        parent: parent.into(),
                        start: 0,
                        size,
                        reversed: false,
                    });
                }
                self.rolls.insert(
                    new.into(),
                    Reel {
                        size: x + y,
                        live: true,
                        parts,
                    },
                );
            }
            ["?runs", key] => {
                self.live(name(key)?)?;
                let n = self
                    .boundaries(key)
                    .into_iter()
                    .filter(|&i| !self.continuous(key, i - 1, key, i))
                    .count();
                return Ok(format!("runs {}", n + 1));
            }
            [op @ ("pack" | "scrap"), old, target] => {
                let (key, target) = (name(old)?, name(target)?);
                self.live(key)?;
                self.rolls.get_mut(key).unwrap().live = false;
                if *op == "pack" {
                    if let Some(prior) = self.boxes.get(target).and_then(|v| v.last()) {
                        self.count -=
                            self.continuous(prior, self.rolls[prior].size - 1, key, 0) as usize;
                    }
                    self.boxes
                        .entry(target.into())
                        .or_default()
                        .push(key.into());
                } else {
                    self.scrap.insert(_line, (target.into(), key.into()));
                }
            }
            ["?size", kind, key] => {
                let (label, seq) = self.locate(kind, key)?;
                let size: usize = seq.iter().map(|r| self.rolls[r].size).sum();
                return Ok(format!("{label} {size}"));
            }
            ["?account"] => {
                let stock: usize = self.rolls.values().filter(|r| r.live).map(|r| r.size).sum();
                let packed: usize = self
                    .boxes
                    .values()
                    .flatten()
                    .map(|r| self.rolls[r].size)
                    .sum();
                let scrap: usize = self.scrap.values().map(|(_, r)| self.rolls[r].size).sum();
                return Ok(format!("stock {stock} packed {packed} scrap {scrap}"));
            }
            ["?back", kind, key, a, b] => {
                let (label, seq) = self.locate(kind, key)?;
                let size = seq.iter().map(|r| self.rolls[r].size).sum();
                let (x, y) = interval(a, b, size)?;
                let parts = self.pieces(&label, &seq, x, y);
                return Ok(format!(
                    "back {}",
                    parts.iter().map(Piece::text).collect::<Vec<_>>().join(" ")
                ));
            }
            ["?find", key, a, b] => {
                let size = self.masters.get(name(key)?).ok_or("unknown")?;
                let (x, y) = interval(a, b, *size)?;
                let mut words = vec!["find".to_owned()];
                let mut totals = vec![("stock".to_owned(), 0), ("scrap".to_owned(), 0)];
                for p in self.find(key, x, y) {
                    words.push(p.text());
                    let bucket = if p.label.starts_with("roll:") {
                        "stock"
                    } else if p.label.starts_with("scrap:") {
                        "scrap"
                    } else {
                        &p.label
                    };
                    let n = p.end - p.start;
                    if let Some((_, sum)) = totals.iter_mut().find(|(k, _)| k == bucket) {
                        *sum += n;
                    } else {
                        totals.push((bucket.to_owned(), n));
                    }
                }
                for (k, n) in totals {
                    words.push(format!("{k}={n}"));
                }
                return Ok(words.join(" "));
            }
            ["?audit"] => {
                let mut count = 0;
                let mut total = 0;
                for (key, n) in &self.masters {
                    let mut end = 0;
                    for part in self.find(key, 0, *n) {
                        assert_eq!(part.low, end);
                        end = part.high;
                        count += 1;
                    }
                    assert_eq!(end, *n);
                    total += n;
                }
                return Ok(format!("audit {count} {total}"));
            }
            ["?compare", key, a, b, w] => {
                let n = self.masters.get(name(key)?).ok_or("unknown")?;
                let (x, y) = interval(a, b, *n)?;
                let width = number(w)?;
                if !(1..=32).contains(&width) {
                    return Err("width");
                }
                let count = self.find(key, x, y).len();
                let bytes = self.masters.len() * 16
                    + (self.rolls.len() + self.boxes.len()) * 25
                    + self.scrap.len() * 33
                    + self.count * 82;
                return Ok(format!(
                    "scan {} index {count} copy {} share {bytes} pages {}",
                    self.count,
                    bytes * 2,
                    count.div_ceil(width) * 2
                ));
            }
            ["?ends", key] => {
                let length = self.live(name(key)?)?;
                let (a, x, _) = self.origin(key, 0);
                let (b, y, _) = self.origin(key, length - 1);
                return Ok(format!("ends {length} {a} {x} {b} {y}"));
            }
            ["?master", key] => {
                let n = self.masters.get(name(key)?).ok_or("unknown")?;
                return Ok(format!("master {key} {n}"));
            }
            _ => return Err("syntax"),
        }
        self.revision += 1;
        Ok(format!("ok {}", self.revision))
    }
}

#[derive(Clone)]
struct Reader {
    slot: usize,
    id: usize,
    width: usize,
    position: usize,
    saved: std::sync::Arc<Shop>,
    query: Vec<String>,
}

fn slot(s: &str) -> Result<usize, &'static str> {
    let id = number(s)?;
    if id > 1 {
        return Err("slot");
    }
    Ok(id)
}

impl Reader {
    fn parts(&self) -> Result<Vec<Piece>, &'static str> {
        let row: Vec<_> = self.query.iter().map(String::as_str).collect();
        let shop = &self.saved;
        match row.as_slice() {
            ["find", key, a, b] => {
                let n = shop.masters.get(name(key)?).ok_or("unknown")?;
                let (_, y) = interval(a, b, *n)?;
                Ok(shop.find(key, self.position, y))
            }
            ["back", kind, key, a, b] => {
                let (label, seq) = shop.locate(kind, key)?;
                let n = seq.iter().map(|r| shop.rolls[r].size).sum();
                let (_, y) = interval(a, b, n)?;
                Ok(shop.pieces(&label, &seq, self.position, y))
            }
            _ => Err("syntax"),
        }
    }

    fn page(&mut self) -> Result<(String, bool), &'static str> {
        let mut parts = self.parts()?;
        let more = parts.len() > self.width;
        parts.truncate(self.width);
        let start = self.position;
        self.position += parts.iter().map(|p| p.end - p.start).sum::<usize>();
        let next = if more {
            self.position.to_string()
        } else {
            "end".into()
        };
        let text = parts.iter().map(Piece::text).collect::<Vec<_>>().join(" ");
        Ok((
            format!(
                "page {}/{}@{}:{start}->{next} {text}",
                self.slot, self.id, self.saved.revision
            ),
            more,
        ))
    }
}

#[derive(PartialEq, Eq)]
struct Offer {
    request: usize,
    slot: usize,
    reader: usize,
    version: usize,
    start: usize,
    end: usize,
    more: bool,
    text: String,
}

fn propose(request: usize, slot: usize, cursor: Option<&Reader>) -> Offer {
    let mut result = Offer {
        request,
        slot,
        reader: 0,
        version: 0,
        start: 0,
        end: 0,
        more: false,
        text: format!("idle {slot}"),
    };
    if let Some(r) = cursor {
        let mut worker = r.clone();
        result.reader = r.id;
        result.version = r.saved.revision;
        result.start = r.position;
        (result.text, result.more) = worker.page().unwrap();
        result.end = worker.position;
    }
    result
}

fn validate(
    msg: &Offer,
    request: usize,
    slot: usize,
    cursor: Option<&Reader>,
) -> Result<(), &'static str> {
    if msg.slot != slot {
        return Err("slot");
    }
    if msg.request != request {
        return Err("request");
    }
    let expected = propose(request, slot, cursor);
    if msg.reader == 0 && cursor.is_some() {
        return Err("empty");
    }
    if msg.reader != expected.reader {
        return Err("reader");
    }
    if msg.version != expected.version {
        return Err("revision");
    }
    if msg.start != expected.start {
        return Err("position");
    }
    if msg != &expected {
        return Err("content");
    }
    Ok(())
}

#[derive(Default)]
struct Session {
    serial: usize,
    held: Option<Offer>,
    readers: [Option<Reader>; 2],
    shop: Shop,
    draft: Option<Shop>,
    failed: usize,
}

impl Session {
    fn round(&mut self, mode: &str, order: &str, action: &str) -> Reply {
        if !matches!(mode, "paired" | "serial") {
            return Err("mode");
        }
        if !matches!(order, "normal" | "reverse") {
            return Err("order");
        }
        if !matches!(
            action,
            "hold"
                | "late"
                | "request"
                | "slot"
                | "reader"
                | "revision"
                | "position"
                | "advance"
                | "direction"
                | "omit"
                | "serve"
        ) {
            return Err("action");
        }
        self.serial += 1;
        let id = self.serial;
        let [left, right] = &self.readers;
        let (first, mut second) = if mode == "paired" {
            std::thread::scope(|scope| {
                let worker = scope.spawn(|| propose(id, 0, left.as_ref()));
                let local = propose(id, 1, right.as_ref());
                (worker.join().unwrap(), local)
            })
        } else {
            (
                propose(id, 0, left.as_ref()),
                propose(id, 1, right.as_ref()),
            )
        };
        let reject = |why: &str| Ok(format!("round {id} reject {why}"));
        match action {
            "hold" => {
                if self.held.is_some() {
                    return reject("full");
                }
                self.held = Some(second);
                return Ok(format!("round {id} held"));
            }
            "late" => {
                let Some(old) = self.held.take() else {
                    return reject("absent");
                };
                second = old;
            }
            "request" => second.request -= 1,
            "slot" => second.slot = 0,
            "omit" => second = propose(id, 1, None),
            "serve" => (),
            _ if right.is_none() => return reject("idle"),
            "reader" => second.reader += 1,
            "revision" => second.version += 1,
            "position" => second.start += 1,
            "advance" => second.end += 1,
            "direction" => {
                // Flip the sign of the first hit without changing either range.
                let hit = second.text.split_whitespace().nth(2).unwrap();
                let end = second.text.find(hit).unwrap() + hit.len();
                let sign = if hit.ends_with('+') { "-" } else { "+" };
                second.text.replace_range(end - 1..end, sign);
            }
            _ => unreachable!(),
        }
        let offers = [first, second];
        for i in if order == "normal" { [0, 1] } else { [1, 0] } {
            if let Err(why) = validate(&offers[i], id, i, self.readers[i].as_ref()) {
                return reject(why);
            }
        }
        for (i, p) in offers.iter().enumerate() {
            if p.more {
                self.readers[i].as_mut().unwrap().position = p.end;
            } else {
                self.readers[i] = None;
            }
        }
        let pins = self.execute(&["?pins"], 0)?;
        Ok(format!(
            "round {id} {} | {} | {pins}",
            offers[0].text, offers[1].text
        ))
    }

    fn execute(&mut self, row: &[&str], i: usize) -> Reply {
        if row == ["commit"] {
            let mut draft = self.draft.take().ok_or("batch")?;
            let r = self.shop.revision;
            if self.failed != 0 {
                return Ok(format!("rollback {} {r}", self.failed));
            }
            if draft.revision == r {
                return Err("empty");
            }
            draft.revision = r + 1;
            self.shop = draft;
            return Ok(format!("ok {}", r + 1));
        }
        if let Some(draft) = self.draft.as_mut() {
            if self.failed != 0 {
                return Ok("skip".into());
            }
            if row.first().is_some_and(|w| w.starts_with('?')) {
                self.failed = i;
                return Err("syntax");
            }
            return match draft.execute(row, i) {
                Ok(_) => Ok("staged".into()),
                Err(e) => {
                    self.failed = i;
                    Err(e)
                }
            };
        }
        if row == ["begin"] {
            self.draft = Some(self.shop.clone());
            self.failed = 0;
            return Ok(format!("begin {}", self.shop.revision));
        }
        match row {
            ["?round", mode, order, action] => return self.round(mode, order, action),
            ["?pins"] => {
                let readers: Vec<_> = self.readers.iter().flatten().collect();
                if readers.is_empty() {
                    return Ok("pins".into());
                }
                return Ok(format!(
                    "pins {}={}",
                    readers[0].saved.revision,
                    readers.len()
                ));
            }
            ["?open", raw, w, way, rest @ ..] => {
                let s = slot(raw)?;
                let width = number(w)?;
                if !(1..=32).contains(&width) {
                    return Err("width");
                }
                if !matches!((*way, rest.len()), ("find", 3) | ("back", 4)) {
                    return Err("syntax");
                }
                let prior = self
                    .readers
                    .iter()
                    .flatten()
                    .next()
                    .map(|r| r.saved.clone());
                let saved = prior
                    .clone()
                    .filter(|old| old.revision == self.shop.revision)
                    .unwrap_or_else(|| std::sync::Arc::new(self.shop.clone()));
                let mut reader = Reader {
                    slot: s,
                    id: i,
                    width,
                    saved,
                    position: coordinate(row[row.len() - 2])?,
                    query: row[3..].iter().map(|s| s.to_string()).collect(),
                };
                let (text, more) = reader.page()?;
                if self.readers[s].is_some() {
                    return Err("busy");
                }
                if prior.is_some_and(|old| old.revision != self.shop.revision) {
                    return Err("retained");
                }
                if more {
                    self.readers[s] = Some(reader);
                }
                return Ok(text);
            }
            [op @ ("?next" | "?cancel"), raw, id, pos] => {
                let s = slot(raw)?;
                let (id, pos) = (number(id)?, coordinate(pos)?);
                let r = self.readers[s].as_mut().ok_or("stale")?;
                if r.id != id || r.position != pos {
                    return Err("stale");
                }
                if *op == "?cancel" {
                    let v = r.saved.revision;
                    self.readers[s] = None;
                    return Ok(format!("cancel {s}/{id}@{v}"));
                }
                let (text, more) = r.page()?;
                if !more {
                    self.readers[s] = None;
                }
                return Ok(text);
            }
            _ => (),
        }
        self.shop.execute(row, i)
    }
}

fn serve(lines: impl Iterator<Item = impl AsRef<str>>, out: &mut String) {
    let mut shop = Session::default();
    let (mut queries, mut commands) = (0, 0);
    for (i, line) in lines.enumerate() {
        let row: Vec<_> = line.as_ref().split_ascii_whitespace().collect();
        if row.first().is_some_and(|w| w.starts_with('?')) {
            queries += 1
        } else {
            commands += 1
        }
        let n = i + 1;
        if queries > 2048 || commands > 256 {
            out.push_str(&format!("{n} error records\n"));
            break;
        }
        let answer = shop
            .execute(&row, n)
            .unwrap_or_else(|e| format!("error {e}"));
        out.push_str(&format!("{n} {answer}\n"));
        if out.len() > 4000000 {
            return;
        }
    }
    if shop.draft.is_some() {
        out.push_str("error uncommitted\n");
    }
    out.push_str(".\n");
}

fn main() {
    let mut text = Vec::new();
    io::stdin().take(1000001).read_to_end(&mut text).unwrap();
    if text.len() > 1000000 {
        println!("error input");
        return;
    }
    if text.iter().any(|&c| c != 10 && !(32..=126).contains(&c)) {
        println!("error ascii");
        return;
    }
    let text = String::from_utf8(text).unwrap();
    let mut log = Vec::new();
    let mut out = String::new();
    for line in text.lines() {
        if line == "." {
            if log.first() == Some(&"+") {
                serve(log.iter().skip(1).map(|s: &&str| s.to_string()), &mut out);
            } else {
                serve(log.iter().copied(), &mut out);
            }
            if out.len() > 4000000 {
                println!("error output");
                return;
            }
            log.clear();
        } else {
            log.push(line);
        }
    }
    if !log.is_empty() {
        out.push_str("error terminator\n");
    }
    print!("{out}");
}
