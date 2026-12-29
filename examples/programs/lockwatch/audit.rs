use crate::groups::groups;
use crate::locks::{ticket, Model, Request};
use std::fmt::Write;

#[derive(Default)]
pub struct History {
    last: Vec<(String, Request, bool)>,
    replay: Option<String>,
}

impl History {
    pub fn watch(&mut self, model: &Model, id: usize, target: usize, at: usize, out: &mut String) {
        let start = out.len();
        let mut current = vec![];
        for row in model.rows.values() {
            let Some(i) = row.q.iter().position(|r| r.id == id) else {
                continue;
            };
            let r = row.q[i];
            let held = row.prefix();
            let name = &row.label;
            let role = if i < held { "holds" } else { "waits" };
            current.push((name.clone(), r, i < held));
            writeln!(
                out,
                "watch {at} {role} {name} {} place {}",
                ticket(&r),
                i + 1
            )
            .unwrap();
            if i >= held && r.mode == 'R' && row.q[0].mode == 'R' {
                let writer = row.q[held..i].iter().find(|r| r.mode == 'W').unwrap();
                write!(
                    out,
                    "behind {at} {name} {} writer {} needs",
                    ticket(&r),
                    ticket(writer)
                )
                .unwrap();
                for h in &row.q[..held] {
                    write!(out, " {}", ticket(h)).unwrap();
                }
                out.push('\n');
            }
        }
        for (name, r, held) in &self.last {
            if !current.iter().any(|(_, s, _)| s.at == r.at) {
                let role = if *held { "release" } else { "withdraw" };
                writeln!(out, "watch {at} {role} {name} {}", ticket(r)).unwrap();
            }
        }
        self.last = current;
        let edges = model.edges();
        for group in groups(&edges) {
            if let Some(i) = group.iter().position(|&v| v == id) {
                let root = group[0];
                let path = crate::groups::cycle(&edges, root);
                let step = path.iter().position(|&v| v == id).map_or(0, |n| n + 1);
                writeln!(
                    out,
                    "member {at} {id} root {root} rank {} step {step}",
                    i + 1
                )
                .unwrap();
            }
        }
        if target == at {
            self.replay = Some(out[start..].to_string());
        }
    }

    pub fn finish(self, id: usize, target: usize, out: &mut String) {
        if let Some(text) = self.replay {
            writeln!(out, "replay {id} {target}").unwrap();
            out.push_str(&text);
        } else {
            out.push_str("error audit line\n");
        }
    }
}

pub fn audit(header: &str) -> Option<(usize, usize)> {
    let raw = header.strip_prefix("audit ")?;
    let (id, line) = raw.split_once(' ')?;
    if ![id, line]
        .iter()
        .all(|s| s.bytes().all(|b| b.is_ascii_digit()))
    {
        return None;
    }
    let pair = (id.parse().ok()?, line.parse().ok()?);
    match pair {
        (1..=999999, 1..=96) => Some(pair),
        _ => None,
    }
}
