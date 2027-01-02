// Standalone tick-by-tick comparison for invented captures.
use std::fmt::Write;
use std::io::Read;

#[derive(Clone, Copy)]
struct Run {
    start: usize,
    end: usize,
    level: usize,
}

#[derive(Clone)]
struct Capture {
    lo: usize,
    hi: usize,
    delay: usize,
    width: usize,
    odd: bool,
    wires: [Vec<Run>; 2],
}

fn num(s: &str, part: usize, field: usize) -> Result<usize, String> {
    if s.bytes().all(|b| b.is_ascii_digit()) {
        if let Ok(n @ 0..=99999) = s.parse::<usize>() {
            return Ok(n);
        }
    }
    Err(format!("error {part} {field} number\n"))
}

fn runs(s: &str, part: usize) -> Result<Vec<Run>, String> {
    let words: Vec<_> = s.split_ascii_whitespace().collect();
    let mut time = 0;
    let mut v = Vec::new();
    for (i, pair) in words.chunks(2).enumerate() {
        let f = 2 * i + 1;
        if i >= 128 {
            return Err(format!("error {part} {f} runs\n"));
        }
        let n = num(pair[0], part, f)?;
        if n == 0 || time + n > 32768 {
            return Err(format!("error {part} {f} length\n"));
        }
        let Some(l) = pair.get(1) else {
            return Err(format!("error {part} {} missing\n", f + 1));
        };
        let level = num(l, part, f + 1)?;
        if level > 1023 {
            return Err(format!("error {part} {} level\n", f + 1));
        }
        v.push(Run {
            start: time,
            end: time + n,
            level,
        });
        time += n;
    }
    Ok(v)
}

fn parse(line: &str) -> Result<(&str, Capture), String> {
    if line.len() > 8192 {
        return Err("error 0 0 line\n".into());
    }
    let sections: Vec<_> = line.split('|').collect();
    let [head, a, b] = sections[..] else {
        return Err("error 0 0 sections\n".into());
    };
    let h: Vec<_> = head.split_ascii_whitespace().collect();
    if !(4..=5).contains(&h.len()) {
        return Err("error 0 0 header\n".into());
    }
    let lo = num(h[1], 0, 2)?;
    let hi = num(h[2], 0, 3)?;
    if lo >= hi || hi > 1023 {
        return Err("error 0 3 thresholds\n".into());
    }
    let delay = num(h[3], 0, 4)?;
    if delay > 32768 {
        return Err("error 0 4 delay\n".into());
    }
    let preset = h.get(4).copied().unwrap_or("E4");
    if !matches!(preset, "E4" | "O4" | "E8" | "O8") {
        return Err("error 0 5 preset\n".into());
    }
    Ok((
        h[0],
        Capture {
            lo,
            hi,
            delay,
            width: if preset.ends_with('4') { 4 } else { 8 },
            odd: preset.starts_with('O'),
            wires: [runs(a, 1)?, runs(b, 2)?],
        },
    ))
}

fn describe(c: &Capture) -> String {
    let [a, b] = c.wires.each_ref().map(|w| w.last().map_or(0, |r| r.end));
    let mut out = format!(
        "capture {} {} {} {} {} {a} {b}\n",
        c.lo, c.hi, c.delay, c.width, c.odd
    );
    for (side, wire) in c.wires.iter().enumerate() {
        for (i, r) in wire.iter().enumerate() {
            writeln!(
                out,
                "run {} {} {} {} {}",
                side + 1,
                i + 1,
                r.start,
                r.end,
                r.level
            )
            .unwrap();
        }
    }
    out
}

fn analyze(cmd: &str, c: &Capture) -> String {
    match cmd {
        "votes" => votes(c),
        "data" => data(c),
        "frames" => frames(c),
        "echo" => echo(c),
        _ if cmd.starts_with("review/") => review(cmd, c),
        _ if cmd.starts_with("sample/") => sample_at(cmd, c),
        _ if cmd.starts_with("proof/") => proof(cmd, c),
        "ticks" | "jump" => trace(c, cmd == "jump"),
        _ if cmd.starts_with("cut/") => cut(cmd, c),
        _ if cmd.starts_with("retry/") => repeat(cmd, c),
        "count-ticks" | "count-jump" => measured(c, cmd == "count-jump", false),
        "runs" => describe(c),
        "levels" => levels(c),
        _ => "error 0 1 command\n".into(),
    }
}

