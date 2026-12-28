use std::io::{self, Read};

fn header() {
    let mut bytes = vec![1u8, 1];
    bytes.extend(u32::MAX.wrapping_sub(1).to_le_bytes());
    bytes.extend(42u32.to_le_bytes());
    bytes.extend(256u16.to_le_bytes());
    bytes.extend(3u16.to_le_bytes());
    bytes.extend([0, 0]);
    bytes.extend(b"abc");
    let sum = |b: &[u8]| {
        b[..14]
            .iter()
            .chain(&b[16..])
            .map(|&x| u16::from(x))
            .sum::<u16>()
    };
    let check = sum(&bytes);
    bytes[14..16].copy_from_slice(&check.to_le_bytes());
    for b in &bytes {
        print!("{b} ");
    }
    println!(
        "| {} {} {} {} {}",
        bytes[1],
        u32::from_le_bytes(bytes[2..6].try_into().unwrap()),
        u32::from_le_bytes(bytes[6..10].try_into().unwrap()),
        u16::from_le_bytes(bytes[10..12].try_into().unwrap()),
        bytes.len() - 16
    );
    for i in 0..bytes.len() * 8 {
        let mut copy = bytes.clone();
        copy[i / 8] ^= 1 << (i % 8);
        let invalid = copy[14..16] != sum(&copy).to_le_bytes();
        print!("{}", if invalid { 'x' } else { '!' });
    }
    println!();
}

fn main() {
    let mut script = String::new();
    io::stdin().read_to_string(&mut script).unwrap();
    let mut sim = Sim::default();
    for line in script.lines() {
        match line {
            "header" => header(),
            _ if line.starts_with("bulk ") => bulk(line[5..].parse().unwrap()),
            "ring" => ring(),
            "sequence" => sequence(),
            _ => sim.command(line),
        }
    }
}

fn sequence() {
    for x in [0u32, 1, u32::MAX - 2, u32::MAX] {
        for n in [0u32, 1, 4, 65535, 2147483647, 2147483648, 2147483649] {
            let b = (u64::from(x) + u64::from(n)) as u32;
            let d = b.wrapping_sub(x);
            println!(
                "{x} + {n} = {b} {d} {} {}",
                (d as i32) > 0,
                (x.wrapping_sub(b) as i32) > 0
            );
        }
    }
}

fn ring() {
    let mut queue = String::new();
    let mut start = 0;
    for remove in [0, 3, 2, 7, 1, 4, 6] {
        queue.drain(..remove);
        start += remove;
        let n = (7 - queue.len()).min(6);
        queue.push_str(&"ABCDEF"[..n]);
        println!("{remove} {n} {} {queue}", queue.len().min(7 - start % 7));
    }
}

// The reference model runs serially. Avoid formatting the bulk payload.
use std::sync::atomic::{AtomicBool, Ordering};
static QUIET: AtomicBool = AtomicBool::new(false);

macro_rules! trace {
    ($($arg:tt)*) => {
        if !QUIET.load(Ordering::Relaxed) { println!($($arg)*) }
    }
}

const SYN: u8 = 2;
const SYN_ACK: u8 = 3;
const ACK: u8 = 4;
const ISN: [u32; 2] = [u32::MAX - 3, 17];
const SIDE: [&str; 2] = ["A", "B"];

#[derive(Default)]
struct Sim {
    time: usize,
    pair: [Node; 2],
    events: std::collections::BTreeMap<usize, Vec<(usize, Packet)>>,
}

#[derive(Default)]
struct Node {
    queued: Vec<u8>,
    received: Vec<u8>,
    early: std::collections::BTreeMap<usize, Vec<u8>>,
    base: usize,
    cursor: usize,
    mean: usize,
    variation: usize,
    inflight: Vec<Outstanding>,
    right_edge: usize,
    window: Option<usize>,
    credit: usize,
    probe_due: usize,
    advertise: bool,
    closing: bool,
    remote: bool,
    fin: Option<usize>,
    finished: bool,
    block_size: Option<usize>,
    lost: usize,
    active: bool,
    phase: usize,
    retry: usize,
    count: usize,
    rules: std::collections::HashMap<usize, (usize, usize)>,
}

#[derive(Clone)]
struct Packet {
    kind: u8,
    seq: usize,
    ack: usize,
    data: Vec<u8>,
    win: usize,
}

impl Packet {
    fn fields(&self, src: usize) -> String {
        let seq = ISN[src].wrapping_add(self.seq as u32);
        let ack = if self.kind == SYN {
            0
        } else {
            ISN[1 - src].wrapping_add(self.ack as u32)
        };
        format!("{} {seq} {ack} {} {}", self.kind, self.win, self.data.len())
    }
}

