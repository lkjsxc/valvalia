use super::*;

// Decode an entire chunk into a scratch pair. On error only earlier chunks
// participate. Recompute each available square in both directions.
fn chunk(fields: &mut Fields, p: &mut Pair, n: usize) -> Reply<()> {
    let mut part = [Vec::new(), Vec::new()];
    for _ in 0..n {
        for side in &mut part {
            for _ in 0..p.w {
                side.push(fields.get(0, 255, "sample")? as u8);
            }
        }
    }
    for (image, extra) in p.images.iter_mut().zip(part) {
        image.extend(extra);
    }
    Ok(())
}

pub fn read(fields: &mut Fields, p: &mut Pair, mode: usize) -> Reply<String> {
    let slots = if mode >= 9 {
        fields.get(1, 4, "slots")?
    } else {
        1
    };
    let (fault, which) = if mode >= 10 {
        (
            fields.get(0, 12, "fault")?,
            fields.get(0, 2 * p.h, "batch")?,
        )
    } else {
        (0, 0)
    };
    let site = fields.pos;
    let reverse = mode == 13 && fields.get(0, 1, "order")? == 1;
    let n = fields.get(0, 2 * p.h + 1, "chunks")?;
    let mut ranges = vec![];
    let mut rows = 0;
    for _ in 0..n {
        let size = fields.get(0, p.h, "chunk")?;
        rows += size;
        if rows > p.h {
            return Err((fields.pos, "rows"));
        }
        ranges.push((size, rows));
    }
    if fault != 0 {
        let &(size, end) = ranges.get(which).ok_or((site, "scenario"))?;
        let legal = (end - size..end).filter(|&y| y >= 2 * p.r).count();
        if fault == 1 && slots < 2
            || fault == 4 && legal < 2
            || [3, 7, 8, 10].contains(&fault) && legal == 0
        {
            return Err((site, "scenario"));
        }
    }
    let mut counts = [0; 5];
    let mut bins = vec![0; p.d + 1];
    let mut out = String::new();
    let mut released = 0;
    for (batch, (size, end)) in ranges.into_iter().enumerate() {
        if let Err((i, msg)) = chunk(fields, p, size) {
            writeln!(out, "incomplete {i} {msg}").unwrap();
            return Ok(out);
        }
        if batch == which && fault != 0 {
            let kind = [
                "", "range", "pair", "missing", "crossed", "round", "rows", "left", "right",
                "history", "cost", "slot", "totals",
            ][fault];
            let previous = end - size;
            writeln!(
                out,
                "retry {} {kind} {previous} {}",
                batch + 1,
                previous.saturating_sub(2 * p.r + 1)
            )
            .unwrap();
            writeln!(
                out,
                "counts {} {} {} {} {}\nhist {bins:?}",
                counts[0], counts[1], counts[2], counts[3], counts[4]
            )
            .unwrap();
        }
        while released < end && (released < p.r || released + p.r < end) {
            write!(out, "early {end} {released}").unwrap();
            for x in 0..p.w {
                let d = choose(&p.scores(0, x, released), p.margin).and_then(|d| {
                    match choose(&p.scores(1, x - d, released), p.margin) {
                        Ok(back) if back == d => Ok(d),
                        Ok(_) => Err('D'),
                        Err(_) => Err('R'),
                    }
                });
                match d {
                    Ok(n) => {
                        counts[4] += 1;
                        bins[n] += 1;
                    }
                    Err(c) => counts["BARD".find(c).unwrap()] += 1,
                }
                write!(out, " {}", decision(d)).unwrap();
            }
            out.push('\n');
            released += 1;
        }
    }
    if fields.pos < fields.values.len() {
        writeln!(out, "incomplete {} extra", fields.pos + 1).unwrap();
    } else if rows != p.h {
        writeln!(out, "incomplete {} rows", fields.pos + 1).unwrap();
    } else {
        let scores = if mode == 13 {
            slots::scan(p, slots, reverse)
        } else {
            p.scan()
        };
        let mut summary = String::new();
        p.mutual(&scores, &mut summary);
        out.push_str("complete\n");
        out.push_str(&summary[summary.find("counts").unwrap()..]);
        p.report(&scores, &mut out);
    }
    Ok(out)
}
