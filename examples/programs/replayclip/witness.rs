//! Standalone Rust comparison. Read the same ASCII script from stdin.
use std::collections::VecDeque;
use std::fmt::Write;
use std::io::{self, Read};
use std::sync::Arc;
type Frame = (usize, Arc<Vec<u8>>);

type Problem = (usize, &'static str);
type Answer<T> = Result<T, Problem>;

struct Fields<'a> {
    words: std::str::Split<'a, char>,
    column: usize,
}

impl<'a> Fields<'a> {
    fn word(&mut self) -> &'a str {
        let word = self.words.next().unwrap_or("");
        self.column += word.len() + 1;
        word
    }

    fn num(&mut self, low: usize, high: usize) -> Answer<usize> {
        let at = self.column;
        let s = self.word();
        if s.is_empty() {
            return Err((at, "number"));
        }
        let mut value = 0;
        for ch in s.chars() {
            value = value * 10 + ch.to_digit(10).ok_or((at, "number"))? as usize;
            if value > high {
                return Err((at, "range"));
            }
        }
        if value < low {
            return Err((at, "range"));
        }
        Ok(value)
    }

    fn done(&mut self) -> Answer<()> {
        if self.words.next().is_some() {
            return Err((self.column, "extra"));
        }
        Ok(())
    }
}

fn hex(bytes: &[u8]) -> String {
    let mut s = String::new();
    for b in bytes {
        write!(s, "{b:02x}").unwrap();
    }
    s
}

struct Request {
    name: usize,
    left: usize,
    slot: usize,
    prev: Vec<u8>,
    sent: usize,
    ready: bool,
    frames: VecDeque<Frame>,
}

#[derive(Default)]
struct Stats {
    enabled: bool,
    stored: usize,
    copies: usize,
    history: usize,
    peak_history: usize,
    peak_packets: usize,
    sent: usize,
    discarded: usize,
    completed: usize,
    cancelled: usize,
}
impl Stats {
    fn add_history(&mut self, count: usize) {
        self.history += count;
        self.peak_history = self.peak_history.max(self.history);
    }
    fn shutdown(&self, steps: usize, drain: usize, size: usize) {
        assert_eq!(self.history, 0);
        if self.enabled {
            println!(
                "peak {} {} {}",
                self.stored * size,
                self.peak_history * size,
                self.peak_packets * size
            );
            println!(
                "traffic {} {}",
                self.copies * size,
                (self.sent + self.discarded) * size * 2
            );
            println!(
                "shutdown {steps} {drain} {} {} {} {}",
                self.sent, self.discarded, self.completed, self.cancelled
            );
        }
    }
}

#[derive(Default, Clone, Copy)]
enum Workers {
    #[default]
    Serial,
    Forward,
    Reverse,
}

enum Reply {
    Waiting,
    Data(usize, Vec<u8>),
    Finished,
}

#[derive(Default)]
struct Capture {
    workers: Workers,
    ledger: bool,
    w: usize,
    h: usize,
    fps: usize,
    window: usize,
    used: std::collections::HashSet<usize>,
    pending: Vec<Request>,
    trace: bool,
    streaming: bool,
    shared: bool,
    copy_stats: bool,
    steps: usize,
    stats: Stats,
    generation: [usize; 4],
    audit: Option<(usize, usize, Vec<u8>)>,
    next: usize,
    frames: VecDeque<Frame>,
}

impl Capture {
    fn observe(&mut self) {
        if self.stats.enabled {
            let stored = if self.copy_stats {
                self.frames.len() + self.pending.iter().map(|r| r.frames.len()).sum::<usize>()
            } else {
                self.ids().len()
            };
            self.stats.stored = self.stats.stored.max(stored);
        }
    }

    fn finish(&mut self, end: bool) {
        let (ready, rest) = self
            .pending
            .drain(..)
            .partition::<Vec<_>, _>(|r| !r.ready && (end || r.left == 0));
        self.pending = rest;
        for mut r in ready {
            let first = r.frames.front().unwrap().0;
            let last = r.frames.back().unwrap().0;
            if self.streaming {
                println!(
                    "begin {} {first} {last} {} {} {} {} {} {} {}",
                    r.name,
                    self.w,
                    self.h,
                    self.fps,
                    r.frames.len(),
                    (r.left != 0) as u8,
                    r.slot,
                    self.generation[r.slot]
                );
                r.ready = true;
                self.pending.push(r);
                continue;
            }
            println!(
                "clip {} {first} {last} {} {} {} {} {}",
                r.name,
                self.w,
                self.h,
                self.fps,
                r.frames.len(),
                (r.left != 0) as u8
            );
            let mut prev: Vec<u8> = Vec::new();
            for (id, frame) in r.frames {
                let raw = Arc::unwrap_or_clone(frame);
                if self.trace {
                    let (tag, data) = if prev.is_empty() {
                        ("raw", raw.clone())
                    } else {
                        ("xor", raw.iter().zip(&prev).map(|(a, b)| a ^ b).collect())
                    };
                    println!("packet {} {id} {tag} {}", r.name, hex(&data));
                }
                println!("{}", hex(&raw));
                prev = raw;
            }
        }
    }