fn main() {
    let timed = std::env::args().nth(1).as_deref() == Some("--measure");
    let mut text = String::new();
    std::io::stdin().read_to_string(&mut text).unwrap();
    for (i, line) in text.lines().enumerate() {
        if !timed && line.trim_ascii_start().starts_with("team/") && line.len() <= 8192 {
            print!("@{}\n{}", i + 1, team(line).unwrap_or_else(|e| e));
            continue;
        }
        let out = match parse(line) {
            Ok((cmd, c)) if timed => measured(&c, cmd == "count-jump", true),
            Ok((cmd, c)) => analyze(cmd, &c),
            Err(e) => e,
        };
        print!("@{}\n{}", i + 1, out);
    }
}

#[derive(Clone, Copy)]
struct Tick {
    high: bool,
    run: usize,
    source: usize,
    fall: bool,
}

fn expand(c: &Capture, wire: &[Run]) -> Vec<Tick> {
    let mut ticks = Vec::new();
    let mut high = true;
    let mut source = 0;
    for (i, r) in wire.iter().enumerate() {
        for _ in r.start..r.end {
            let prev = high;
            if r.level <= c.lo || r.level >= c.hi {
                high = r.level >= c.hi;
                source = i + 1;
            }
            ticks.push(Tick {
                high,
                run: i + 1,
                source,
                fall: prev && !high,
            });
        }
    }
    ticks
}

fn levels(c: &Capture) -> String {
    let mut out = String::new();
    for (i, w) in c.wires.iter().enumerate() {
        let side = i + 1;
        let ticks = expand(c, w);
        for r in w {
            let t = ticks[r.start];
            writeln!(
                out,
                "level {side} {} {} {} {}",
                t.run, r.start, t.high, t.source
            )
            .unwrap();
            if t.fall {
                writeln!(out, "fall {side} {}", r.start).unwrap();
            }
        }
    }
    out
}

struct Vote {
    trial: usize,
    bit: usize,
    center: usize,
    mask: usize,
    high: bool,
}

#[derive(Default)]
struct Events {
    visited: usize,
    votes: Vec<Vote>,
    decided: Vec<Trial>,
    readings: Vec<(usize, usize, usize, Option<usize>)>,
}

fn scan(c: &Capture, w: &[Run]) -> Events {
    strategy(c, w, false)
}

fn strategy(c: &Capture, w: &[Run], jump: bool) -> Events {
    let mut result = Events::default();
    let mut trial = 0;
    let mut start = None;
    let mut mask = 0;
    let mut data = 0usize;
    let mut parity = false;
    let mut next = 0;
    let mut samples = 0;
    let mut level = true;
    for r in w {
        let was = level;
        if r.level <= c.lo {
            level = false;
        }
        if r.level >= c.hi {
            level = true;
        }
        let mut i = r.start;
        if was && !level && start.is_none() {
            start = Some(i);
            data = 0;
            parity = false;
            next = 0;
            trial += 1;
        }
        while i < r.end {
            result.visited += 1;
            let Some(s) = start else {
                if jump {
                    break;
                }
                i += 1;
                continue;
            };
            let bit = next;
            let center = s + bit * c.width + c.width / 2;
            if i < center - 1 {
                i = if jump { center - 1 } else { i + 1 };
                continue;
            }
            samples += 1;
            mask |= (level as usize) << (i + 1 - center);
            if i == center + 1 {
                let high = matches!(mask, 3 | 5 | 6 | 7);
                result.votes.push(Vote {
                    trial,
                    bit,
                    center,
                    mask,
                    high,
                });
                mask = 0;
                next += 1;
                samples = 0;
                match bit {
                    0 if high => {
                        result.readings.push((trial, s, i, None));
                        result.decided.push(Trial::False(trial, s, i));
                        start = None;
                    }
                    1..=8 => {
                        data += (high as usize) << (bit - 1);
                        if bit == 8 {
                            result.readings.push((trial, s, i, Some(data)));
                        }
                    }
                    9 => parity = (data.count_ones() % 2 == 1) ^ high ^ c.odd,
                    10 => {
                        result.decided.push(Trial::Full(Frame {
                            trial,
                            start: s,
                            tick: i,
                            data,
                            parity,
                            stop: !high,
                        }));
                        start = None;
                    }
                    _ => (),
                }
            }
            i += 1;
            if jump {
                if start.is_none() {
                    break;
                }
                i = s + next * c.width + c.width / 2 - 1 + samples;
            }
        }
    }
    if let Some(s) = start {
        result.decided.push(Trial::Short(
            trial,
            s,
            w.last().unwrap().end,
            next,
            data,
            samples,
            mask,
        ));
    }
    result
}

