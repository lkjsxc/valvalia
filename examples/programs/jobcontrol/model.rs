mod scoped;
mod witness;
use std::io::{self, Read};

impl Job {
    fn summary(&self) -> (&'static str, usize, usize) {
        let running = self.pipeline.iter().filter(|(_, s)| s == "R").count();
        let live = self
            .pipeline
            .iter()
            .filter(|(_, s)| s == "S" || s == "R")
            .count();
        (
            if running > 0 {
                "running"
            } else if live > 0 {
                "stopped"
            } else {
                "done"
            },
            running,
            live,
        )
    }
}
struct Job {
    name: String,
    changed: usize,
    j: u32,
    serial: u32,
    pipeline: Vec<(u32, String)>,
}
fn decode(
    tty: &mut (u32, usize),
    at: usize,
    line: &str,
    jobs: &mut Vec<Job>,
    serial: &mut u32,
) -> Result<String, String> {
    if line.len() > 256 {
        return Err("1 length".into());
    }
    if !line.bytes().all(|b| (32..=126).contains(&b)) {
        return Err("1 ascii".into());
    }
    let w: Vec<_> = line.split_whitespace().collect();
    let n = |i: usize, min, max| -> Result<u32, String> {
        let mut x = 0;
        for b in w[i].bytes() {
            if !b.is_ascii_digit() {
                return Err(format!("{} number", i + 1));
            }
            x = x * 10 + u32::from(b - b'0');
            if x > max {
                return Err(format!("{} range", i + 1));
            }
        }
        if x < min {
            return Err(format!("{} range", i + 1));
        }
        Ok(x)
    };
    let (op, len) = match w.first().copied() {
        Some("launch") => {
            if !(5..=36).contains(&w.len()) {
                return Err("5 members".into());
            }
            let j = n(1, 1, 999)?;
            if w[2].len() > 24
                || !w[2]
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b == b'-' || b == b'_')
            {
                return Err("3 name".into());
            }
            if !matches!(w[3], "fg" | "bg") {
                return Err("4 mode".into());
            }
            let mut ids = Vec::new();
            for i in 4..w.len() {
                let p = n(i, 1, 999)?;
                if ids.contains(&p) {
                    return Err(format!("{} duplicate", i + 1));
                }
                ids.push(p);
            }
            if jobs.iter().any(|job| job.j == j) {
                return Ok("busy".into());
            }
            if jobs.len() == 2 {
                return Ok("full".into());
            }
            if *serial == 64 {
                return Ok("serial".into());
            }
            if w[3] == "fg" && tty.0 != 0 {
                return Ok("occupied".into());
            }
            *serial += 1;
            if w[3] == "fg" {
                *tty = (*serial, at);
            }
            jobs.push(Job {
                name: w[2].to_owned(),
                changed: at,
                j,
                serial: *serial,
                pipeline: ids.iter().map(|&id| (id, "R".into())).collect(),
            });
            let mut names: Vec<_> = jobs.iter().map(|job| job.name.as_str()).collect();
            names.sort();
            let first = if names.len() == 2 {
                format!(" first={}", names[0])
            } else {
                String::new()
            };
            return Ok(format!(
                "launch {j}@{serial} {} {} {ids:?}{first}",
                w[2], w[3]
            ));
        }
        Some("stop") => (2, 4),
        Some("continue") => (3, 4),
        Some("exit") => (4, 5),
        Some("interrupt" | "why-interrupt") => (5, 1),
        Some("fg") => (6, 3),
        Some("bg") => (7, 3),
        Some("wait" | "why-wait") => (8, 3),
        _ => return Err("1 command".into()),
    };
    if w.len() != len {
        return Err("1 arity".into());
    }
    let j = if len > 1 { n(1, 1, 999)? } else { 0 };
    let s = if len > 1 { n(2, 1, 64)? } else { 0 };
    let p = if len >= 4 { n(3, 1, 999)? } else { 0 };
    let x = if len == 5 { n(4, 0, 255)? } else { 0 };
    if op == 5 {
        let delivery: Vec<u32> = jobs
            .iter()
            .filter(|job| job.serial == tty.0)
            .flat_map(|job| &job.pipeline)
            .filter(|(_, s)| s == "R" || s == "S")
            .map(|(p, _)| *p)
            .collect();
        return Ok(format!("deliver {delivery:?}"));
    }
    if op == 8 {
        let Some(i) = jobs.iter().position(|job| job.j == j) else {
            return Ok("unknown".into());
        };
        if jobs[i].serial != s {
            return Ok("stale".into());
        }
        if jobs[i].summary().0 != "done" {
            return Ok("pending".into());
        }
        let job = jobs.remove(i);
        return Ok(format!(
            "wait {j}@{s} {} closed={}",
            job.pipeline.last().unwrap().1,
            job.name
        ));
    } else {
        let Some(job) = jobs.iter_mut().find(|job| job.j == j) else {
            return Ok("unknown".into());
        };
        if job.serial != s {
            return Ok("stale".into());
        }
        let old = job.summary().0;
        if op == 6 || op == 7 {
            if old == "done" {
                return Ok("finished".into());
            }
            if op == 6 && tty.0 != 0 {
                return Ok("occupied".into());
            }
            if op == 7 && old != "stopped" {
                return Ok("active".into());
            }
            let mut resumed = Vec::new();
            for (id, v) in &mut job.pipeline {
                if v == "S" {
                    resumed.push(*id);
                    *v = "R".into();
                }
            }
            if op == 6 {
                *tty = (s, at);
            }
            if job.summary().0 != old {
                job.changed = at;
            }
            return Ok(format!("resume {op} {resumed:?}"));
        }
        let Some((_, state)) = job.pipeline.iter_mut().find(|(id, _)| *id == p) else {
            return Ok("member".into());
        };
        *state = match (op, state.as_str()) {
            (2, "R") => "S".into(),
            (3, "S") => "R".into(),
            (4, "R" | "S") => x.to_string(),
            _ => return Ok("transition".into()),
        };
        if job.summary().0 != old {
            job.changed = at;
        }
        if job.serial == tty.0 && job.summary().0 != "running" {
            *tty = (0, at);
        }
        return Ok(format!("report {op} {j}@{s} {p}"));
    }
}

