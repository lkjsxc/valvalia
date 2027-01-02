// Independent oracle: index every epoch, then search each event's enclosing
// segment. Form an absolute signed rational time before rounding.
mod drift;
mod inverse;
mod join;
mod partition;
mod window;
use partition::{boundary, Interval};
use std::collections::BTreeMap;
use std::io::{self, BufRead};
use std::process::ExitCode;

type Row = ((i128, u32, usize), String);
type Markers = BTreeMap<u64, (i128, usize)>;

fn locate(m: &Markers, x: u64) -> Result<(i128, usize), &'static str> {
    if m.is_empty() {
        return Err("unanchored");
    }
    if let Some(&(tick, index)) = m.get(&x) {
        return Ok((tick, index.max(usize::from(m.len() > 1))));
    }
    let (&a, &(left, _)) = m.range(..x).next_back().ok_or("before")?;
    let (&b, &(right, segment)) = m.range(x..).next().ok_or("after")?;
    let num = left * i128::from(b - x) + right * i128::from(x - a);
    let den = i128::from(b - a);
    let tick = num.div_euclid(den) + i128::from(2 * num.rem_euclid(den) >= den);
    Ok((tick, segment))
}

enum Request {
    Point(u32, usize, u64),
    Pair(join::Join),
    Interval(Interval),
    Inverse(u32, usize, i128, i128),
}

fn device(id: &str) -> Result<u32, &'static str> {
    id.parse().ok().filter(|&n| n < 32).ok_or("Range")
}

fn sample_number(x: &str) -> Result<u64, &'static str> {
    x.parse()
        .ok()
        .filter(|&n| n <= i64::MAX as u64)
        .ok_or("Range")
}

fn tick(s: &str) -> Result<i128, &'static str> {
    s.parse()
        .ok()
        .filter(|t| (-4_000_000_000_000_000_000..=4_000_000_000_000_000_000).contains(t))
        .ok_or("Range")
}

fn point(markers: Option<&Markers>, x: u64) -> String {
    match markers.ok_or("epoch").and_then(|m| locate(m, x)) {
        Ok((t, s)) => format!("{t} {s}"),
        Err(e) => format!("- {e}"),
    }
}

#[derive(Default)]
struct State {
    previous: u64,
    epoch: usize,
    clock: Option<i128>,
}

// Decode the transport in full, independently of the streaming reader.
fn session(line: &[u8]) -> Option<(u64, Vec<u8>)> {
    let end = line.iter().position(|&b| b == b':')?;
    let name = &line[1..end];
    if name.is_empty() || name.len() > 20 || !name.iter().all(u8::is_ascii_digit) {
        return None;
    }
    let id = std::str::from_utf8(name).ok()?.parse().ok()?;
    let data = line[end + 1..]
        .iter()
        .copied()
        .filter(|&b| b != b'|')
        .collect();
    Some((id, data))
}