fn votes(c: &Capture) -> String {
    let mut out = String::new();
    for (i, w) in c.wires.iter().enumerate() {
        for v in scan(c, w).votes {
            let m = v.center;
            writeln!(
                out,
                "vote {} {} {} {} {m} {} {} {}",
                i + 1,
                v.trial,
                v.bit,
                m - 1,
                m + 1,
                v.mask,
                v.high
            )
            .unwrap();
        }
    }
    out
}

fn data(c: &Capture) -> String {
    let mut out = String::new();
    for (i, wire) in c.wires.iter().enumerate() {
        let side = i + 1;
        for (trial, s, tick, value) in scan(c, wire).readings {
            if let Some(v) = value {
                writeln!(out, "data {side} {trial} {s} {tick} {v}").unwrap();
            } else {
                writeln!(out, "false {side} {trial} {s} {tick}").unwrap();
            }
        }
    }
    out
}

#[derive(Clone, Copy)]
struct Frame {
    trial: usize,
    start: usize,
    tick: usize,
    data: usize,
    parity: bool,
    stop: bool,
}

enum Trial {
    False(usize, usize, usize),
    Full(Frame),
    Short(usize, usize, usize, usize, usize, usize, usize),
}

fn write_trials(out: &mut String, side: usize, events: &Events) {
    for t in &events.decided {
        match t {
            Trial::False(n, s, i) => writeln!(out, "false {side} {n} {s} {i}"),
            Trial::Full(f) => writeln!(
                out,
                "frame {side} {} {} {} {} {} {}",
                f.trial, f.start, f.tick, f.data, f.parity, f.stop
            ),
            Trial::Short(n, s, i, k, d, count, mask) => writeln!(
                out,
                "short {side} {n} {s} {i} {k} {} {d} {count} {mask}",
                k.saturating_sub(1).min(8)
            ),
        }
        .unwrap();
    }
}

fn frames(c: &Capture) -> String {
    let mut out = String::new();
    for (i, w) in c.wires.iter().enumerate() {
        write_trials(&mut out, i + 1, &scan(c, w));
    }
    out
}

fn full(events: &Events) -> Vec<Frame> {
    events
        .decided
        .iter()
        .filter_map(|t| match t {
            Trial::Full(f) => Some(*f),
            _ => None,
        })
        .collect()
}

fn fields(f: &Frame) -> String {
    format!("{} {} {}", f.data, f.parity, f.stop)
}

fn echoes(sent: &[Frame], returned: &[Frame], limit: usize) -> String {
    let mut out = String::new();
    for i in 0..sent.len().max(returned.len()) {
        let n = i + 1;
        match (sent.get(i), returned.get(i)) {
            (Some(a), Some(b)) => {
                let d = b.start as isize - a.start as isize;
                writeln!(
                    out,
                    "echo {n} {} {} {d} {} {} {}",
                    fields(a),
                    fields(b),
                    a.data != b.data,
                    d < 0,
                    d > limit as isize
                )
                .unwrap();
            }
            (Some(a), None) => writeln!(out, "missing {n} {}", fields(a)).unwrap(),
            (None, Some(b)) => writeln!(out, "extra {n} {}", fields(b)).unwrap(),
            _ => unreachable!(),
        }
    }
    out
}

fn echo(c: &Capture) -> String {
    let [sent, returned] = c.wires.each_ref().map(|w| full(&scan(c, w)));
    echoes(&sent, &returned, c.delay)
}

