use crate::{
    groups,
    locks::{Edge, Model},
    parse,
};
use std::collections::{BTreeMap, HashMap};
use std::fmt::Write;
use std::time::Instant;

#[derive(Default)]
struct Cache {
    lists: BTreeMap<String, Vec<Edge<'static>>>,
    incoming: HashMap<usize, usize>,
    inspected: usize,
    changes: usize,
    copied: usize,
}

impl Cache {
    fn refresh(&mut self, m: &Model, changed: &[String], strategy: &str) {
        let full = strategy == "rebuild";
        if full {
            self.changes += self.lists.values().map(Vec::len).sum::<usize>();
            self.lists.clear();
            self.incoming.clear();
        }
        for id in &m.live {
            self.incoming.entry(*id).or_default();
        }
        for (key, original) in &m.rows {
            if !full && !changed.contains(key) {
                continue;
            }
            let row = original.clone();
            let held = row.prefix();
            self.copied += row.q.len();
            let mut next = vec![];
            for (i, &src) in row.q.iter().enumerate().skip(held) {
                self.inspected += i + 1;
                for (j, &dst) in row.q[..i].iter().enumerate() {
                    if src.mode == 'W' || dst.mode == 'W' {
                        next.push(Edge {
                            label: "",
                            src,
                            dst,
                            holder: j < held,
                        });
                    }
                }
            }
            let old = self.lists.entry(key.clone()).or_default();
            let common = if strategy == "prefix" {
                old.iter().zip(&next).take_while(|(a, b)| a == b).count()
            } else {
                0
            };
            for e in &old[common..] {
                *self.incoming.get_mut(&e.dst.id).unwrap() -= 1;
            }
            for e in &next[common..] {
                *self.incoming.get_mut(&e.dst.id).unwrap() += 1;
            }
            self.changes += next.len() + old.len() - 2 * common;
            *old = next;
        }
        self.incoming.retain(|k, _| m.live.contains(k));
    }
}

fn profile(block: &str, strategy: &str, out: &mut String) {
    let mut lines = block.lines();
    writeln!(out, "case {} {strategy}", lines.next().unwrap()).unwrap();
    let (mut update_ns, mut search_ns) = (0, 0);
    let mut m = Model::default();
    let mut cache = Cache::default();
    for (at, line) in (1..).zip(lines) {
        let c = parse(line).unwrap();
        let touched: Vec<_> = match c.verb {
            "request" => vec![c.name.to_ascii_lowercase()],
            "cancel" | "finish" => m
                .rows
                .iter()
                .filter(|(_, row)| row.q.iter().any(|r| r.id == c.id))
                .map(|(k, _)| k.clone())
                .collect(),
            "begin" => vec![],
            _ => panic!("unknown benchmark command"),
        };
        let decision = m.apply(c, at).unwrap();
        let before = Instant::now();
        cache.refresh(&m, &touched, strategy);
        let ready = Instant::now();
        let edges: Vec<_> = cache.lists.values().flatten().cloned().collect();
        let found: Vec<_> = groups::groups(&edges)
            .into_iter()
            .map(|group| {
                let path = groups::cycle(&edges, group[0]);
                (group, path)
            })
            .collect();
        search_ns += ready.elapsed().as_nanos();
        update_ns += (ready - before).as_nanos();
        out.push_str(&decision);
        for e in &edges {
            let ch = if e.holder { 'H' } else { 'Q' };
            write!(out, " {}{ch}{}", e.src.at, e.dst.at).unwrap();
        }
        out.push_str(" in");
        for id in &m.live {
            write!(out, " {}", cache.incoming[id]).unwrap();
        }
        for (members, path) in found {
            out.push_str(" group");
            for id in members {
                write!(out, " {id}").unwrap();
            }
            out.push_str(" cycle");
            for id in path {
                write!(out, " {id}").unwrap();
            }
        }
        out.push('\n');
    }
    writeln!(
        out,
        "work {} {} {}",
        cache.inspected, cache.changes, cache.copied
    )
    .unwrap();
    writeln!(out, "ns {update_ns} {search_ns}").unwrap();
}

pub fn run(text: &str) {
    let mut out = String::new();
    for block in text.split("\n--\n") {
        for strategy in ["rebuild", "replace", "prefix"] {
            profile(block, strategy, &mut out);
        }
    }
    print!("{out}");
}