fn trace(line: &[u8], id: Option<u64>, pos: &mut usize) -> Result<(), &'static str> {
    if id.is_none() && line.len() > 65536 {
        return Err("Length");
    }
    if id.is_none() && !line.is_ascii() {
        return Err("Encoding");
    }
    let mut states: BTreeMap<u32, State> = BTreeMap::new();
    let mut anchors: BTreeMap<(u32, usize), Markers> = BTreeMap::new();
    let mut events = Vec::new();
    let mut requests = Vec::new();
    let mut limit = None;
    let mut run = None;
    let mut windows = Vec::new();
    let mut body = Vec::new();
    let (mut count, mut peak, mut start) = (0, 0, 0);
    for raw in line.split(|&b| b == b';') {
        *pos = start;
        let end = start + raw.len();
        if id.is_some() {
            let limit = 256.min(65536 - start);
            if let Some(i) = raw.iter().take(limit).position(|b| !b.is_ascii()) {
                *pos += i;
                return Err("Encoding");
            }
            if raw.len() > limit || (end == 65536 && end < line.len()) {
                *pos += limit;
                return Err("Length");
            }
        }
        let record = std::str::from_utf8(raw).unwrap();
        peak = peak.max(raw.len());
        start = end + 1;
        count += 1;
        if count > 1024 {
            return Err("Count");
        }
        let fields: Vec<_> = record.split_ascii_whitespace().collect();
        if fields.first() == Some(&"W") {
            let w = window::Window::parse(&fields)?;
            if id.is_none() || count != windows.len() + 1 {
                return Err("Syntax");
            }
            windows.push(w);
            continue;
        }
        if !windows.is_empty() {
            body.extend_from_slice(raw);
            body.push(b';');
        }
        let (id, counter, time) = match fields.as_slice() {
            ["R", width] => {
                let size: usize = width.parse().map_err(|_| "Range")?;
                if !(1..=1024).contains(&size) {
                    return Err("Range");
                }
                if run.replace(size).is_some() {
                    return Err("Syntax");
                }
                continue;
            }
            ["J", a, b, tol, cap] => {
                requests.push(Request::Pair(join::Join::parse(a, b, tol, cap)?));
                continue;
            }
            ["D", p, q] => {
                let threshold = (sample_number(p)?, sample_number(q)?);
                if threshold.1 == 0 {
                    return Err("Range");
                }
                if limit.replace(threshold).is_some() {
                    return Err("Syntax");
                }
                continue;
            }
            ["V", d, e, a, b] => {
                requests.push(Request::Inverse(
                    device(d)?,
                    e.parse().map_err(|_| "Range")?,
                    tick(a)?,
                    tick(b)?,
                ));
                continue;
            }
            ["I", d, e, x, f, y] => {
                requests.push(Request::Interval(Interval {
                    device: device(d)?,
                    epoch: e.parse().map_err(|_| "Range")?,
                    lo: boundary(x)?,
                    stop_epoch: f.parse().map_err(|_| "Range")?,
                    hi: boundary(y)?,
                }));
                continue;
            }
            ["P", d, e, x] => {
                requests.push(Request::Point(
                    device(d)?,
                    e.parse().map_err(|_| "Range")?,
                    sample_number(x)?,
                ));
                continue;
            }
            ["M", d, x, t] => (d, x, Some(t)),
            ["E", d, x] => (d, x, None),
            _ => return Err("Syntax"),
        };
        let device = device(id)?;
        let sample = sample_number(counter)?;
        let state = states.entry(device).or_default();
        state.epoch += usize::from(sample < state.previous);
        state.previous = sample;
        let key = (device, state.epoch);
        let m = anchors.entry(key).or_default();
        if let Some(s) = time {
            let tick = tick(s)?;
            if let Some(&(old, _)) = m.get(&sample) {
                if tick != old {
                    return Err("Conflict");
                }
            } else {
                if state.clock.is_some_and(|prev| tick <= prev) {
                    return Err("Clock");
                }
                state.clock = Some(tick);
                m.insert(sample, (tick, m.len()));
            }
        } else {
            events.push((key, sample, *pos));
        }
    }

    let resets: usize = states.values().map(|s| s.epoch).sum();
    if let Some(id) = id {
        println!("session {id} {} {count} {peak}", line.len());
    }
    let mut rows: Vec<Row> = Vec::new();
    for (ordinal, (key @ (device, epoch), x, at)) in events.iter().copied().enumerate() {
        let (order, result) = match locate(&anchors[&key], x) {
            Ok((t, segment)) => (t, format!("{t} {segment}")),
            Err(reason) => (i128::MAX, format!("- {reason}")),
        };
        let source = if id.is_some() {
            format!(" @{at}")
        } else {
            String::new()
        };
        rows.push((
            (order, device, ordinal),
            format!("{device} {ordinal} {epoch} {x} {result}{source}"),
        ));
    }
    rows.sort_by_key(|(key, _)| *key);
    check_owners(line, &events, &rows);
    if !windows.is_empty() {
        window::report(
            &windows,
            id.unwrap(),
            &body,
            &anchors,
            &events,
            &rows,
            &requests,
            limit,
        );
        return Ok(());
    }
    println!("ok {resets} {}", events.len());
    for (_, row) in &rows {
        println!("{row}");
    }
    for (i, request) in requests.into_iter().enumerate() {
        match request {
            Request::Pair(query) => query.report(i, &rows),
            Request::Inverse(d, e, low, high) => {
                let prefix = format!("v {i} {d} {e} {low} {high}");
                match inverse::answer(anchors.get(&(d, e)), low, high) {
                    Ok((x, y)) => println!("{prefix} {x} {y}"),
                    Err(reason) => println!("{prefix} - {reason}"),
                }
            }
            Request::Interval(q) => {
                partition::report(i, q, anchors.get(&(q.device, q.epoch)), limit)
            }
            Request::Point(d, e, x) => {
                let answer = point(anchors.get(&(d, e)), x);
                println!("p {i} {d} {e} {x} {answer}");
            }
        }
    }
    Ok(())
}

// Bind sorted rows back to the original byte stream before emitting any
// answers. Two equal readings must still have distinct source ordinals.
fn check_owners(line: &[u8], events: &[((u32, usize), u64, usize)], rows: &[Row]) {
    assert_eq!(rows.len(), events.len());
    assert!(rows.windows(2).all(|w| w[0].0 < w[1].0));
    let mut seen = vec![false; events.len()];
    for &((_, device, n), _) in rows {
        assert!(!std::mem::replace(&mut seen[n], true));
        let ((d, _), sample, offset) = events[n];
        assert_eq!(device, d);
        assert!(offset == 0 || line[offset - 1] == b';');
        let record = line[offset..].split(|&byte| byte == b';').next().unwrap();
        let mut words = std::str::from_utf8(record)
            .unwrap()
            .split_ascii_whitespace();
        assert_eq!(words.next(), Some("E"));
        assert_eq!(words.next().unwrap().parse::<u32>().unwrap(), d);
        assert_eq!(words.next().unwrap().parse::<u64>().unwrap(), sample);
        assert!(words.next().is_none());
    }
    assert!(seen.iter().all(|&owned| owned));
}

fn main() -> ExitCode {
    let mut code = ExitCode::SUCCESS;
    for line in io::stdin().lock().split(b'\n') {
        let Ok(bytes) = line else {
            return ExitCode::from(1);
        };
        let mut offset = 0;
        if bytes.starts_with(b"@") {
            let Some((id, line)) = session(&bytes) else {
                println!("error - 0 Session");
                code = ExitCode::from(2);
                continue;
            };
            if let Err(reason) = trace(&line, Some(id), &mut offset) {
                println!("error {id} {offset} {reason}");
                code = ExitCode::from(2);
            }
        } else if let Err(reason) = trace(&bytes, None, &mut offset) {
            println!("error {reason}");
            code = ExitCode::from(2);
        }
    }
    code
}