fn sample(out: &mut String, w: &[Run], ticks: &[Tick], i: usize) {
    let t = ticks[i];
    let r = w[t.run - 1];
    write!(
        out,
        "sample {i} {} {} {} {} {}",
        t.run, r.start, r.end, r.level, t.high
    )
    .unwrap();
    if t.source == 0 {
        out.push_str(" initial\n");
    } else {
        let f = w[t.source - 1];
        writeln!(out, " force {} {} {} {}", t.source, f.start, f.end, f.level).unwrap();
    }
}

fn sample_at(cmd: &str, c: &Capture) -> String {
    let args: Vec<_> = cmd.split('/').skip(1).map(str::parse::<usize>).collect();
    let [Ok(side @ 1..=2), Ok(tick)] = args[..] else {
        return "error 0 1 command\n".into();
    };
    let w = &c.wires[side - 1];
    let ticks = expand(c, w);
    if tick >= ticks.len() {
        return "no sample\n".into();
    }
    let mut out = String::new();
    sample(&mut out, w, &ticks, tick);
    out
}

fn explain(out: &mut String, c: &Capture, side: usize, v: &Vote) {
    let trial = v.trial;
    let bit = v.bit;
    let w = &c.wires[side - 1];
    let m = v.center;
    writeln!(
        out,
        "vote {side} {trial} {bit} {} {m} {} {} {}",
        m - 1,
        m + 1,
        v.mask,
        v.high
    )
    .unwrap();
    let ticks = expand(c, w);
    for i in m - 1..=m + 1 {
        sample(out, w, &ticks, i);
    }
    let n = v.mask.count_ones();
    writeln!(out, "majority {} low {n} high", 3 - n).unwrap();
}

fn proof(cmd: &str, c: &Capture) -> String {
    let mut out = String::new();
    let args: Vec<_> = cmd.split('/').skip(1).map(str::parse::<usize>).collect();
    let [Ok(side @ 1..=2), Ok(trial @ 1..), Ok(bit @ 0..=10)] = args[..] else {
        return "error 0 1 command\n".into();
    };
    let w = &c.wires[side - 1];
    if let Some(v) = scan(c, w)
        .votes
        .into_iter()
        .find(|v| v.trial == trial && v.bit == bit)
    {
        explain(&mut out, c, side, &v);
    } else {
        out.push_str("no vote\n");
    }
    let other = Capture {
        odd: !c.odd,
        ..c.clone()
    };
    for (i, w) in c.wires.iter().enumerate() {
        let a = full(&scan(c, w));
        let b = full(&scan(&other, w));
        assert_eq!(a.len(), b.len());
        for (x, y) in a.iter().zip(&b) {
            assert_eq!(
                (x.start, x.tick, x.data, x.stop),
                (y.start, y.tick, y.data, y.stop)
            );
            assert_ne!(x.parity, y.parity);
        }
        if let Some(f) = a.first() {
            writeln!(
                out,
                "first {} {} parity {} {}",
                i + 1,
                f.trial,
                f.parity,
                !f.parity
            )
            .unwrap();
        } else {
            writeln!(out, "first {} none", i + 1).unwrap();
        }
    }
    out.push_str("same data and boundaries\n");
    out
}

fn trace_wire(out: &mut String, c: &Capture, i: usize, events: &Events, jump: bool) -> usize {
    let side = i + 1;
    let ticks = expand(c, &c.wires[i]);
    let mut seen = vec![!jump; ticks.len()];
    for r in &c.wires[i] {
        seen[r.start] = true;
    }
    for v in &events.votes {
        let m = v.center;
        seen[m - 1..=m + 1].fill(true);
        writeln!(
            out,
            "vote {side} {} {} {} {m} {} {} {}",
            v.trial,
            v.bit,
            m - 1,
            m + 1,
            v.mask,
            v.high
        )
        .unwrap();
    }
    if let Some(Trial::Short(_, _, end, _, _, n, _)) = events.decided.last() {
        seen[end - n..].fill(true);
    }
    write_trials(out, side, events);
    let high = ticks.last().is_none_or(|t| t.high);
    let source = ticks.last().map_or(0, |t| t.source);
    writeln!(
        out,
        "end {side} {} {high} {source} {} false true",
        ticks.len(),
        events.decided.len()
    )
    .unwrap();
    seen.iter().filter(|&&b| b).count()
}

