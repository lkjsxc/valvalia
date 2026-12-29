// Independent, straight-line Rust witness. All positions refer to input frames.
use std::io::{self, Read};
type Error = (usize, &'static str);
type Answer<T> = Result<T, Error>;

struct Track {
    name: String,
    start: usize,
    ids: [usize; 2],
    data: Vec<i16>,
    line: usize,
    changes: Vec<(usize, usize, usize)>,
}

#[derive(Default)]
struct Sheet {
    filters: Vec<(String, Vec<i16>)>,
    tracks: Vec<Track>,
}

fn name(s: &str, line: usize) -> Answer<String> {
    if s.len() > 24 || !s.bytes().all(|c| c.is_ascii_alphanumeric() || c == b'_') {
        return Err((line, "name"));
    }
    Ok(s.to_owned())
}

fn parse(src: &str) -> Answer<Sheet> {
    let mut s = Sheet::default();
    for (i, row) in src.lines().enumerate().skip(1) {
        let n = i + 1;
        let fields: Vec<_> = row.split_ascii_whitespace().collect();
        let lookup = |x, why| {
            s.filters
                .iter()
                .position(|(key, _)| key == x)
                .ok_or((n, why))
        };
        match &fields[..] {
            [] => (),
            ["filter", key, values @ ..] if (1..=64).contains(&values.len()) => {
                if s.filters.len() >= 32 {
                    return Err((n, "filters"));
                }
                let key = name(key, n)?;
                if s.filters.iter().any(|f| f.0 == key) {
                    return Err((n, "duplicate-filter"));
                }
                let taps = values
                    .iter()
                    .map(|v| {
                        v.parse::<i16>()
                            .ok()
                            .filter(|t| (-256..=256).contains(t))
                            .ok_or((n, "tap"))
                    })
                    .collect::<Answer<Vec<_>>>()?;
                s.filters.push((key, taps));
            }
            ["filter", ..] => return Err((n, "taps")),
            ["track", key, pos, l, r, values @ ..] => {
                if s.tracks.len() >= 8 {
                    return Err((n, "tracks"));
                }
                if values.len() > 1024 {
                    return Err((n, "samples"));
                }
                let key = name(key, n)?;
                if s.tracks.iter().any(|t| t.name == key) {
                    return Err((n, "duplicate-track"));
                }
                let start = pos
                    .parse::<i32>()
                    .ok()
                    .filter(|p| (0..4096).contains(p))
                    .ok_or((n, "start"))? as usize;
                let ids = [lookup(*l, "left")?, lookup(*r, "right")?];
                if start + values.len() > 4096 {
                    return Err((n, "length"));
                }
                let data = values
                    .iter()
                    .map(|v| v.parse().map_err(|_| (n, "sample")))
                    .collect::<Answer<Vec<i16>>>()?;
                s.tracks.push(Track {
                    name: key,
                    start,
                    ids,
                    data,
                    line: n,
                    changes: vec![],
                });
            }
            ["track", ..] => return Err((n, "initial")),
            ["change", key, at, side, filter] => {
                let t = s
                    .tracks
                    .iter_mut()
                    .find(|t| t.name == *key)
                    .ok_or((n, "track"))?;
                let pos = at
                    .parse::<usize>()
                    .ok()
                    .filter(|&x| x < 4096)
                    .ok_or((n, "time"))?;
                let c = match *side {
                    "L" => 0,
                    "R" => 1,
                    _ => return Err((n, "side")),
                };
                let id = lookup(*filter, "filter")?;
                if pos <= t.start || pos >= t.start + t.data.len() {
                    return Err((n, "time"));
                }
                if t.changes.len() == 256 {
                    return Err((n, "changes"));
                }
                if t.changes.iter().any(|&(p, k, _)| p == pos && c == k) {
                    return Err((n, "conflict"));
                }
                t.changes.push((pos, c, id));
                t.changes.sort_by_key(|x| x.0);
            }
            ["change", ..] => return Err((n, "change")),
            _ => return Err((n, "record")),
        }
    }
    for t in &s.tracks {
        for pos in t.start..t.start + t.data.len() {
            if (0..2).any(|c| pos + s.filters[active(t, pos, c)].1.len() > 4096) {
                return Err((t.line, "length"));
            }
        }
    }
    Ok(s)
}

fn active(t: &Track, at: usize, side: usize) -> usize {
    t.changes
        .iter()
        .rev()
        .find(|&&(p, c, _)| p <= at && c == side)
        .map_or(t.ids[side], |&(_, _, id)| id)
}

fn scale(x: i64) -> (i16, usize) {
    let n = x / 256;
    let pcm = n.clamp(-32768, 32767);
    (pcm as i16, usize::from(pcm != n))
}

fn channel(s: &Sheet, t: &Track, side: usize) -> Vec<i64> {
    let mut sums = vec![];
    for (i, &sample) in t.data.iter().enumerate() {
        let start = i + t.start;
        let taps = &s.filters[active(t, start, side)].1;
        sums.resize(sums.len().max(start + taps.len()), 0i64);
        for (j, &tap) in taps.iter().enumerate() {
            sums[start + j] += i64::from(sample) * i64::from(tap);
        }
    }
    sums
}

fn stereo(sums: &[[i64; 2]]) -> String {
    let mut text = String::new();
    let mut clips = [0usize; 2];
    for &[l, r] in sums {
        let (a, x) = scale(l);
        let (b, y) = scale(r);
        clips[0] += x;
        clips[1] += y;
        text += &format!("{l} {r} {a} {b}\n");
    }
    text + &format!("frames {} clips {} {}\n", sums.len(), clips[0], clips[1])
}

fn mix(s: &Sheet) -> Vec<[i64; 2]> {
    scatter(s, s.tracks.iter())
}

fn scatter<'a>(s: &Sheet, tracks: impl Iterator<Item = &'a Track>) -> Vec<[i64; 2]> {
    let mut sums = vec![];
    for t in tracks {
        for (i, &x) in t.data.iter().enumerate() {
            let pos = t.start + i;
            for side in 0..2 {
                let taps = &s.filters[active(t, pos, side)].1;
                sums.resize(sums.len().max(pos + taps.len()), [0i64; 2]);
                for (j, &gain) in taps.iter().enumerate() {
                    sums[pos + j][side] += i64::from(x) * i64::from(gain);
                }
            }
        }
    }
    sums
}

