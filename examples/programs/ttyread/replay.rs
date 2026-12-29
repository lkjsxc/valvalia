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
    for e in &script.events {
        let t = e.tick;
        match e.action {
            Action::Byte(b) => queue.push_back((e.number, if rules.cr && b == 13 { 10 } else { b })),
            Action::Read(size) => {
                let reason = if queue.is_empty() { "empty" } else { "immediate" };
                write!(out, "read {} {t} {t} {reason}", e.number).unwrap();
                values(&mut out, queue.drain(..size.min(queue.len())));
            }
            Action::Advance => (),
        }
    }
    out.push_str("left");
    values(&mut out, queue);
    out
}