fn trace(c: &Capture, jump: bool) -> String {
    let mut out = String::new();
    let [a, b] = c.wires.each_ref().map(|w| scan(c, w));
    let x = trace_wire(&mut out, c, 0, &a, jump);
    let y = trace_wire(&mut out, c, 1, &b, jump);
    out.push_str(&echoes(&full(&a), &full(&b), c.delay));
    writeln!(out, "visited {x} {y}").unwrap();
    out
}

fn snapshot(c: &Capture, side: usize, end: usize, done: bool) -> (String, usize, usize) {
    let w: Vec<_> = c.wires[side - 1]
        .iter()
        .take_while(|r| r.start < end)
        .map(|r| Run {
            end: r.end.min(end),
            ..*r
        })
        .collect();
    let ticks = expand(c, &w);
    let high = ticks.last().is_none_or(|t| t.high);
    let source = ticks.last().map_or(0, |t| t.source);
    let events = scan(c, &w);
    let mut live = " idle\n".to_owned();
    let mut decided = events.decided.len();
    if !done {
        if let Some(Trial::Short(_, s, _, k, d, n, m)) = events.decided.last() {
            live = format!(" live {s} {k} {} {d} {n} {m}\n", k.saturating_sub(1).min(8));
            decided -= 1;
        }
    }
    (
        format!(
            "state {side} {end} {high} {source} {} {decided} {done}{live}",
            events.decided.len()
        ),
        full(&events).len(),
        events.decided.len(),
    )
}

fn cut(cmd: &str, c: &Capture) -> String {
    let args: Vec<_> = cmd.split('/').skip(1).map(str::parse::<usize>).collect();
    let [x, y] = c.wires.each_ref().map(|w| w.last().map_or(0, |r| r.end));
    let [Ok(a), Ok(b)] = args[..] else {
        return "error 0 1 cut\n".into();
    };
    if a > x || b > y {
        return "error 0 1 cut\n".into();
    }
    let mut out = String::new();
    for (i, (left, right)) in [(a, b), (x, b), (x, b), (x, y), (x, y)]
        .into_iter()
        .enumerate()
    {
        let (sa, na, _) = snapshot(c, 1, left, i >= 3);
        let (sb, nb, _) = snapshot(c, 2, right, i == 4);
        writeln!(out, "round {} {} {}", i + 1, na.min(nb), na.abs_diff(nb)).unwrap();
        out.push_str(&sa);
        out.push_str(&sb);
    }
    let [tx, rx] = c.wires.each_ref().map(|w| scan(c, w));
    trace_wire(&mut out, c, 0, &tx, false);
    trace_wire(&mut out, c, 1, &rx, false);
    out.push_str(&echoes(&full(&tx), &full(&rx), c.delay));
    out
}

#[derive(Clone, Copy, PartialEq)]
struct Ticket {
    capture: usize,
    wire: usize,
    odd: bool,
    width: usize,
    round: usize,
    start: usize,
    end: usize,
    finish: bool,
}

fn refusal(want: Ticket, got: Ticket, matching: bool, ended: bool) -> &'static str {
    if ended {
        "ended"
    } else if got.capture != want.capture {
        "capture"
    } else if got.wire != want.wire {
        "wire"
    } else if got.width != want.width || got.odd != want.odd {
        "preset"
    } else if got.round != want.round {
        "round"
    } else if got.start != want.start {
        "offset"
    } else if got.end != want.end || got.finish != want.finish {
        "range"
    } else if !matching {
        "payload"
    } else {
        "valid"
    }
}

fn refused(out: &mut String, c: &Capture, reason: &str, n: usize, left: usize, right: usize) {
    let (_, a, ta) = snapshot(c, 1, left, reason == "ended");
    let (_, b, tb) = snapshot(c, 2, right, reason == "ended");
    writeln!(
        out,
        "refuse {reason} {n} {left} {ta} {right} {tb} {} {}",
        a.min(b),
        a.abs_diff(b)
    )
    .unwrap();
}

