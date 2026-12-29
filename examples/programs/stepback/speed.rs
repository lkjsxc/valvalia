use super::{parse, val, Event, Frame, Stacks};
use std::time::Instant;

type Write = (usize, Option<i64>, Option<i64>);

fn step<'a>(state: &mut Stacks<'a>, e: Event<'a>) -> Option<Write> {
    let s = &mut state[e.t];
    match e.op {
        "enter" => s.push(Frame {
            id: e.id,
            name: e.name,
            vars: Default::default(),
        }),
        "return" => {
            s.pop();
        }
        _ => {
            let f = s.last_mut().unwrap();
            let old = f.vars.insert(e.name, e.value);
            if f.id == 1 && e.name == "x" && old != Some(e.value) {
                return Some((e.id, old, Some(e.value)));
            }
        }
    }
    None
}

fn measure(events: &[Event], goals: &[usize], indexed: bool) {
    let mut state: Stacks = Default::default();
    let mut images = Vec::new();
    let mut bytes = 0;
    let mut log = Vec::new();
    let mut writes = Vec::new();
    for &e in events {
        let record = step(&mut state, e);
        log.push(record);
        if let Some(w) = record {
            writes.push(w);
        }
        if indexed && e.id % 8 == 0 {
            bytes += 8
                * (16
                    + state
                        .iter()
                        .flatten()
                        .map(|f| 3 + 2 * f.vars.len())
                        .sum::<usize>());
            images.push(state.clone());
        }
    }
    let mut replayed = 0;
    let mut examined = 0;
    let mut answers = Vec::with_capacity(goals.len());
    let begin = Instant::now();
    for &stop in goals {
        let k = if indexed { stop / 8 } else { 0 };
        state = if k == 0 {
            Default::default()
        } else {
            images[k - 1].clone()
        };
        for &e in &events[k * 8..stop] {
            step(&mut state, e);
            replayed += 1;
        }
        let hit = if indexed {
            let mut a = 0;
            let mut b = writes.len();
            while a < b {
                let m = (a + b) / 2;
                examined += 1;
                if writes[m].0 <= stop {
                    a = m + 1;
                } else {
                    b = m;
                }
            }
            if a == 0 {
                None
            } else {
                examined += 1;
                Some(writes[a - 1])
            }
        } else {
            log[..stop].iter().rev().find_map(|item| {
                examined += 1;
                *item
            })
        };
        answers.push((
            stop,
            state[0].len(),
            state[1].len(),
            state[0].last().map_or(0, |f| f.id),
            hit,
        ));
    }
    let elapsed = begin.elapsed().as_nanos();
    println!("{replayed} {bytes} {examined} {elapsed}");
    for (stop, d, other, top, hit) in answers {
        let (pos, old, new) = hit.unwrap_or((0, None, None));
        println!("{stop} {d} {other} {top} {pos} {} {}", val(old), val(new));
    }
}

pub fn bench(s: &str) {
    let mut lines = Vec::new();
    for line in s.lines() {
        if let Some(targets) = line.strip_prefix("probes ") {
            let (_, events) = parse(&lines).unwrap();
            let goals: Vec<_> = targets
                .split_whitespace()
                .map(|n| n.parse().unwrap())
                .collect();
            measure(&events, &goals, false);
            measure(&events, &goals, true);
            lines.clear();
        } else {
            lines.push(line);
        }
    }
}