impl Sim {
    fn command(&mut self, line: &str) {
        let words: Vec<_> = line.split_whitespace().collect();
        match words.as_slice() {
            ["snapshot"] => self.snapshot(),
            ["tick", n] => {
                for _ in 0..n.parse().unwrap() {
                    self.step();
                }
            }
            ["end"] => {
                trace!(
                    "end {} {} {}",
                    self.time,
                    self.pair[0].name(),
                    self.pair[1].name()
                );
                if self.pair.iter().any(|n| !n.received.is_empty()) {
                    trace!(
                        "bytes A={} B={}",
                        hex(&self.pair[0].received),
                        hex(&self.pair[1].received)
                    );
                }
                *self = Sim::default();
            }
            [cmd, side, rest @ ..] => {
                let node = &mut self.pair[usize::from(*side == "B")];
                match *cmd {
                    "close" => {
                        if !node.closing {
                            node.closing = true;
                            trace!("state {} {} draining", self.time, side);
                        }
                    }
                    "window" => {
                        node.window = Some(rest[0].parse().unwrap());
                        node.advertise = node.phase == 3;
                    }
                    "hex" => {
                        for i in (0..rest[0].len()).step_by(2) {
                            node.queued
                                .push(u8::from_str_radix(&rest[0][i..i + 2], 16).unwrap());
                        }
                    }
                    "send" => node.queued.extend(rest[0].as_bytes()),
                    "open" => node.active = true,
                    "duplicate" => {
                        node.rules
                            .insert(rest[0].parse().unwrap(), (1, rest[1].parse().unwrap()));
                    }
                    "delay" => {
                        node.rules
                            .insert(rest[0].parse().unwrap(), (rest[1].parse().unwrap(), 0));
                    }
                    "drop" => {
                        node.rules.insert(rest[0].parse().unwrap(), (0, 0));
                    }
                    _ => panic!("{line}"),
                }
            }
            _ => panic!("{line}"),
        }
    }