fn retry(c: &Capture, a: usize, b: usize) -> String {
    let mut out = String::new();
    let [x, y] = c.wires.each_ref().map(|w| w.last().map_or(0, |r| r.end));
    if a > x || b > y {
        return "error 0 1 cut\n".into();
    }
    let mut prior = (0, 0);
    for (i, now) in [(a, b), (x, b), (x, y), (x, y), (x, y)]
        .into_iter()
        .enumerate()
    {
        let n = i + 1;
        let tag = Ticket {
            capture: 1,
            wire: 2,
            odd: c.odd,
            width: c.width,
            round: n,
            start: prior.1,
            end: now.1,
            finish: n == 5,
        };
        if n == 3 {
            faults(&mut out, c, tag, prior.0, prior.1);
        }
        assert_eq!(refusal(tag, tag, true, false), "valid");
        prior = now;
        let next = Ticket {
            round: n + 1,
            start: now.1,
            ..tag
        };
        refused(
            &mut out,
            c,
            refusal(next, tag, true, tag.finish),
            n + 1,
            now.0,
            now.1,
        );
    }
    let [tx, rx] = c.wires.each_ref().map(|w| scan(c, w));
    trace_wire(&mut out, c, 0, &tx, false);
    trace_wire(&mut out, c, 1, &rx, false);
    out.push_str(&echoes(&full(&tx), &full(&rx), c.delay));
    out
}

fn repeat(cmd: &str, c: &Capture) -> String {
    let args: Vec<_> = cmd.split('/').skip(1).map(str::parse::<usize>).collect();
    let [Ok(a), Ok(b)] = args[..] else {
        return "error 0 1 cut\n".into();
    };
    retry(c, a, b)
}

fn measured(c: &Capture, jump: bool, timed: bool) -> String {
    let start = std::time::Instant::now();
    let [a, b] = c.wires.each_ref().map(|w| strategy(c, w, jump));
    let sent = full(&a);
    let received = full(&b);
    let pairs: Vec<_> = sent
        .iter()
        .zip(&received)
        .map(|(x, y)| {
            let delay = y.start as i64 - x.start as i64;
            (
                *x,
                *y,
                delay,
                x.data != y.data,
                delay < 0,
                delay > c.delay as i64,
            )
        })
        .collect();
    std::hint::black_box(&pairs);
    let elapsed = start.elapsed().as_nanos();
    let mut out = String::new();
    if timed {
        writeln!(out, "ns {elapsed}").unwrap();
    }
    let pending = sent.len().abs_diff(received.len());
    writeln!(
        out,
        "counts {} {} {} {} {} {}",
        a.visited + b.visited,
        c.wires[0].len() + c.wires[1].len(),
        a.votes.len() + b.votes.len(),
        sent.len().max(pending),
        pending,
        received.len()
    )
    .unwrap();
    trace_wire(&mut out, c, 0, &a, jump);
    trace_wire(&mut out, c, 1, &b, jump);
    out.push_str(&echoes(&sent, &received, c.delay));
    out
}

fn faults(out: &mut String, c: &Capture, tag: Ticket, left: usize, right: usize) {
    for got in [
        Ticket {
            start: tag.start + 1,
            ..tag
        },
        Ticket {
            capture: tag.capture + 1,
            ..tag
        },
        Ticket { wire: 1, ..tag },
        Ticket {
            odd: !tag.odd,
            ..tag
        },
        Ticket {
            end: tag.end + 1,
            ..tag
        },
        tag,
    ] {
        refused(
            out,
            c,
            refusal(tag, got, got != tag, false),
            tag.round,
            left,
            right,
        );
    }
}

struct Feed {
    capture: Capture,
    cuts: [usize; 2],
}

fn feed(line: &str, id: usize, a: &str, b: &str) -> Result<Feed, String> {
    let (_, capture) =
        parse(line).map_err(|e| e.replacen("error ", &format!("error team {id} "), 1))?;
    let mut cuts = [0; 2];
    for (i, t) in [a, b].into_iter().enumerate() {
        let end = capture.wires[i].last().map_or(0, |r| r.end);
        cuts[i] = t
            .parse::<usize>()
            .ok()
            .filter(|&x| x <= end)
            .ok_or_else(|| format!("error team {id} cut\n"))?;
    }
    Ok(Feed { capture, cuts })
}

