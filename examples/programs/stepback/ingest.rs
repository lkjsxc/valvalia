use super::{apply, number, parse, Event, Stacks};
use std::fmt::Write;

type Failure = (usize, &'static str);
type Proposal<'a> = Result<(Stacks<'a>, Vec<Event<'a>>), Failure>;

fn simulate<'a>(mut state: Stacks<'a>, rows: Vec<Event<'a>>) -> Proposal<'a> {
    for &e in &rows {
        if let Err(why) = apply(&mut state, e) {
            return Err((
                e.id,
                if why.ends_with("empty") {
                    "empty"
                } else if why.ends_with("depth") {
                    "depth"
                } else {
                    "live"
                },
            ));
        }
    }
    Ok((state, rows))
}

fn issue<'a>(state: &Stacks<'a>, rows: Vec<Event<'a>>, order: &str) -> Proposal<'a> {
    if order == "serial" {
        return simulate(state.clone(), rows);
    }
    let (a, b) = rows.into_iter().partition(|e| e.t % 2 == 0);
    let (left, right) = std::thread::scope(|scope| {
        let job = scope.spawn(move || simulate(state.clone(), a));
        let local = simulate(state.clone(), b);
        (job.join().unwrap(), local)
    });
    let mut replies = [(0, left), (1, right)];
    if order == "reverse" {
        replies.reverse();
    }
    if let Some(err) = replies
        .iter()
        .filter_map(|(_, r)| r.as_ref().err().copied())
        .min()
    {
        return Err(err);
    }
    let mut stacks: Stacks = Default::default();
    let mut events = Vec::new();
    for (slot, reply) in replies {
        let (states, chunk) = reply.unwrap();
        for (i, s) in states.into_iter().enumerate() {
            if i % 2 == slot {
                stacks[i] = s;
            }
        }
        events.extend(chunk);
    }
    events.sort_by_key(|e| e.id);
    Ok((stacks, events))
}

fn boundary(s: &str) -> bool {
    s.starts_with("batch ") || s.starts_with("hold ") || s == "reopen" || s == "deliver"
}

pub fn read<'a>(lines: &[&'a str]) -> Result<(Vec<&'a str>, Vec<Event<'a>>, String), String> {
    if !lines.get(1).is_some_and(|s| s.starts_with("record ")) {
        let (names, events) = parse(lines)?;
        return Ok((names, events, String::new()));
    }
    let (names, mut events) = parse(&lines[..1])?;
    let cfg: Vec<_> = lines[1].split_whitespace().collect();
    if !(2..=3).contains(&cfg.len()) {
        return Err("error 2 2 record".into());
    }
    let id = number(cfg[1]).ok_or("error 2 2 number")?;
    let order = cfg.get(2).copied().unwrap_or("serial");
    if !["serial", "paired", "reverse"].contains(&order) {
        return Err("error 2 3 order".into());
    }
    let mut state: Stacks = Default::default();
    let mut answer = String::new();
    let (mut seq, mut epoch) = (1, 1);
    let mut pending: Option<(usize, usize, Proposal)> = None;
    let mut row = 2;
    while row < lines.len() {
        if lines[row] == "reopen" {
            state = Default::default();
            events.clear();
            epoch += 1;
            seq = 1;
            row += 1;
            answer.push_str("reopened\n");
            continue;
        }
        let start = events.len() + 1;
        let (n, result) = if lines[row] == "deliver" {
            row += 1;
            let Some((generation, n, old)) = pending.take() else {
                answer.push_str("no delivery\n");
                continue;
            };
            (
                n,
                if generation == epoch && n == seq {
                    old
                } else {
                    Err((start, "reply"))
                },
            )
        } else {
            let header: Vec<_> = lines[row].split_whitespace().collect();
            if header.len() != 3 || !["batch", "hold"].contains(&header[0]) {
                return Err(format!("error {} 1 batch", row + 1));
            }
            let tag = number(header[1]).ok_or_else(|| format!("error {} 2 number", row + 1))?;
            let n = number(header[2]).ok_or_else(|| format!("error {} 3 number", row + 1))?;
            row += 1;
            let begin = row;
            while row < lines.len() && !boundary(lines[row]) {
                row += 1;
            }
            let check = || -> Result<Proposal<'a>, Failure> {
                if tag != id {
                    return Err((start, "recording"));
                }
                if n != seq {
                    return Err((start, "sequence"));
                }
                if events.len() + row - begin > 4096 {
                    return Err((start, "limit"));
                }
                let mut data = Vec::new();
                for &text in &lines[begin..row] {
                    let pos = start + data.len();
                    let Ok((_, single)) = parse(&[lines[0], text]) else {
                        issue(&state, data, order)?;
                        return Err((pos, "event"));
                    };
                    let mut e = single[0];
                    e.id = pos;
                    data.push(e);
                }
                Ok(issue(&state, data, order))
            };
            match check() {
                Ok(proposal) if header[0] == "hold" => {
                    if pending.is_some() {
                        answer.push_str("busy\n");
                    } else {
                        pending = Some((epoch, n, proposal));
                        writeln!(answer, "held {n}").unwrap();
                    }
                    continue;
                }
                Ok(proposal) => (n, proposal),
                Err(err) => (n, Err(err)),
            }
        };
        match result {
            Ok((proposed, data)) => {
                state = proposed;
                events.extend(data);
                seq += 1;
                writeln!(answer, "accepted {n} {}", events.len()).unwrap()
            }
            Err((at, why)) => writeln!(answer, "rejected {n} {at} {why}").unwrap(),
        }
    }
    Ok((names, events, answer))
}