fn main() {
    let mut text = String::new();
    io::stdin().read_to_string(&mut text).unwrap();
    let all: Vec<_> = text.lines().collect();
    let mut start = 0;
    while start < all.len() {
        let end = all[start..]
            .iter()
            .position(|s| *s == ".")
            .map_or(all.len(), |n| n + start);
        let mut lines = &all[start..end];
        start = end + 1;
        let mode = lines.first().and_then(|s| scoped::Plan::from_header(s));
        if mode.is_some() {
            lines = &lines[1..];
        }
        let mut checker = scoped::Checker::default();
        let mut history = witness::History::default();
        let mut tty = (0, 0);
        let mut serial = 0;
        let mut jobs = Vec::new();
        for (i, &line) in lines.iter().enumerate() {
            checker.prepare(mode, &jobs, lines, i);
            let explanation = history.why(line, &jobs, tty, i + 1);
            let mut result = decode(&mut tty, i + 1, line, &mut jobs, &mut serial)
                .unwrap_or_else(|e| format!("error {e}"));
            if !result.starts_with("error ") {
                result.push_str(&explanation);
            }
            checker.verify(i, &result, &jobs);
            history.observe(&jobs, tty.0, i + 1);
            print!("{} {result} tty={}:{}", i + 1, tty.0, tty.1);
            for job in &jobs {
                print!(" | {}@{}", job.j, job.serial);
                let (kind, r, l) = job.summary();
                print!(" {kind}:{} {r}/{l}", job.changed);
                for (id, state) in &job.pipeline {
                    print!(" {id}:{state}");
                }
            }
            println!();
        }
        print!("unwaited");
        for job in jobs {
            print!(" {}@{}={}", job.j, job.serial, job.name);
        }
        println!("\n.");
    }
}