struct Answer {
    tag: Ticket,
    state: String,
    frames: usize,
    trials: usize,
    final_events: Option<Events>,
}

// Compute each prefix anew, tick by tick, so the reference never relies on
// the product's incremental state or clipping across a continuation.
fn job(inputs: &[Feed], batch: &[Ticket]) -> Vec<Answer> {
    batch
        .iter()
        .map(|&tag| {
            let c = &inputs[tag.capture - 1].capture;
            let (state, frames, trials) = snapshot(c, tag.wire, tag.end, tag.finish);
            Answer {
                tag,
                state,
                frames,
                trials,
                final_events: tag.finish.then(|| scan(c, &c.wires[tag.wire - 1])),
            }
        })
        .collect()
}

fn execute(slots: usize, inputs: &[Feed], tags: &[Ticket]) -> Vec<Answer> {
    if slots == 0 {
        return job(inputs, tags);
    }
    std::thread::scope(|scope| {
        let mut workers = Vec::new();
        let mut tail = tags;
        for i in 1..=slots {
            let (batch, rest) = tail.split_at(if i == slots { tail.len() } else { 1 });
            tail = rest;
            workers.push(scope.spawn(move || job(inputs, batch)));
        }
        workers
            .into_iter()
            .flat_map(|w| w.join().unwrap())
            .collect()
    })
}

fn team(line: &str) -> Result<String, String> {
    let parts: Vec<_> = line.split(';').collect();
    fn head(s: &str) -> Vec<&str> {
        s.split_ascii_whitespace()
            .next()
            .unwrap_or("")
            .split('/')
            .collect()
    }
    let header = "error team header\n";
    let h = head(parts[0]);
    let ["team", count, order, a, b] = h[..] else {
        return Err(header.into());
    };
    let slots = match count {
        "serial" => 0,
        "1" | "2" | "3" | "4" => count.parse::<usize>().unwrap(),
        _ => return Err(header.into()),
    };
    let reverse = match order {
        "forward" => false,
        "reverse" => true,
        _ => return Err(header.into()),
    };
    if parts.len() > 2 || (slots > 0 && (slots > 2) != (parts.len() == 2)) {
        return Err("error team group\n".into());
    }
    let mut inputs = vec![feed(parts[0], 1, a, b)?];
    if parts.len() == 2 {
        let h = head(parts[1]);
        let ["pair", x, y] = h[..] else {
            return Err(header.into());
        };
        inputs.push(feed(parts[1], 2, x, y)?);
    }
    let mut logs: Vec<_> = (1..=inputs.len())
        .map(|i| format!("capture {i}\n"))
        .collect();
    let mut prior = vec![0; inputs.len() * 2];
    for round in 1..=6 {
        let tags: Vec<_> = prior
            .iter()
            .enumerate()
            .map(|(i, &start)| {
                let f = &inputs[i / 2];
                let c = &f.capture;
                let limit = c.wires[i % 2].last().map_or(0, |r| r.end);
                let end = if round > 3 {
                    limit
                } else {
                    limit.min(f.cuts[i % 2] + round - 1)
                };
                Ticket {
                    capture: i / 2 + 1,
                    wire: i % 2 + 1,
                    odd: c.odd,
                    width: c.width,
                    round,
                    start,
                    end,
                    finish: round == 6,
                }
            })
            .collect();
        let replies = execute(slots, &inputs, &tags);
        assert_eq!(tags.len(), replies.len());
        for j in 0..tags.len() {
            let i = if reverse { tags.len() - 1 - j } else { j };
            assert_eq!(refusal(tags[i], replies[i].tag, true, false), "valid");
        }
        for (i, pair) in replies.chunks_exact(2).enumerate() {
            let (tx, rx) = (&pair[0], &pair[1]);
            let out = &mut logs[i];
            let c = &inputs[i].capture;
            if round == 4 {
                faults(out, c, rx.tag, tx.tag.start, rx.tag.start);
                let visits = strategy(c, &c.wires[0], true).visited;
                let expected = trace_wire(&mut String::new(), c, 0, &scan(c, &c.wires[0]), true);
                assert_eq!(visits, expected);
                let claimed = visits + 1;
                if expected != claimed {
                    refused(out, c, "evidence", round, tx.tag.start, rx.tag.start);
                }
            }
            prior[2 * i] = tx.tag.end;
            prior[2 * i + 1] = rx.tag.end;
            let pairs = tx.frames.min(rx.frames);
            let pending = tx.frames.abs_diff(rx.frames);
            writeln!(out, "round {round} {pairs} {pending}").unwrap();
            out.push_str(&tx.state);
            out.push_str(&rx.state);
            let next = Ticket {
                round: round + 1,
                start: tx.tag.end,
                ..tx.tag
            };
            let reason = refusal(next, tx.tag, true, tx.tag.finish);
            writeln!(
                out,
                "refuse {reason} {} {} {} {} {} {pairs} {pending}",
                round + 1,
                tx.tag.end,
                tx.trials,
                rx.tag.end,
                rx.trials
            )
            .unwrap();
            if round == 6 {
                let x = tx.final_events.as_ref().unwrap();
                let y = rx.final_events.as_ref().unwrap();
                trace_wire(out, c, 0, x, false);
                trace_wire(out, c, 1, y, false);
                out.push_str(&echoes(&full(x), &full(y), c.delay));
            }
        }
    }
    Ok(logs.concat())
}

