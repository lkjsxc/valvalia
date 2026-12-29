// Independent, executable comparison. Keep the wire format identical.
mod audit;
mod groups;
mod locks;
mod probes;
mod scoped;
mod speed;
use std::fmt::Write;
use std::io::{self, Read};

#[derive(Clone, Copy)]
struct Command<'a> {
    verb: &'a str,
    id: usize,
    name: &'a str,
    mode: &'a str,
}

fn parse(line: &str) -> Result<Command<'_>, &'static str> {
    if line.len() > 128 {
        return Err("line");
    }
    let fields: Vec<_> = line.split_ascii_whitespace().collect();
    let (verb, raw, name, mode) = match fields.as_slice() {
        ["resolve"] => ("resolve", "0", "", ""),
        [v @ ("begin" | "finish" | "cancel"), who] => (*v, *who, "", ""),
        ["request", who, key, m] => ("request", *who, *key, *m),
        _ => return Err("syntax"),
    };
    let id = raw.parse().map_err(|_| "id")?;
    if verb != "resolve" && (!(1..=999999).contains(&id) || raw.starts_with('+')) {
        return Err("id");
    }
    if verb == "request" {
        if name.len() > 20 || !name.chars().all(|c| c.is_ascii_alphabetic()) {
            return Err("name");
        }
        if !matches!(mode, "R" | "W") {
            return Err("mode");
        }
    }
    Ok(Command {
        verb,
        id,
        name,
        mode,
    })
}

fn start(ids: &mut Vec<usize>, id: usize) -> Result<String, &'static str> {
    if ids.contains(&id) {
        return Err("repeat");
    }
    if ids.len() == 24 {
        return Err("transactions");
    }
    ids.push(id);
    Ok(format!("begin {id} {}", ids.len()))
}

fn record(c: Command, ids: &mut Vec<usize>) -> Result<String, &'static str> {
    let Command {
        verb,
        id,
        name,
        mode,
    } = c;
    Ok(match verb {
        "begin" => return start(ids, id),
        "request" => format!("request {id} {name} {} {mode}", name.to_ascii_lowercase()),
        "resolve" => verb.to_owned(),
        _ => format!("{verb} {id}"),
    })
}

fn run(run_id: usize, block: &str, out: &mut String, captured: &mut bool) {
    let mut lines = block.lines();
    let mut model = locks::Model::default();
    let Some((header, mut workers)) = scoped::Workers::parse(run_id, lines.next().unwrap_or(""))
    else {
        out.push_str("error header\n");
        return;
    };
    let capture = probes::line(header, "capture");
    let probe = probes::line(header, "probe");
    let audit = audit::audit(header);
    let mut history = audit::History::default();
    if audit.is_none()
        && capture.is_none()
        && probe.is_none()
        && !matches!(
            header,
            "trace" | "replay" | "verify" | "slots 1" | "slots 2" | "slots 3" | "slots 4"
        )
    {
        out.push_str("error header\n");
        return;
    }
    let mut prior = vec![];
    let mut ids = Vec::new();
    for (at, line) in (1..).zip(lines) {
        if at > 96 {
            out.push_str("97 error commands\n");
            break;
        }
        let old = if probe == Some(at) {
            Some(model.clone())
        } else {
            None
        };
        let r = parse(line).and_then(|c| match header {
            "trace" => record(c, &mut ids),
            _ if probe == Some(at) && !*captured => {
                model.check(c)?;
                Err("prior")
            }
            _ => workers.apply(&mut model, c, at),
        });
        if r.is_ok() {
            if capture == Some(at) {
                *captured = true;
            }
            if let Some(old) = old {
                writeln!(out, "{}", probes::evidence(&old, &model, &prior)).unwrap();
            }
        }
        writeln!(out, "{at} {}", r.unwrap_or_else(|e| format!("error {e}"))).unwrap();
        if header != "trace" {
            model.report(&mut prior, out);
        }
        if let Some((id, target)) = audit {
            history.watch(&model, id, target, at, out);
        }
        if header == "verify" {
            let mut ids = model.live.clone();
            ids.sort();
            out.push_str("incoming");
            let edges = model.edges();
            for id in ids {
                let count = edges.iter().filter(|e| e.dst.id == id).count();
                write!(out, " {id}={count}").unwrap();
            }
            out.push('\n');
        }
        if out.len() > 8388608 {
            break;
        }
    }
    if let Some((id, target)) = audit {
        history.finish(id, target, out);
    }
}

fn main() {
    let mut bytes = Vec::new();
    io::stdin().take(262145).read_to_end(&mut bytes).unwrap();
    if bytes.len() > 262144 {
        return println!("input limit");
    }
    let Ok(text) = String::from_utf8(bytes) else {
        return println!("input encoding");
    };
    if std::env::args().nth(1).as_deref() == Some("--profile") {
        return speed::run(&text);
    }
    let mut out = String::new();
    let mut captured = false;
    for (run_id, block) in (1..).zip(text.split("\n--\n")) {
        run(run_id, block, &mut out, &mut captured);
        out.push_str("--\n");
        if out.len() > 8388608 {
            return println!("output limit");
        }
    }
    print!("{out}");
}
