// Rust keeps unpacked tiles per partition. The owner compares both complete
// results with a serial recomputation before updating its accepted state.
use super::{canonical, hex, index, playback, schedule, write_file, Answer, Pixels, Reader};

#[derive(Clone, Copy, PartialEq)]
struct Stamp {
    document: usize,
    edit: usize,
    request: usize,
    t: usize,
    slot: usize,
    start: usize,
    end: usize,
}

#[derive(PartialEq)]
struct Proposal {
    stamp: Stamp,
    saved: Vec<Pixels>,
    encoded: Vec<(Pixels, usize)>,
    changes: Vec<(usize, usize, Pixels, usize)>,
}

fn propose(stamp: Stamp, prev: &[Pixels], raw: &[Pixels], s: usize, w: usize) -> Proposal {
    let saved = raw[stamp.start..stamp.end].to_vec();
    let encoded: Vec<_> = saved.iter().map(|tile| canonical(tile, s)).collect();
    let mut changes = vec![];
    for (i, (bytes, f)) in encoded.iter().enumerate() {
        let j = stamp.start + i;
        if prev.get(i) != Some(&saved[i]) {
            changes.push((j / w, j % w, bytes.clone(), *f));
        }
    }
    Proposal {
        stamp,
        saved,
        encoded,
        changes,
    }
}

fn pair(
    a: Stamp,
    b: Stamp,
    prior: &[Vec<Pixels>; 2],
    raw: &[Pixels],
    s: usize,
    w: usize,
    scoped: bool,
) -> [Proposal; 2] {
    let x = || propose(a, &prior[0], raw, s, w);
    let y = || propose(b, &prior[1], raw, s, w);
    if !scoped {
        return [x(), y()];
    }
    std::thread::scope(|scope| {
        let handle = scope.spawn(x);
        let local = y();
        [handle.join().unwrap(), local]
    })
}

fn check(sent: &[Proposal; 2], expected: &[Proposal; 2]) -> Answer<()> {
    if sent[0].stamp.slot == sent[1].stamp.slot {
        return Err(format!("duplicate {}", sent[0].stamp.slot));
    }
    for p in sent {
        let slot = p.stamp.slot;
        let good = &expected[slot];
        let a = good.stamp;
        let b = p.stamp;
        let err = if a.document != b.document {
            "document"
        } else if a.edit != b.edit {
            "revision"
        } else if a.request != b.request {
            "request"
        } else if a.t != b.t {
            "frame"
        } else if a != b {
            "partition"
        } else if good.saved != p.saved {
            "state"
        } else if p.changes.len() < good.changes.len() {
            "missing"
        } else if p.encoded != good.encoded {
            "retained"
        } else if p
            .changes
            .iter()
            .zip(&good.changes)
            .any(|(x, y)| x.0 != y.0 || x.1 != y.1)
        {
            "position"
        } else if p.changes != good.changes {
            "content"
        } else {
            continue;
        };
        return Err(format!("{err} {slot}"));
    }
    Ok(())
}

fn damage(name: &str, p: &mut Proposal, old: &mut Option<Proposal>) {
    match name {
        "old" => *p = old.take().unwrap(),
        "document" => p.stamp.document += 1,
        "request" => p.stamp.request -= 1,
        "frame" => p.stamp.t += 1,
        "partition" => p.stamp.end += 1,
        "duplicate" => p.stamp.slot = 1,
        "state" => p.saved.push(vec![]),
        "retained" => p.encoded[0].1 ^= 1,
        "missing" => {
            p.changes.pop();
        }
        "content" => p.changes[0].3 ^= 1,
        "position" => p.changes[0].0 += 1,
        _ => unreachable!(),
    }
}

pub(super) fn run(
    r: &mut Reader,
    mut frames: Vec<Vec<Pixels>>,
    s: usize,
    w: usize,
    h: usize,
    k: usize,
    scoped: bool,
) -> Answer<String> {
    let split = r.small(h)? * w;
    let reverse = r.small(1)? != 0;
    let fault = r.next()?;
    let when = r.small(frames.len() - 1)?;
    let mut saved = [vec![], vec![]];
    let mut log = String::from("batch");
    let mut notices = String::new();
    let mut req = 0;
    let mut edit = 0;
    let mut old = None;
    let stamps = |t, edit, request| {
        let top = Stamp {
            document: 1,
            edit,
            request,
            t,
            slot: 0,
            start: 0,
            end: split,
        };
        (
            top,
            Stamp {
                slot: 1,
                start: split,
                end: w * h,
                ..top
            },
        )
    };
    if fault == "old" {
        req += 1;
        let (a, b) = stamps(0, 0, req);
        let [first, _] = pair(a, b, &saved, &frames[0], s, w, scoped);
        old = Some(first);
        let t = r.small(frames.len() - 1)?;
        let x0 = r.small(w * s - 1)?;
        let y0 = r.small(h * s - 1)?;
        let dx = r.num(w * s - x0)?;
        let dy = r.num(h * s - y0)?;
        for y in y0..y0 + dy {
            for (x, p) in (x0..).zip(r.row(dx)?) {
                frames[t][y / s * w + x / s][y % s * s + x % s] = p;
            }
        }
        edit += 1;
    }
    for (t, frame) in frames.iter().enumerate() {
        let mut reject = t == when && fault != "ok";
        loop {
            req += 1;
            let (a, b) = stamps(t, edit, req);
            let reference = pair(a, b, &saved, frame, s, w, false);
            let mut replies = pair(a, b, &saved, frame, s, w, scoped);
            if reject {
                damage(fault, &mut replies[0], &mut old);
            }
            if reverse {
                replies.reverse();
            }
            let result = check(&replies, &reference);
            if reject {
                notices = format!(" reject {} request {req}", result.unwrap_err());
                reject = false;
                continue;
            }
            result?;
            replies.sort_by_key(|p| p.stamp.slot);
            let count: usize = replies.iter().map(|p| p.changes.len()).sum();
            log += &format!(" frame {t} {count}");
            for reply in replies {
                for (y, x, key, f) in reply.changes {
                    log += &format!(" {y} {x} {} {f}", hex(&key));
                }
                saved[reply.stamp.slot] = reply.saved;
            }
            break;
        }
    }
    let b = index(&frames, s, k)?;
    let file = write_file(s, w, h, k, &b, &schedule(&b, k, true));
    let pixels = playback(
        &mut Reader {
            tokens: file.split_whitespace(),
            at: 0,
        },
        None,
    )?;
    Ok(format!("jobs {req} {edit}{notices} {log} {file} {pixels}"))
}