    fn ids(&self) -> std::collections::BTreeSet<usize> {
        let mut held = std::collections::BTreeSet::new();
        for (id, _) in &self.frames {
            held.insert(*id);
        }
        for r in &self.pending {
            for (id, _) in &r.frames {
                held.insert(*id);
            }
        }
        held
    }

    fn held(&self) {
        let held = self.ids();
        print!("held");
        for id in held {
            print!(" {id}");
        }
        println!();
    }

    fn released(&self, name: usize, id: usize) {
        if !self.ledger {
            return;
        }
        let window = self.frames.iter().any(|f| f.0 == id);
        let claims = self
            .pending
            .iter()
            .filter(|r| r.frames.iter().any(|f| f.0 == id))
            .count();
        println!("release {name} {id} {}", claims + usize::from(window));
    }

    fn evict(&mut self) {
        let (id, _) = self.frames.pop_front().unwrap();
        self.released(0, id);
    }

    fn cancel(&mut self, name: usize) -> Answer<()> {
        let i = self
            .pending
            .iter()
            .position(|r| r.name == name)
            .ok_or((1, "missing"))?;
        let r = self.pending.remove(i);
        for (id, _) in r.frames {
            self.released(name, id);
        }
        if !r.prev.is_empty() {
            self.stats.history -= 2;
        }
        self.stats.cancelled += 1;
        println!("cancelled {name} {}", r.sent);
        Ok(())
    }

    fn reply(&self, slot: usize, mask: usize) -> Reply {
        let Some(r) = self.pending.iter().find(|r| r.slot == slot && r.ready) else {
            return Reply::Waiting;
        };
        if mask & (1 << slot) == 0 {
            return Reply::Waiting;
        }
        let Some((id, raw)) = r.frames.front() else {
            return Reply::Finished;
        };
        let payload = if r.prev.is_empty() {
            raw.to_vec()
        } else {
            raw.iter().zip(&r.prev).map(|(a, b)| a ^ b).collect()
        };
        Reply::Data(*id, payload)
    }

    fn batch(&self, mask: usize) -> Vec<Reply> {
        if matches!(self.workers, Workers::Serial) {
            return (0..4).map(|slot| self.reply(slot, mask)).collect();
        }
        std::thread::scope(|scope| {
            let mut handles = Vec::new();
            for pos in 0..4 {
                let slot = if matches!(self.workers, Workers::Reverse) {
                    3 - pos
                } else {
                    pos
                };
                handles.push(scope.spawn(move || self.reply(slot, mask)));
            }
            if matches!(self.workers, Workers::Reverse) {
                handles.reverse();
            }
            handles.into_iter().map(|job| job.join().unwrap()).collect()
        })
    }

    fn step(&mut self, mask: usize, cancel: usize) {
        let batch = self.batch(mask);
        self.steps += 1;
        let mut count = 0;
        for r in &self.pending {
            if mask & (1 << r.slot) != 0 && r.ready && !r.frames.is_empty() {
                count += 1;
                if r.prev.is_empty() {
                    self.stats.add_history(1);
                }
            }
        }
        self.stats.peak_packets = self.stats.peak_packets.max(count);
        if self.trace {
            println!("joined {} 4", self.steps);
        }
        let mut discard = None;
        if cancel > 0 {
            let req = self.pending.iter().find(|r| r.name == cancel).unwrap();
            if req.ready && mask & (1 << req.slot) != 0 && !req.frames.is_empty() {
                discard = Some(req.slot);
                self.stats.discarded += 1;
                if req.prev.is_empty() {
                    self.stats.history -= 1;
                }
            }
            self.cancel(cancel).unwrap();
        }
        for (slot, reply) in batch.into_iter().enumerate() {
            if Some(slot) == discard {
                assert!(matches!(reply, Reply::Data(_, _)));
                println!("discard {} {slot} {cancel} {}", self.steps, self.w * self.h);
                continue;
            }
            if matches!(reply, Reply::Waiting) {
                continue;
            }
            let Some(i) = self.pending.iter().position(|r| r.slot == slot && r.ready) else {
                assert!(matches!(reply, Reply::Finished) && cancel != 0);
                continue;
            };
            let r = &mut self.pending[i];
            if let Reply::Data(id, bytes) = reply {
                let (expected, frame) = r.frames.pop_front().unwrap();
                assert_eq!(expected, id);
                let raw = Arc::unwrap_or_clone(frame);
                let tag = if r.prev.is_empty() { "raw" } else { "xor" };
                println!("packet {} {id} {tag} {}", r.name, hex(&bytes));
                println!("row {} {id} {}", r.name, hex(&raw));
                if r.prev.is_empty() {
                    self.stats.add_history(1);
                }
                self.stats.sent += 1;
                r.prev = raw;
                r.sent += 1;
                let name = r.name;
                self.released(name, id);
            } else {
                assert!(r.frames.is_empty());
                println!("finish {} {}", r.name, r.sent);
                self.stats.completed += 1;
                self.stats.history -= 2;
                self.pending.remove(i);
            }
        }
        self.held();
    }

