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

struct Span<'a> {
    name: &'a str,
    id: usize,
    size: usize,
    start: usize,
    armed: Option<usize>,
    resets: usize,
    blocked: Vec<usize>,
}

impl Span<'_> {
    fn finish(self, end: usize, reason: &str) -> String {
        let elapsed = end - self.start;
        let timed = end - self.armed.unwrap_or(end);
        let mut result = format!(
            "{} {} size {} elapsed {elapsed} timed {timed} restarts {} {reason}",
            self.id, self.name, self.size, self.resets
        );
        if !self.blocked.is_empty() {
            result.push_str(" blocked");
            for number in self.blocked {
                write!(result, " {number}").unwrap();
            }
        }
        result
    }
}

struct Replay {
    spans: Vec<String>,
    text: String,
    seen: Vec<String>,
    states: Vec<String>,
    totals: String,
}

fn simulate(script: &Script, start: usize, detailed: bool, events: &[Event]) -> Replay {
    let mut states = Vec::new();
    let mut spans = Vec::new();
    let mut active: Option<Span> = None;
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
    if script.op == "rounds" {
        let suffix = if current.unwrap().rules.line {
            " records 0 edit 0"
        } else {
            ""
        };
        states.push(format!(
            "{} previous - queued 0{suffix} free",
            current.unwrap().name
        ));
    }
    for e in events {
        let base = out.len();
        'event: {
            let t = e.tick;
            let rules = current.unwrap().rules;
            if let Some(deadline) = timer {
                if deadline <= t {
                    let (id, start, n) = waiting.take().unwrap();
                    if let Some(span) = active.take() {
                        spans.push(span.finish(deadline, "expiry"));
                    }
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
                    if script.op == "rounds" {
                        active = Some(Span {
                            name: &current.unwrap().name,
                            id: e.number,
                            size: n,
                            start: t,
                            armed: None,
                            resets: 0,
                            blocked: Vec::new(),
                        });
                    }
                    waiting = Some((e.number, t, n));
                    if rules.timeout != 0 && (rules.min == 0 || !queue.is_empty()) {
                        timer = Some(t + rules.timeout);
                    }
                }
                Action::Read(_) => {
                    if let Some(span) = &mut active {
                        span.blocked.push(e.number);
                    }
                    writeln!(out, "refuse {} busy", e.number).unwrap();
                }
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
            if let Some(span) = active.take() {
                spans.push(span.finish(t, reason));
            }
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
        if script.op == "rounds" {
            if let (Some(span), Some(_)) = (&mut active, timer) {
                if span.armed.is_none() {
                    span.armed = Some(e.tick);
                } else if matches!(e.action, Action::Byte(_)) {
                    span.resets += 1;
                }
            }
            let profile = current.unwrap();
            let r = profile.rules;
            let old = previous.map_or("-", |p| p.name.as_str());
            let ready = queue.len() + lines.iter().map(VecDeque::len).sum::<usize>();
            let mut state = format!("{} previous {old} queued {ready}", profile.name);
            if r.line {
                write!(state, " records {} edit {}", lines.len(), edit.len()).unwrap();
                if let Some(row) = lines.front() {
                    write!(state, " front {}", row.len()).unwrap();
                }
            }
            if let Some((id, start, size)) = waiting {
                write!(state, " waiting {id} age {} need ", e.tick - start).unwrap();
                if r.line {
                    state.push_str("terminator");
                } else {
                    if r.min == 0 {
                        state.push_str("first");
                    } else {
                        write!(state, "{}", size.min(r.min) - ready).unwrap();
                    }
                    if let Some(t) = timer {
                        write!(state, " by {t} remaining {}", t - e.tick).unwrap();
                    } else if r.timeout > 0 {
                        state.push_str(" timer unarmed");
                    } else {
                        state.push_str(" untimed");
                    }
                }
            } else {
                state.push_str(" free");
            }
            states.push(state);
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
    if let Some(span) = active {
        spans.push(span.finish(events.last().unwrap().tick, "pending"));
    }
    let mut totals = String::new();
    if script.op == "rounds" {
        let reads = out.lines().filter(|s| s.starts_with("read ")).count();
        let refusals = out.lines().filter(|s| s.starts_with("refuse ")).count();
        let count = |prefix: &str| {
            log.values()
                .filter(|(_, fate)| fate.starts_with(prefix))
                .count()
        };
        write!(totals, "reads {reads} refusals {refusals} bytes {} returned {} erased {} controls {} retained {}",
               log.len(), count("returned"), count("erased"), count("control"), count("queued")).unwrap();
    }
    if detailed || script.op == "explain" {
        for (id, (value, fate)) in log {
            writeln!(out, "byte {id} {value} {fate}").unwrap();
        }
    }
    Replay {
        spans,
        text: out,
        seen,
        states,
        totals,
    }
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

fn describe(script: &Script, a: &Replay, b: &Replay) -> String {
    let first = a
        .seen
        .iter()
        .zip(b.seen.iter())
        .position(|(x, y)| x != y)
        .map_or("none".to_owned(), |i| (i + 1).to_string());
    format!(
        "difference {first}\nprofile {}\n{}profile {}\n{}",
        script.profiles[script.first].name, a.text, script.profiles[script.second].name, b.text
    )
}

fn pair(script: &Script, events: &[Event]) -> String {
    let left = simulate(script, script.first, true, events);
    let right = simulate(script, script.second, true, events);
    describe(script, &left, &right)
}

const ROLES: [&str; 4] = ["left", "right", "silent", "idle"];

fn replay(script: &Script, slot: usize) -> Replay {
    match slot {
        0 => simulate(script, script.first, true, &script.events),
        1 => simulate(script, script.second, true, &script.events),
        _ => {
            let mut events = script.events.clone();
            for e in &mut events {
                if slot == 3 || matches!(e.action, Action::Byte(_)) {
                    e.action = Action::Advance;
                }
            }
            let start = if slot == 2 {
                script.second
            } else {
                script.first
            };
            simulate(script, start, true, &events)
        }
    }
}

// Independent whole-script scopes. Snapshots are indexed by the number
// of commands seen, so quiet publications reuse exactly the previous state.
fn parallel(script: &Script) -> String {
    let plan = script.plan;
    let runs: Vec<Replay> = if plan.slots == 1 {
        vec![replay(script, 0), replay(script, 1)]
    } else {
        std::thread::scope(|scope| {
            let jobs: Vec<_> = (0..plan.slots)
                .map(|slot| scope.spawn(move || replay(script, slot)))
                .collect();
            jobs.into_iter().map(|job| job.join().unwrap()).collect()
        })
    };
    let mut out = String::new();
    if script.op == "rounds" {
        let mut batch = 0;
        let mut publish = |at: usize, count: usize| {
            batch += 1;
            let end = at + count;
            let tick = if end == 0 {
                0
            } else {
                script.events[end - 1].tick
            };
            writeln!(out, "batch {batch} at {at} count {count} tick {tick}").unwrap();
            for (role, run) in ROLES.iter().zip(&runs) {
                writeln!(out, "{role} {}", run.states[end]).unwrap();
            }
        };
        if script.events.is_empty() {
            publish(0, 0);
        }
        for (i, chunk) in script.events.chunks(plan.width).enumerate() {
            let at = i * plan.width;
            if i > 0 {
                for _ in 0..plan.quiet {
                    publish(at, 0);
                }
            }
            publish(at, chunk.len());
        }
        for (role, run) in ROLES.iter().zip(&runs) {
            writeln!(out, "total {role} {}", run.totals).unwrap();
        }
        for (role, run) in ROLES.iter().zip(&runs) {
            for span in &run.spans {
                writeln!(out, "span {role} {span}").unwrap();
            }
        }
    }
    out.push_str(&describe(script, &runs[0], &runs[1]));
    if script.op == "rounds" {
        for (i, run) in runs.iter().enumerate().skip(2) {
            let start = if i == 2 { script.second } else { script.first };
            writeln!(
                out,
                "replay {}\nprofile {}",
                ROLES[i], script.profiles[start].name
            )
            .unwrap();
            out.push_str(&run.text);
        }
    }
    out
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
        "rounds" | "parallel" => parallel(script),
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
        _ => simulate(script, script.first, false, &script.events).text,
    }
}
