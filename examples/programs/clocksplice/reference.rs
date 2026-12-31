// Independent oracle: index every epoch, then search each event's enclosing
// segment. Form an absolute signed rational time before rounding.
use std::collections::BTreeMap;
use std::io::{self, BufRead};
use std::process::ExitCode;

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

fn trace(line: &[u8]) -> Result<(), &'static str> {
    if line.len() > 65536 {
        return Err("Length");
    }
    if !line.is_ascii() {
        return Err("Encoding");
    }
    let mut states: BTreeMap<u32, State> = BTreeMap::new();
    let mut anchors: BTreeMap<(u32, usize), Markers> = BTreeMap::new();
    let mut events = Vec::new();
    let mut requests = Vec::new();
    for (i, record) in std::str::from_utf8(line).unwrap().split(';').enumerate() {
        if i >= 1024 {
            return Err("Count");
        }
        let fields: Vec<_> = record.split_ascii_whitespace().collect();
        let (id, counter, time) = match fields.as_slice() {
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
            let tick = s.parse::<i128>().map_err(|_| "Range")?;
            if !(-4_000_000_000_000_000_000..=4_000_000_000_000_000_000).contains(&tick) {
                return Err("Range");
            }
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
            events.push((key, sample));
        }
    }

    let resets: usize = states.values().map(|s| s.epoch).sum();
    println!("ok {resets} {}", events.len());
    let mut rows = BTreeMap::new();
    for (ordinal, (key @ (device, epoch), x)) in events.into_iter().enumerate() {
        let (order, result) = match locate(&anchors[&key], x) {
            Ok((t, segment)) => (t, format!("{t} {segment}")),
            Err(reason) => (i128::MAX, format!("- {reason}")),
        };
        rows.insert(
            (order, device, ordinal),
            format!("{device} {ordinal} {epoch} {x} {result}"),
        );
    }
    for row in rows.values() {
        println!("{row}");
    }
    for (i, request) in requests.into_iter().enumerate() {
        match request {
            Request::Point(d, e, x) => {
                let answer = point(anchors.get(&(d, e)), x);
                println!("p {i} {d} {e} {x} {answer}");
            }
        }
    }
    Ok(())
}

fn main() -> ExitCode {
    let mut code = ExitCode::SUCCESS;
    for line in io::stdin().lock().split(b'\n') {
        let Ok(bytes) = line else {
            return ExitCode::from(1);
        };
        if let Err(reason) = trace(&bytes) {
            println!("error {reason}");
            code = ExitCode::from(2);
        }
    }
    code
}