    fn line(&mut self, line: &str) -> Answer<()> {
        let mut f = Fields {
            words: line.split(' '),
            column: 1,
        };
        let cmd = f.word();
        if cmd == "video" {
            if self.w > 0 {
                return Err((1, "open"));
            }
            let next = Self {
                w: f.num(1, 64)?,
                h: f.num(1, 64)?,
                fps: f.num(1, 240)?,
                window: f.num(1, 32)?,
                ..Self::default()
            };
            f.done()?;
            *self = next;
            return Ok(());
        }
        if self.w == 0 {
            return Err((1, "closed"));
        }
        match cmd {
            "end" => {
                f.done()?;
                self.finish(true);
                while !self.frames.is_empty() {
                    self.evict();
                }
                let start = self.steps;
                while !self.pending.is_empty() {
                    self.step(15, 0);
                }
                self.stats
                    .shutdown(self.steps, self.steps - start, self.w * self.h);
                self.w = 0;
            }
            "live" | "flat" => {
                f.done()?;
                let (a, b) = if cmd == "flat" {
                    (&self.frames.make_contiguous()[..], &[][..])
                } else {
                    self.frames.as_slices()
                };
                for (id, raw) in a.iter().chain(b) {
                    println!("frame {id} {}", hex(raw));
                }
            }
            "workers" => {
                let col = f.column;
                let workers = match f.word() {
                    "serial" => Workers::Serial,
                    "forward" => Workers::Forward,
                    "reverse" => Workers::Reverse,
                    _ => return Err((col, "workers")),
                };
                f.done()?;
                if !self.streaming || self.next != 0 || self.steps != 0 {
                    return Err((1, "mode"));
                }
                self.workers = workers;
            }
            "ledger" => {
                f.done()?;
                if !self.streaming || self.next != 0 || self.steps != 0 {
                    return Err((1, "mode"));
                }
                self.ledger = true;
            }
            "layout" => {
                let col = f.column;
                let shared = match f.word() {
                    "copy" => false,
                    "shared" => true,
                    _ => return Err((col, "layout")),
                };
                f.done()?;
                if !self.streaming || self.next != 0 {
                    return Err((1, "mode"));
                }
                self.shared = shared;
                self.copy_stats = !shared;
            }
            "stats" => {
                f.done()?;
                if !self.streaming || self.next != 0 {
                    return Err((1, "mode"));
                }
                self.stats.enabled = true;
            }
            "stream" => {
                f.done()?;
                self.streaming = true;
            }
            "step" | "race" => {
                let mask = f.num(0, 15)?;
                let cancel = if cmd == "race" { f.num(1, 4095)? } else { 0 };
                f.done()?;
                if !self.streaming {
                    return Err((1, "mode"));
                }
                if cancel > 0 && self.pending.iter().all(|r| r.name != cancel) {
                    return Err((1, "missing"));
                }
                self.step(mask, cancel);
            }
            "trace" => {
                f.done()?;
                self.trace = true;
            }
            "audit" => {
                let name = f.num(1, 4095)?;
                let first = f.num(0, 4095)?;
                f.done()?;
                self.audit = Some((name, first, vec![]));
            }
            "cancel" => {
                let name = f.num(1, 4095)?;
                f.done()?;
                self.cancel(name)?;
            }
            "packet" | "inject" => {
                let origin = if cmd == "inject" {
                    Some((f.num(0, 3)?, f.num(1, 4095)?))
                } else {
                    None
                };
                let name = f.num(1, 4095)?;
                let id = f.num(0, 4095)?;
                let col = f.column;
                let delta = match f.word() {
                    "raw" => false,
                    "xor" => true,
                    _ => return Err((col, "kind")),
                };
                let start = f.column;
                let word = f.word();
                f.done()?;
                let size = self.w * self.h * 2;
                if word.len() != size {
                    return Err((start + size.min(word.len()), "length"));
                }
                if let Some(i) = word.bytes().position(|b| !b.is_ascii_hexdigit()) {
                    return Err((start + i, "digit"));
                }
                if let Some((slot, generation)) = origin {
                    if generation != self.generation[slot] {
                        return Err((1, "generation"));
                    }
                    let req = self
                        .pending
                        .iter()
                        .find(|r| r.slot == slot && r.ready && r.name == name)
                        .ok_or((1, "identity"))?;
                    if req.frames.front().map(|f| f.0) != Some(id) {
                        return Err((1, "sequence"));
                    }
                    if delta == req.prev.is_empty() {
                        return Err((1, "kind"));
                    }
                    return Err((1, "unsolicited"));
                }
                let (wanted, next, prev) = self.audit.as_mut().ok_or((1, "identity"))?;
                if name != *wanted {
                    return Err((1, "identity"));
                }
                if id != *next {
                    return Err((1, "sequence"));
                }
                if delta == prev.is_empty() {
                    return Err((1, "kind"));
                }
                *prev = (0..size)
                    .step_by(2)
                    .map(|i| {
                        let b = u8::from_str_radix(&word[i..i + 2], 16).unwrap();
                        if delta {
                            b ^ prev[i / 2]
                        } else {
                            b
                        }
                    })
                    .collect();
                *next += 1;
                println!("row {name} {id} {}", hex(prev));
            }
            "save" => {
                let name = f.num(1, 4095)?;
                let past = f.num(1, self.window)?;
                let left = if f.words.clone().next().is_some() {
                    f.num(0, 32)?
                } else {
                    0
                };
                f.done()?;
                if self.next == 0 {
                    return Err((1, "empty"));
                }
                if self.used.contains(&name) {
                    return Err((6, "name"));
                }
                if self.pending.len() == 4 {
                    return Err((1, "full"));
                }
                self.used.insert(name);
                let take = past.min(self.frames.len());
                let frames: VecDeque<_> = self
                    .frames
                    .iter()
                    .skip(self.frames.len() - take)
                    .map(|(id, raw)| {
                        (
                            *id,
                            if self.shared {
                                raw.clone()
                            } else {
                                Arc::new((**raw).clone())
                            },
                        )
                    })
                    .collect();
                if self.copy_stats {
                    self.stats.copies += take;
                }
                let slot = (0..4)
                    .find(|s| self.pending.iter().all(|r| r.slot != *s))
                    .unwrap();
                self.generation[slot] += 1;
                self.pending.push(Request {
                    name,
                    left,
                    frames,
                    slot,
                    prev: vec![],
                    sent: 0,
                    ready: false,
                });
                self.observe();
                self.finish(false);
            }
            "held" => {
                f.done()?;
                self.held();
            }
            "get" => {
                let id = f.num(0, 4095)?;
                f.done()?;
                let (_, raw) = self
                    .frames
                    .iter()
                    .find(|(n, _)| *n == id)
                    .ok_or((5, "missing"))?;
                println!("frame {id} {}", hex(raw));
            }
            _ => {
                let size = self.w * self.h * 2;
                if line.len() != size {
                    return Err((1 + size.min(line.len()), "length"));
                }
                if let Some(i) = line.bytes().position(|b| !b.is_ascii_hexdigit()) {
                    return Err((i + 1, "digit"));
                }
                let raw: Vec<u8> = (0..size)
                    .step_by(2)
                    .map(|i| u8::from_str_radix(&line[i..i + 2], 16).unwrap())
                    .collect();
                if self.next == 4096 {
                    return Err((1, "limit"));
                }
                if self.frames.len() == self.window {
                    self.evict();
                }
                let raw = Arc::new(raw);
                for r in &mut self.pending {
                    if r.ready {
                        continue;
                    }
                    r.frames.push_back((
                        self.next,
                        if self.shared {
                            raw.clone()
                        } else {
                            Arc::new((*raw).clone())
                        },
                    ));
                    if self.copy_stats {
                        self.stats.copies += 1;
                    }
                    r.left -= 1;
                }
                self.frames.push_back((self.next, raw));
                self.observe();
                self.finish(false);
                self.next += 1;
            }
        }
        Ok(())
    }
}

fn main() {
    let mut bytes = vec![];
    io::stdin().take(131073).read_to_end(&mut bytes).unwrap();
    if bytes.len() > 131072 {
        println!("error 0 131073 size");
        return;
    }
    let mut capture = Capture::default();
    let mut row = 0;
    for line in bytes.split_inclusive(|b| *b == b'\n') {
        row += 1;
        let line = line.strip_suffix(b"\n").unwrap_or(line);
        if let Some(at) = line.iter().position(|b| !b.is_ascii()) {
            println!("error {row} {} ascii", at + 1);
            continue;
        }
        if let Err((col, why)) = capture.line(std::str::from_utf8(line).unwrap()) {
            println!("error {row} {col} {why}");
        }
    }
    if capture.w != 0 {
        println!("error {} 1 end", row + 1);
    }
}
