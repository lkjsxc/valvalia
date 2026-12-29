// Independent worker comparison. Scan private rule sets at every join,
// retaining the set of input IDs and emitting each rule only once.
use super::Heap;
use std::collections::{BTreeMap, BTreeSet};
use std::fmt::Write;

#[derive(Default)]
struct Worker {
    id: usize,
    rules: Vec<(usize, usize, usize, usize)>,
    inputs: BTreeSet<usize>,
    fired: BTreeSet<usize>,
    visits: usize,
}

impl Worker {
    fn step(&mut self, frontier: &BTreeSet<usize>) -> Vec<(usize, usize)> {
        self.inputs.extend(frontier);
        let mut batch = vec![];
        for &(rule, from, key, dst) in &self.rules {
            self.visits += usize::from(frontier.contains(&from));
            self.visits += usize::from(from != key && frontier.contains(&key));
            if self.inputs.contains(&from)
                && (key == 0 || self.inputs.contains(&key))
                && self.fired.insert(rule)
            {
                batch.push((rule, dst));
            }
        }
        batch
    }
}

fn team(h: &Heap, reverse: bool) -> Vec<Worker> {
    let mut workers: Vec<_> = (0..4)
        .map(|id| Worker {
            id,
            ..Worker::default()
        })
        .collect();
    for (&id, &(a, _, b, key, weak)) in &h.rules {
        if !weak {
            workers[id % 4].rules.push((id, a, key, b));
        }
    }
    if reverse {
        workers.reverse();
    }
    workers
}

fn step(workers: &mut [Worker], ids: &BTreeSet<usize>, parallel: bool) -> Vec<Vec<(usize, usize)>> {
    if !parallel {
        return workers.iter_mut().map(|w| w.step(ids)).collect();
    }
    std::thread::scope(|scope| {
        let handles: Vec<_> = workers
            .iter_mut()
            .map(|w| scope.spawn(move || w.step(ids)))
            .collect();
        handles.into_iter().map(|h| h.join().unwrap()).collect()
    })
}

fn shutdown(workers: &mut [Worker], out: &mut String) {
    workers.sort_by_key(|w| w.id);
    let (mut fired, mut pending, mut visits) = (0, 0, 0);
    for w in workers {
        let f = w.fired.len();
        let p = w.rules.len() - f;
        writeln!(out, "partition {} {f} {p} {}", w.id, w.visits).unwrap();
        fired += f;
        pending += p;
        visits += w.visits;
    }
    writeln!(out, "shutdown {fired} {pending} {visits}").unwrap();
}

fn baseline(h: &Heap) -> BTreeSet<usize> {
    let mut all: BTreeSet<_> = h.roots.values().copied().collect();
    loop {
        let n = all.len();
        for &(from, _, target, key, weak) in h.rules.values() {
            if !weak && all.contains(&from) && (key == 0 || all.contains(&key)) {
                all.insert(target);
            }
        }
        if all.len() == n {
            return all;
        }
    }
}

fn counts(out: &mut String, label: &str, c: [usize; 4]) {
    writeln!(out, "{label} {} {} {} {}", c[0], c[1], c[2], c[3]).unwrap();
}

fn report(h: &Heap, live: &BTreeMap<usize, (usize, usize)>, out: &mut String) {
    let mut classes = BTreeMap::new();
    let mut groups = BTreeMap::from([((0, ""), (0, 0)), ((1, ""), (0, 0))]);
    let mut total = [0; 4];
    for (&id, &(size, class)) in &h.objects {
        let offset = if let Some(&(depth, rule)) = live.get(&id) {
            writeln!(out, "live {id} {depth}").unwrap();
            let group = if rule == 0 {
                (0, "")
            } else {
                let (_, field, _, key, _) = h.rules[&rule];
                if key != 0 {
                    (1, "")
                } else {
                    (2, field)
                }
            };
            let g = groups.entry(group).or_default();
            g.0 += 1;
            g.1 += size;
            0
        } else {
            writeln!(out, "unreachable {id}").unwrap();
            2
        };
        let row = classes.entry(class).or_insert([0; 4]);
        row[offset] += 1;
        row[offset + 1] += size;
        total[offset] += 1;
        total[offset + 1] += size;
    }
    for (class, row) in classes {
        counts(out, &format!("class {class}"), row);
    }
    counts(out, "total", total);
    for ((kind, name), (count, bytes)) in groups {
        let label = match kind {
            0 => "root".to_string(),
            1 => "map".to_string(),
            _ => format!("field {name}"),
        };
        writeln!(out, "{label} {count} {bytes}").unwrap();
    }
    writeln!(out, "retained {} {}", total[0], total[1]).unwrap();
    let lost: Vec<_> = baseline(h)
        .into_iter()
        .filter(|k| !live.contains_key(k))
        .collect();
    let size: usize = lost.iter().map(|k| h.objects[k].0).sum();
    writeln!(out, "lost {} {size}", lost.len()).unwrap();
    for k in lost {
        writeln!(out, "freed {k}").unwrap();
    }
}

pub fn query(h: &Heap, query: &str) -> String {
    let mut words = query.split_whitespace().skip(1);
    let mapping = words.next().unwrap();
    let op = words.next().unwrap();
    let arg = words.next().unwrap();
    let limit = if op == "fault" {
        1
    } else {
        arg.parse().unwrap()
    };
    let omit: BTreeSet<_> = words.collect();
    if omit.iter().any(|k| !h.roots.contains_key(k)) {
        return "error unknown-root\n".into();
    }
    let mut roots = BTreeMap::new();
    for (&name, &id) in &h.roots {
        if !omit.contains(name) {
            roots.entry(id).or_insert(name);
        }
    }
    let mut workers = team(h, mapping == "reverse");
    let mut frontier: BTreeSet<_> = roots.keys().copied().collect();
    let mut live: BTreeMap<usize, (usize, usize)> = frontier.iter().map(|&k| (k, (0, 0))).collect();
    let mut out = format!("unfinished {limit}\n");
    let mut trace = String::from("step 0");
    for (id, name) in roots {
        write!(&mut trace, " {id}={name}").unwrap();
    }
    trace.push('\n');
    for depth in 1..=limit {
        let proposals = step(&mut workers, &frontier, mapping != "serial");
        if op == "fault" {
            // Rust's join API returned all four. Perturb the receipt list
            // before advancing, just as a failing transport could.
            let mut receipts: Vec<_> = workers.iter().map(|w| w.id).collect();
            if arg == "missing" {
                receipts.pop();
            } else {
                receipts.push(receipts[0]);
            }
            let ids: BTreeSet<_> = receipts.iter().collect();
            if ids.len() != receipts.len() {
                out = "error duplicate\n".into();
            } else if ids.len() != 4 {
                out = "error missing\n".into();
            }
            break;
        }
        let mut winners = BTreeMap::new();
        for (rule, target) in proposals.into_iter().flatten() {
            if !live.contains_key(&target) {
                let id = winners.entry(target).or_insert(rule);
                *id = rule.min(*id);
            }
        }
        frontier.clear();
        write!(&mut trace, "step {depth}").unwrap();
        for (target, rule) in winners {
            live.insert(target, (depth, rule));
            frontier.insert(target);
            write!(&mut trace, " {target}={rule}").unwrap();
        }
        trace.push('\n');
        if frontier.is_empty() {
            let visits: usize = workers.iter().map(|w| w.visits).sum();
            out = format!("complete {depth}\n{trace}cost {depth} {visits}\n");
            report(h, &live, &mut out);
            break;
        }
    }
    shutdown(&mut workers, &mut out);
    out
}