// Only for the ring cost comparison. Ordinary Rust comparisons always
// scatter into a full vector, independently of valvalia's stream protocol.
fn ring(s: &Sheet, size: usize) -> String {
    let mut buffers = vec![[[0i64; 2]; 64]; s.tracks.len()];
    let mut text = String::new();
    let mut clips = [0usize; 2];
    let mut stop = 0;
    for t in &s.tracks {
        for at in t.start..t.start + t.data.len() {
            for side in 0..2 {
                stop = stop.max(at + s.filters[active(t, at, side)].1.len());
            }
        }
    }
    for begin in (0..stop).step_by(size) {
        for at in begin..stop.min(begin + size) {
            let mut sum = [0i64; 2];
            for (buf, t) in buffers.iter_mut().zip(&s.tracks) {
                let index = at % 64;
                if let Some(&x) = t.data.get(at.wrapping_sub(t.start)) {
                    for side in 0..2 {
                        let response = &s.filters[active(t, at, side)].1;
                        for (delay, &tap) in response.iter().enumerate() {
                            buf[(at + delay) % 64][side] += i64::from(tap) * i64::from(x);
                        }
                    }
                }
                for side in 0..2 {
                    sum[side] += buf[index][side]
                }
                buf[index] = [0; 2];
            }
            let [l, r] = sum;
            let (a, x) = scale(l);
            let (b, y) = scale(r);
            clips[0] += x;
            clips[1] += y;
            text += &format!("{l} {r} {a} {b}\n");
        }
    }
    text + &format!("frames {} clips {} {}\n", stop, clips[0], clips[1])
}

fn audit(s: &Sheet, width: usize) -> String {
    let end = s
        .tracks
        .iter()
        .filter(|t| !t.data.is_empty())
        .map(|t| t.start + t.data.len())
        .max()
        .unwrap_or(0);
    let mut text = String::new();
    let mut peak = 0;
    for (index, start) in (0..end).step_by(width).enumerate() {
        let stop = (start + width).min(end);
        let mut ids = vec![];
        for t in &s.tracks {
            for pos in start.max(t.start)..stop.min(t.start + t.data.len()) {
                for side in 0..2 {
                    ids.push(active(t, pos, side))
                }
            }
        }
        ids.sort();
        ids.dedup();
        if index % 2 == 1 {
            ids.reverse()
        }
        peak = peak.max(ids.len());
        text += &format!("table {start} {stop} {ids:?}\n");
    }
    let mut pending = 0;
    for t in &s.tracks {
        for c in 0..2 {
            pending += channel(s, t, c)
                .iter()
                .skip(end)
                .filter(|&&v| v != 0)
                .count();
        }
    }
    let count = s.tracks.len() * 128;
    text += &format!("released {end} nonzero {pending}\n");
    text += &format!(
        "samples 0 copies 0 sums {count} bytes {} table {}\n",
        count * 8,
        256 + peak * 24
    );
    text
}

fn wave(frames: &[[i64; 2]]) -> String {
    use std::fmt::Write;
    let size = frames.len() as u32 * 4;
    let mut bytes = b"RIFF".to_vec();
    bytes.extend((size + 36).to_le_bytes());
    bytes.extend(b"WAVEfmt ");
    bytes.extend(16u32.to_le_bytes());
    for field in [1u16, 2] {
        bytes.extend(field.to_le_bytes())
    }
    for field in [8000u32, 32000] {
        bytes.extend(field.to_le_bytes())
    }
    for field in [4u16, 16] {
        bytes.extend(field.to_le_bytes())
    }
    bytes.extend(b"data");
    bytes.extend(size.to_le_bytes());
    for &x in frames.iter().flatten() {
        bytes.extend(scale(x).0.to_le_bytes())
    }
    let mut text = String::new();
    for byte in bytes {
        write!(text, "{byte:02x}").unwrap()
    }
    text + "\n"
}

