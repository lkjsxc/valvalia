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
    for (i, record) in std::str::from_utf8(line).unwrap().split(';').enumerate() {
        if i >= 1024 {
            return Err("Count");
        }
        let fields: Vec<_> = record.split_ascii_whitespace().collect();
        let (id, counter, time) = match fields.as_slice() {
            ["M", d, x, t] => (d, x, Some(t)),
            ["E", d, x] => (d, x, None),
            _ => return Err("Syntax"),
        };
        let device = id.parse::<u32>().map_err(|_| "Range")?;
        let sample = counter.parse::<u64>().map_err(|_| "Range")?;
        if device > 31 || sample > 0x7fff_ffff_ffff_ffff {
            return Err("Range");
        }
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