fn review(cmd: &str, c: &Capture) -> String {
    let chosen = match cmd.strip_prefix("review/").unwrap() {
        "first" => None,
        s => match s.parse::<usize>() {
            Ok(n @ 1..) => Some(n - 1),
            _ => return "error 0 1 command\n".into(),
        },
    };
    let events = std::thread::scope(|s| {
        let tx = s.spawn(|| scan(c, &c.wires[0]));
        let rx = scan(c, &c.wires[1]);
        [tx.join().unwrap(), rx]
    });
    let [tx, rx] = events.each_ref().map(full);
    let size = tx.len().max(rx.len());
    let selected = chosen.or_else(|| {
        (0..size).find(|&i| match (tx.get(i), rx.get(i)) {
            (Some(a), Some(b)) => {
                a.data != b.data
                    || a.stop
                    || b.stop
                    || a.parity
                    || b.parity
                    || b.start < a.start
                    || b.start > a.start + c.delay
            }
            _ => true,
        })
    });
    let Some(i) = selected else {
        return format!("clean {size}\n");
    };
    if i >= size {
        return "no frame\n".into();
    }
    let mut out = format!("{}\n", echoes(&tx, &rx, c.delay).lines().nth(i).unwrap());
    let mut sides = Vec::new();
    for (j, f) in [tx.get(i), rx.get(i)].into_iter().enumerate() {
        if let Some(frame) = f {
            let side = j + 1;
            writeln!(
                out,
                "frame {side} {} {} {} {}",
                frame.trial,
                frame.start,
                frame.tick,
                fields(frame)
            )
            .unwrap();
            let votes: Vec<_> = events[j]
                .votes
                .iter()
                .filter(|v| v.trial == frame.trial)
                .collect();
            sides.push((side, votes));
        }
    }
    for k in 0..11 {
        if sides.len() == 2 {
            let (a, b) = (tx[i], rx[i]);
            let bits = |f: Frame| -> usize {
                match k {
                    0 => 0,
                    1..=8 => (f.data >> (k - 1)) & 1,
                    9 => (f.data.count_ones() as usize & 1) ^ c.odd as usize ^ f.parity as usize,
                    _ => (!f.stop) as usize,
                }
            };
            let different = bits(a) != bits(b);
            let divided = sides
                .iter()
                .any(|(_, v)| matches!(v[k].mask.count_ones(), 1 | 2));
            let error = k == 9 && (a.parity || b.parity) || k == 10 && (a.stop || b.stop);
            let timing = k == 0 && !(a.start..=a.start + c.delay).contains(&b.start);
            if !different && !divided && !error && !timing {
                continue;
            }
            writeln!(out, "inspect {k} {different} {divided} {error} {timing}").unwrap();
        }
        for (side, votes) in &sides {
            explain(&mut out, c, *side, votes[k]);
        }
    }
    out
}