// Each scoped thread independently accumulates the full response of its
// own tracks. The parent joins in worker order before scaling anything.
fn parallel(s: &Sheet, arguments: &str) -> Answer<String> {
    let words: Vec<_> = arguments.split_ascii_whitespace().collect();
    let [form, order, pattern] = &words[..] else {
        return Err((1, "command"));
    };
    if !matches!(*form, "frames" | "wav") {
        return Err((1, "output"));
    }
    let reverse = match *order {
        "normal" => false,
        "reverse" => true,
        _ => return Err((1, "assignment")),
    };
    for (i, n) in pattern.split(',').enumerate() {
        if i == 32 {
            return Err((1, "pattern"));
        }
        if !n.parse::<usize>().is_ok_and(|v| (1..=256).contains(&v)) {
            return Err((1, "block"));
        }
    }
    let mut sum = vec![];
    std::thread::scope(|scope| {
        let joins: Vec<_> = (0..4)
            .map(|id| {
                let offset = if reverse { 3 - id } else { id };
                scope.spawn(move || scatter(s, s.tracks.iter().skip(offset).step_by(4)))
            })
            .collect();
        for join in joins {
            let part = join.join().unwrap();
            sum.resize(sum.len().max(part.len()), [0i64; 2]);
            for (dst, [left, right]) in sum.iter_mut().zip(part) {
                dst[0] += left;
                dst[1] += right;
            }
        }
    });
    Ok(if *form == "wav" {
        wave(&sum)
    } else {
        stereo(&sum)
    })
}

fn request(src: &str) -> Answer<String> {
    if src.len() > 65536 {
        return Err((0, "sheet-size"));
    }
    let s = parse(src)?;
    let cmd = src.lines().next().unwrap_or("");
    if matches!(cmd, "mono L" | "mono R") {
        if s.tracks.len() != 1 {
            return Err((1, "one-track"));
        }
        let sums = channel(&s, &s.tracks[0], usize::from(cmd == "mono R"));
        let mut clips = 0;
        let mut text = String::new();
        for &wide in &sums {
            let (pcm, clip) = scale(wide);
            clips += clip;
            text += &format!("{wide} {pcm}\n");
        }
        return Ok(text + &format!("frames {} clips {clips}\n", sums.len()));
    }
    if let Some(text) = cmd
        .strip_prefix("ring ")
        .or_else(|| cmd.strip_prefix("borrow "))
        .or_else(|| cmd.strip_prefix("audit "))
        .or_else(|| cmd.strip_prefix("workers "))
        .or_else(|| cmd.strip_prefix("reverse "))
    {
        if !text.parse::<usize>().is_ok_and(|n| (1..=256).contains(&n)) {
            return Err((1, "block"));
        }
        let prefix = if cmd.starts_with("audit ") {
            audit(&s, text.parse().unwrap())
        } else {
            String::new()
        };
        return Ok(prefix + &stereo(&mix(&s)));
    }
    if let Some(args) = cmd.strip_prefix("parallel ") {
        return parallel(&s, args);
    }
    if cmd == "export" {
        return Ok(wave(&mix(&s)));
    }
    if let Some(size) = cmd.strip_prefix("bench-ring ") {
        let n = size
            .parse::<usize>()
            .ok()
            .filter(|v| (1..=256).contains(v))
            .ok_or((1, "block"))?;
        return Ok(ring(&s, n));
    }
    if cmd == "mix" {
        return Ok(stereo(&mix(&s)));
    }
    if cmd == "stereo" {
        if s.tracks.len() != 1 {
            return Err((1, "one-track"));
        }
        return Ok(stereo(&mix(&s)));
    }
    if cmd != "inspect" {
        return Err((1, "command"));
    }
    let mut text = String::from("rate 8000\n");
    for (key, taps) in s.filters {
        text += &format!("filter {key} {taps:?}\n");
    }
    for t in s.tracks {
        text += &format!(
            "track {} {} {} {} {:?}\n",
            t.name, t.start, t.ids[0], t.ids[1], t.data
        );
        for (at, c, id) in t.changes {
            text += &format!("change {} {} {} {}\n", t.name, at, ["L", "R"][c], id);
        }
    }
    Ok(text + "end\n")
}

fn main() {
    let mut input = vec![];
    io::stdin().take(131073).read_to_end(&mut input).unwrap();
    if input.len() > 131072 {
        return println!("error 0 batch-size");
    }
    let Ok(batch) = std::str::from_utf8(&input) else {
        return println!("error 0 utf8");
    };
    for src in batch.split("\n---\n") {
        match request(src) {
            Ok(text) => print!("{text}"),
            Err((line, why)) => println!("error {line} {why}"),
        }
    }
}
