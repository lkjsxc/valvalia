use crate::{start, Command};
use std::collections::BTreeMap;

#[derive(Clone, Copy, PartialEq, Eq)]
pub struct Request {
    pub id: usize,
    pub mode: char,
    pub at: usize,
}

#[derive(Clone, PartialEq)]
pub struct Row {
    pub label: String,
    pub q: Vec<Request>,
}

impl Row {
    pub fn prefix(&self) -> usize {
        match self.q.first() {
            None => 0,
            Some(r) if r.mode == 'W' => 1,
            _ => self.q.iter().take_while(|r| r.mode == 'R').count(),
        }
    }
}

#[derive(Default, Clone)]
pub struct Model {
    pub order: Vec<usize>,
    pub live: Vec<usize>,
    pub rows: BTreeMap<String, Row>,
}

impl Model {
    pub fn check(&self, c: Command) -> Result<(), &'static str> {
        self.clone().apply(c, 1).map(|_| ())
    }

    pub fn apply(&mut self, c: Command, at: usize) -> Result<String, &'static str> {
        let id = c.id;
        match c.verb {
            "resolve" => {
                let groups = crate::groups::groups(&self.edges());
                let victim = self
                    .order
                    .iter()
                    .rev()
                    .find(|id| groups.iter().any(|g| g.contains(id)))
                    .copied();
                if let Some(id) = victim {
                    self.apply(
                        Command {
                            verb: "cancel",
                            id,
                            ..c
                        },
                        at,
                    )?;
                    return Ok(format!("victim {id}"));
                }
                return Ok("none".into());
            }
            "begin" => {
                let line = start(&mut self.order, id)?;
                self.live.push(id);
                return Ok(line);
            }
            _ => {}
        }
        if !self.live.contains(&id) {
            return Err("inactive");
        }
        if c.verb != "cancel"
            && self
                .rows
                .values()
                .any(|row| row.q[row.prefix()..].iter().any(|r| r.id == id))
        {
            return Err("waiting");
        }
        if c.verb == "request" {
            let key = c.name.to_ascii_lowercase();
            if let Some(row) = self.rows.get(&key) {
                if row.q.iter().any(|r| r.id == id) {
                    return Err("held");
                }
                if row.q.len() == 16 {
                    return Err("queue");
                }
            } else if self.rows.len() == 32 {
                return Err("resources");
            }
            let row = self.rows.entry(key).or_insert_with(|| Row {
                label: c.name.into(),
                q: vec![],
            });
            row.q.push(Request {
                id,
                mode: c.mode.chars().next().unwrap(),
                at,
            });
            let state = if row.prefix() == row.q.len() {
                "hold"
            } else {
                "wait"
            };
            return Ok(format!("{state} {id} {}", row.label));
        }
        self.live.retain(|x| *x != id);
        for row in self.rows.values_mut() {
            row.q.retain(|r| r.id != id);
        }
        Ok(format!("{} {id}", c.verb))
    }
}

pub fn ticket(r: &Request) -> String {
    format!("{}{}@{}", r.id, r.mode, r.at)
}

impl Model {
    pub fn report(&self, prior: &mut Vec<usize>, out: &mut String) {
        use std::fmt::Write;
        let mut next = vec![];
        for row in self.rows.values() {
            for r in &row.q[..row.prefix()] {
                if !prior.contains(&r.at) {
                    writeln!(out, "grant {} {}", row.label, ticket(r)).unwrap();
                }
                next.push(r.at);
            }
        }
        *prior = next;
        for row in self.rows.values().filter(|row| !row.q.is_empty()) {
            write!(out, "queue {}", row.label).unwrap();
            for (i, r) in row.q.iter().enumerate() {
                let status = if i < row.prefix() { '+' } else { '-' };
                write!(out, " {status}{}", ticket(r)).unwrap();
            }
            out.push('\n');
        }
        let edges = self.edges();
        for e in &edges {
            writeln!(out, "edge {}", e.evidence()).unwrap();
        }
        crate::groups::report(&edges, out);
    }
}

#[derive(Clone, PartialEq, Eq)]
pub struct Edge<'a> {
    pub label: &'a str,
    pub src: Request,
    pub dst: Request,
    pub holder: bool,
}

impl Edge<'_> {
    pub fn evidence(&self) -> String {
        let state = if self.holder { "holder" } else { "waiter" };
        format!(
            "{} {} {state} {}",
            self.label,
            ticket(&self.src),
            ticket(&self.dst)
        )
    }
}

impl Model {
    pub fn edges(&self) -> Vec<Edge<'_>> {
        let mut result = vec![];
        for row in self.rows.values() {
            let first = row.prefix();
            for (i, r) in row.q.iter().enumerate().skip(first) {
                for (j, earlier) in row.q[..i].iter().enumerate() {
                    if r.mode == 'W' || earlier.mode == 'W' {
                        result.push(Edge {
                            label: &row.label,
                            src: *r,
                            dst: *earlier,
                            holder: j < first,
                        });
                    }
                }
            }
        }
        result
    }
}
