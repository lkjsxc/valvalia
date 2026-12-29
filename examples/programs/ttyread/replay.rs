use crate::script::{Action, Event, Script};
use std::collections::VecDeque;
use std::fmt::Write;

type Byte = (usize, u8);

fn values(out: &mut String, bytes: impl IntoIterator<Item = Byte>) {
    for (id, value) in bytes {
        write!(out, " {value}@{id}").unwrap();
    }
    out.push('\n');
}

fn simulate(
    script: &Script,
    start: usize,
    detailed: bool,
    events: &[Event],
) -> (String, Vec<String>) {
    let mut seen = Vec::new();
    let mut out = String::new();
    let mut current = Some(&script.profiles[start]);
    let mut previous = None;
    let mut log = std::collections::BTreeMap::<usize, (u8, String)>::new();
    let mut queue: VecDeque<Byte> = VecDeque::new();
    let mut lines: VecDeque<VecDeque<Byte>> = VecDeque::new();
    let mut edit: VecDeque<Byte> = VecDeque::new();
    let mut waiting: Option<(usize, usize, usize)> = None;
    let mut timer = None;
    for e in events {
        let base = out.len();
        'event: {
            let t = e.tick;
            let rules = current.unwrap().rules;
            if let Some(deadline) = timer {
                if deadline <= t {
                    let (id, start, n) = waiting.take().unwrap();
                    write!(out, "read {id} {start} {deadline} expiry").unwrap();
                    for (i, _) in queue.iter().take(n) {
                        log.get_mut(i).unwrap().1 = format!("returned {id}");
                    }
                    values(&mut out, queue.drain(..n.min(queue.len())));
                    timer = None;
                }
            }
            match e.action {
                Action::Byte(b) => {
                    let b = if rules.cr && b == 13 { 10 } else { b };
                    let control = rules.line && matches!(b, 4 | 21 | 127);
                    log.insert(
                        e.number,
                        (b, if control { "control" } else { "queued" }.into()),
                    );
                    if rules.line {
                        match b {
                            21 | 127 => {
                                while let Some((i, _)) = edit.pop_back() {
                                    log.get_mut(&i).unwrap().1 = format!("erased {}", e.number);
                                    if b == 127 {
                                        break;
                                    }
                                }
                            }
                            4 | 10 => {
                                if b == 10 {
                                    edit.push_back((e.number, b));
                                }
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
                Action::Back | Action::Select(..) => {
                    let problem = if waiting.is_some() {
                        Some("pending")
                    } else if !queue.is_empty() || !lines.is_empty() || !edit.is_empty() {
                        Some("buffered")
                    } else if matches!(e.action, Action::Back) && previous.is_none() {
                        Some("no-previous")
                    } else {
                        None
                    };
                    if let Some(why) = problem {
                        writeln!(out, "refuse {} {why}", e.number).unwrap();
                    } else {
                        match e.action {
                            Action::Select(id, _) => {
                                previous = current.replace(&script.profiles[id])
                            }
                            _ => std::mem::swap(&mut previous, &mut current),
                        }
                        writeln!(
                            out,
                            "switch {} {} {}",
                            e.number,
                            previous.unwrap().name,
                            current.unwrap().name
                        )
                        .unwrap();
                    }
                }
                Action::Advance => (),
            }
            let Some((id, start, size)) = waiting else {
                break 'event;
            };
            let reason;
            let src = if rules.line {
                let Some(front) = lines.front_mut() else {
                    break 'event;
                };
                reason = if front.is_empty() { "record" } else { "line" };
                front
            } else {
                if queue.len() < rules.min.min(size) {
                    break 'event;
                }
                reason = match (rules.min, rules.timeout, queue.is_empty()) {
                    (0, 0, true) => "empty",
                    (0, 0, false) => "immediate",
                    (0, _, true) => break 'event,
                    (0, _, false) => "first",
                    _ => "minimum",
                };
                &mut queue
            };
            write!(out, "read {id} {start} {t} {reason}").unwrap();
            for (i, _) in src.iter().take(size) {
                log.get_mut(i).unwrap().1 = format!("returned {id}");
            }
            values(&mut out, src.drain(..size.min(src.len())));
            if rules.line && src.is_empty() {
                lines.pop_front();
            }
            waiting = None;
            timer = None;
        }
        if detailed {
            if let Some((id, tick, size)) = waiting {
                write!(out, "after {} ", e.number).unwrap();
                wait(&mut out, current.unwrap().rules, id, tick, size, timer);
            }
            seen.push(
                out[base..]
                    .lines()
                    .filter(|l| !l.starts_with("switch "))
                    .collect::<Vec<_>>()
                    .join("\n"),
            );
        }
    }
    let rules = current.unwrap().rules;
    out.push_str("left");
    if rules.line {
        values(&mut out, lines.iter().flatten().copied());
        out.push_str("records");
        for l in lines {
            write!(out, " {}", l.len()).unwrap();
        }
        out.push_str("\nedit");
        values(&mut out, edit);
    } else {
        values(&mut out, queue);
    }
    if let Some((id, start, size)) = waiting {
        wait(&mut out, rules, id, start, size, timer);
    }
    if detailed || script.op == "explain" {
        for (id, (value, fate)) in log {
            writeln!(out, "byte {id} {value} {fate}").unwrap();
        }
    }
    (out, seen)
}

fn wait(
    out: &mut String,
    rules: crate::script::Rules,
    id: usize,
    start: usize,
    size: usize,
    timer: Option<usize>,
) {
    if rules.line {
        writeln!(out, "wait {id} {start} {size} line").unwrap();
    } else {
        write!(out, "wait {id} {start} {size} ").unwrap();
        if rules.min == 0 {
            out.push_str("first");
        } else {
            write!(out, "minimum {}", rules.min.min(size)).unwrap();
        }
        if let Some(at) = timer {
            write!(out, " by {at}").unwrap();
        }
        out.push('\n');
    }
}

fn pair(script: &Script, events: &[Event]) -> String {
    let (a, left) = simulate(script, script.first, true, events);
    let (b, right) = simulate(script, script.second, true, events);
    let first = left
        .iter()
        .zip(right.iter())
        .position(|(x, y)| x != y)
        .map_or("none".to_owned(), |i| (i + 1).to_string());
    format!(
        "difference {first}\nprofile {}\n{a}profile {}\n{b}",
        script.profiles[script.first].name, script.profiles[script.second].name
    )
}

fn attempt(run: usize, replies: &[(usize, usize, usize)]) -> &'static str {
    let mut got = [false; 2];
    for &(version, batch, slot) in replies {
        if version != run {
            return "run";
        }
        if batch != 2 {
            return "batch";
        }
        if std::mem::replace(&mut got[slot], true) {
            return "duplicate";
        }
    }
    if got.iter().all(|x| *x) {
        "complete"
    } else {
        "missing"
    }
}

pub fn run(script: &Script) -> String {
    match script.op.as_str() {
        "compare" | "batch" => pair(script, &script.events),
        "resume" => {
            let mut replacement = script.events[..script.cut].to_vec();
            replacement.extend_from_slice(&script.alternative);
            let first = pair(script, &script.events);
            let second = pair(script, &replacement);
            let old = attempt(1, &[(1, 2, 0), (1, 1, 1)]);
            let stale = attempt(2, &[(2, 2, 0), (1, 2, 1)]);
            let missing = attempt(2, &[(2, 2, 0)]);
            let twice = attempt(2, &[(2, 2, 0), (2, 2, 0)]);
            format!("reject {old}\nrun 1\n{first}reject {stale}\nreject {missing}\nreject {twice}\nrun 2\n{second}")
        }
        _ => simulate(script, script.first, false, &script.events).0,
    }
}
