use crate::script::{Script, Action};
use std::collections::VecDeque;
use std::fmt::Write;

type Byte = (usize, u8);

fn values(out: &mut String, bytes: impl IntoIterator<Item=Byte>) {
    for (id, value) in bytes {
        write!(out, " {value}@{id}").unwrap();
    }
    out.push('\n');
}

pub fn run(script: &Script) -> String {
    let mut out = String::new();
    let rules = script.profiles[script.first].rules;
    let mut queue = VecDeque::new();
    let mut lines: VecDeque<VecDeque<Byte>> = VecDeque::new();
    let mut edit = VecDeque::new();
    let mut waiting: Option<(usize,usize,usize)> = None;
    let mut timer = None;
    for e in &script.events {
        let t = e.tick;
        if let Some(deadline) = timer {
            if deadline <= t {
                let (id, start, n) = waiting.take().unwrap();
                write!(out, "read {id} {start} {deadline} expiry").unwrap();
                values(&mut out, queue.drain(..n.min(queue.len())));
                timer = None;
            }
        }
        match e.action {
            Action::Byte(b) => {
                let b = if rules.cr && b == 13 { 10 } else { b };
                if rules.line {
                    match b {
                        127 => { edit.pop_back(); }
                        21 => edit.clear(),
                        4 | 10 => {
                            if b == 10 { edit.push_back((e.number, b)); }
                            lines.push_back(std::mem::take(&mut edit));
                        }
                        _ => edit.push_back((e.number, b)),
                    }
                } else {
                    queue.push_back((e.number, b));
                    if rules.timeout != 0 && rules.min != 0 && waiting.is_some() {
                        timer = Some(t + rules.timeout);
                    }
                }
            }
            Action::Read(n) if waiting.is_none() => {
                waiting = Some((e.number, t, n));
                if rules.timeout != 0 && (rules.min == 0 || !queue.is_empty()) {
                    timer = Some(t + rules.timeout);
                }
            }
            Action::Read(_) => writeln!(out, "refuse {} busy", e.number).unwrap(),
            Action::Advance => (),
        }
        let Some((id, start, size)) = waiting else { continue };
        let reason;
        let src = if rules.line {
            let Some(front) = lines.front_mut() else { continue };
            reason = if front.is_empty() { "record" } else { "line" };
            front
        } else {
            if queue.len() < rules.min.min(size) { continue; }
            reason = match (rules.min, rules.timeout, queue.is_empty()) {
                (0, 0, true) => "empty",
                (0, 0, false) => "immediate",
                (0, _, true) => continue,
                (0, _, false) => "first",
                _ => "minimum",
            };
            &mut queue
        };
        write!(out, "read {id} {start} {t} {reason}").unwrap();
        values(&mut out, src.drain(..size.min(src.len())));
        if rules.line && src.is_empty() { lines.pop_front(); }
        waiting = None;
        timer = None;
    }
    out.push_str("left");
    if rules.line {
        values(&mut out, lines.iter().flatten().copied());
        out.push_str("records");
        for l in lines { write!(out, " {}", l.len()).unwrap(); }
        out.push_str("\nedit");
        values(&mut out, edit);
    } else {
        values(&mut out, queue);
    }
    if let Some((id,start,size)) = waiting {
        if rules.line {
            writeln!(out, "wait {id} {start} {size} line").unwrap();
        } else {
            write!(out, "wait {id} {start} {size} ").unwrap();
            if rules.min == 0 { out.push_str("first"); }
            else { write!(out, "minimum {}", rules.min.min(size)).unwrap(); }
            if let Some(at) = timer { write!(out, " by {at}").unwrap(); }
            out.push('\n');
        }
    }
    out
}