    fn step(&mut self) {
        let now = self.time;
        let due = self.events.remove(&now).unwrap_or_default();
        for i in 0..2 {
            let node = &mut self.pair[i];
            let side = SIDE[i];
            let mut output = Vec::new();
            for (_, p) in due.iter().filter(|(to, _)| *to == i) {
                trace!("rx {now} {side} {}", p.fields(1 - i));
                if p.kind == SYN || p.kind == SYN_ACK || p.ack > node.base {
                    node.credit = p.win;
                }
                if p.kind == SYN {
                    if node.phase == 3 {
                        node.send(now, i, ACK, &mut output);
                    } else {
                        node.set(now, i, 2);
                        node.send(now, i, SYN_ACK, &mut output);
                    }
                } else if p.kind == SYN_ACK && node.phase != 0 {
                    node.set(now, i, 3);
                    node.send(now, i, ACK, &mut output);
                } else if node.phase == 2 && p.ack == 1 {
                    node.set(now, i, 3);
                }
                if node.phase == 3 && p.kind != SYN && p.kind != SYN_ACK {
                    let ack = p.ack - 1;
                    if ack > node.base && ack <= node.cursor {
                        let retired: Vec<_> =
                            node.inflight.iter().filter(|r| r.end <= ack).collect();
                        if retired.iter().all(|r| r.tries == 1) {
                            let sample = now - retired.last().unwrap().time;
                            if node.mean == 0 {
                                node.mean = sample;
                                node.variation = sample / 2;
                            } else {
                                node.variation =
                                    (node.variation * 3 + sample.abs_diff(node.mean)) / 4;
                                node.mean = (node.mean * 7 + sample) / 8;
                            }
                            trace!("rtt {now} {side} {sample} {}", node.rto());
                        }
                        node.inflight.retain(|r| r.end > ack);
                        node.base = ack;
                    }
                    let old = node.shutdown();
                    if node.fin.is_some() && p.ack == node.cursor + 2 {
                        node.finished = true;
                    }
                    if p.kind == 6 && p.seq == node.received.len() + 1 {
                        node.remote = true;
                        node.closing = true;
                    }
                    node.transition(now, i, old);
                    if p.kind == 5 || p.kind == 6 {
                        node.send(now, i, ACK, &mut output);
                    }
                    if p.kind == 1 {
                        let wire = |n: usize| ISN[1 - i].wrapping_add(n as u32 + 1);
                        let offset = p.seq - 1;
                        if offset + p.data.len()
                            > node.right_edge.max(node.received.len() + node.width())
                            || offset < node.received.len()
                            || node.early.contains_key(&offset)
                        {
                            trace!("ignore {now} {side} {}", wire(offset));
                        } else {
                            node.early.insert(offset, p.data.clone());
                            while let Some(bytes) = node.early.remove(&node.received.len()) {
                                trace!(
                                    "deliver {now} {side} {} {}",
                                    wire(node.received.len()),
                                    hex(&bytes)
                                );
                                node.received.extend(bytes);
                            }
                            if !node.early.is_empty() {
                                print!("held {now} {side} {}", wire(node.received.len()));
                                for (pos, payload) in &node.early {
                                    print!(" {}+{}", wire(*pos), payload.len());
                                }
                                trace!();
                            }
                        }
                        node.send(now, i, ACK, &mut output);
                    }
                }
            }
            if node.active && node.phase == 0 {
                node.set(now, i, 1);
            }
            if (1..=2).contains(&node.phase) && now >= node.retry {
                node.send(
                    now,
                    i,
                    if node.phase == 1 { SYN } else { SYN_ACK },
                    &mut output,
                );
            }
            if node.phase == 3 {
                if node.advertise {
                    node.send(now, i, ACK, &mut output);
                    node.advertise = false;
                }
                let mut due = Vec::new();
                for record in &mut node.inflight {
                    if record.time + record.interval == now {
                        record.interval = (record.interval * 2).min(64);
                        due.push((
                            record.time,
                            record.order,
                            record.start,
                            record.end,
                            record.interval,
                        ));
                        record.time = now;
                        record.tries += 1;
                    }
                }
                due.sort();
                for (_, _, start, end, delay) in due {
                    let seq = ISN[i].wrapping_add(start as u32 + 1);
                    trace!("retry {now} {side} {seq} {delay}");
                    node.data(now, i, start, end, &mut output);
                    node.inflight
                        .iter_mut()
                        .find(|r| r.start == start)
                        .unwrap()
                        .order = node.count;
                }
                if node.credit == 0 && node.cursor < node.queued.len() && now >= node.probe_due {
                    node.send(now, i, 5, &mut output);
                    node.probe_due = now + 4;
                }
                while node.cursor < node.queued.len().min(node.base + node.credit) {
                    let start = node.cursor;
                    let end = (start + node.block_size.unwrap_or(4))
                        .min(node.queued.len())
                        .min(node.base + node.credit);
                    node.inflight.push(Outstanding {
                        start,
                        end,
                        time: now,
                        interval: node.rto(),
                        tries: 1,
                        order: node.count + 1,
                    });
                    node.data(now, i, start, end, &mut output);
                    node.cursor = end;
                }
                if node.closing
                    && !node.finished
                    && node.base == node.queued.len()
                    && node.fin.map_or(true, |sent| now >= sent + 4)
                {
                    let old = node.shutdown();
                    node.fin = Some(now);
                    node.transition(now, i, old);
                    node.send(now, i, 6, &mut output);
                }
            }
            for (at, p) in output {
                self.events.entry(at).or_default().push((1 - i, p));
            }
        }
        self.time += 1;
    }
}

type Output = Vec<(usize, Packet)>;

struct Outstanding {
    start: usize,
    end: usize,
    time: usize,
    interval: usize,
    tries: usize,
    order: usize,
}
impl Node {
    fn width(&self) -> usize {
        self.window.unwrap_or(16)
    }
    fn rto(&self) -> usize {
        if self.mean == 0 {
            4
        } else {
            (self.mean + self.variation * 4).clamp(3, 64)
        }
    }
    fn transition(&self, now: usize, i: usize, old: &str) {
        if self.shutdown() != old {
            trace!("state {now} {} {}", SIDE[i], self.shutdown());
        }
    }
    fn shutdown(&self) -> &'static str {
        match (self.closing, self.remote, self.fin.is_some(), self.finished) {
            (_, true, _, true) => "closed",
            (_, false, _, true) => "half-closed",
            (_, true, true, _) => "closing",
            (_, false, true, _) => "fin-wait",
            (_, true, _, _) => "passive",
            (true, _, _, _) => "draining",
            _ => "open",
        }
    }
    fn name(&self) -> &str {
        if self.phase == 3 {
            return self.shutdown();
        }
        ["listen", "calling", "confirming", "open"][self.phase]
    }
    fn set(&mut self, now: usize, i: usize, phase: usize) {
        if self.phase != phase {
            self.phase = phase;
            trace!("state {now} {} {}", SIDE[i], self.name());
        }
    }
    fn send(&mut self, now: usize, i: usize, kind: u8, output: &mut Output) {
        if kind == SYN || kind == SYN_ACK {
            self.retry = now + 4;
        }
        let p = Packet {
            kind,
            seq: if kind == 6 {
                self.cursor + 1
            } else if kind == ACK || kind == 5 {
                self.cursor + 1 + usize::from(self.fin.is_some())
            } else {
                0
            },
            ack: self.received.len() + 1 + usize::from(self.remote),
            win: self.width(),
            data: Vec::new(),
        };
        self.post(now, i, p, output);
    }
    fn data(&mut self, now: usize, i: usize, start: usize, end: usize, output: &mut Output) {
        let p = Packet {
            kind: 1,
            seq: start + 1,
            ack: self.received.len() + 1 + usize::from(self.remote),
            win: self.width(),
            data: self.queued[start..end].to_vec(),
        };
        self.post(now, i, p, output);
    }
    fn post(&mut self, now: usize, i: usize, p: Packet, output: &mut Output) {
        self.right_edge = self.right_edge.max(self.received.len() + p.win);
        self.count += 1;
        let (delay, dup) = self.rules.get(&self.count).copied().unwrap_or((1, 0));
        trace!(
            "tx {now} {} {} {} {delay} {dup}",
            SIDE[i],
            self.count,
            p.fields(i)
        );
        if delay == 0 {
            self.lost += 1;
        }
        if dup > 0 {
            output.push((now + dup, p.clone()));
        }
        if delay > 0 {
            output.push((now + delay, p));
        }
    }
}

fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

// The model retains both streams, uses absolute positions for the
// entire transfer and precomputes drops as ordinary scripted faults.
fn bulk(count: usize) {
    let mut sim = Sim::default();
    const N: usize = 50_000;
    for (i, node) in sim.pair.iter_mut().enumerate() {
        node.block_size = Some(N);
        node.window = Some(N);
        for group in 0..200 {
            let seed = [23, 37][i];
            let offset = (group * (3 * group + 17) + seed) % 50;
            node.rules.insert(50 * group + offset + 1, (0, 0));
        }
    }
    QUIET.store(true, Ordering::Relaxed);
    sim.pair[0].active = true;
    for _ in 0..10_000 {
        let a = &mut sim.pair[0];
        if a.base == a.queued.len() {
            let pos = a.base;
            let block = pos / N;
            if block == count {
                a.closing = true;
            } else {
                let fill = if block % 2 == 0 { 0 } else { u8::MAX };
                a.queued.resize(pos + N, fill);
                a.queued[pos..pos + 4].copy_from_slice(&(block as u32).to_le_bytes());
                a.queued[pos + N - 1] = u8::MAX;
            }
        }
        sim.step();
        if sim.pair.iter().all(|p| p.name() == "closed") {
            QUIET.store(false, Ordering::Relaxed);
            let [a, b] = sim.pair;
            assert_eq!(a.queued.len(), count * N);
            assert!(a.queued == b.received);
            println!(
                "bulk {} ticks {} tx {} {} loss {} {} verified",
                b.received.len(),
                sim.time,
                a.count,
                b.count,
                a.lost,
                b.lost
            );
            return;
        }
    }
    panic!("bulk did not finish");
}

impl Sim {
    fn snapshot(&self) {
        for (i, node) in self.pair.iter().enumerate() {
            let seq = |n: usize| ISN[i].wrapping_add(n as u32 + 1);
            let ack = |n: usize| ISN[1 - i].wrapping_add(n as u32 + 1);
            println!("snapshot {} {} {}", self.time, SIDE[i], node.name());
            let credit = if node.phase <= 1 { 16 } else { node.credit };
            println!(
                "sendq {} {} {} {} {}",
                seq(node.base),
                seq(node.cursor),
                node.queued.len() - node.base,
                credit,
                node.rto()
            );
            for r in &node.inflight {
                println!(
                    "pending {} {} {} {}",
                    seq(r.start),
                    r.end - r.start,
                    r.time,
                    r.time + r.interval
                );
            }
            println!(
                "recvq {} {} {}",
                ack(node.received.len() + usize::from(node.remote)),
                node.received.len(),
                node.width()
            );
            for (offset, data) in &node.early {
                println!("early {} {}", ack(*offset), data.len());
            }
            let mut pending = Vec::new();
            for (time, batch) in &self.events {
                for (to, p) in batch {
                    if *to != i {
                        pending.push((time, p));
                    }
                }
            }
            println!("channel {} {} {}", node.count, node.lost, pending.len());
            for (time, p) in pending {
                let next = if p.kind == SYN {
                    0
                } else {
                    ISN[1 - i].wrapping_add(p.ack as u32)
                };
                println!(
                    "arrival {} {} {} {} {}",
                    time,
                    p.kind,
                    ISN[i].wrapping_add(p.seq as u32),
                    next,
                    p.data.len()
                );
            }
        }
    }
}
