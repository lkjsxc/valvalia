// Standalone comparison, with no shared code or data structures.
use std::fmt::Write;
use std::io::{self, Read};

struct Graph<'a> {
    names: Vec<&'a str>,
    parents: Vec<Vec<usize>>,
}

impl<'a> Graph<'a> {
    fn find(&self, name: &str) -> Option<usize> {
        self.names.iter().position(|&s| s == name)
    }

    fn parse(text: &'a str) -> Result<Self, (usize, &'static str)> {
        let mut g = Graph {
            names: vec![],
            parents: vec![],
        };
        for (i, word) in text.split_ascii_whitespace().enumerate() {
            if i >= 32 {
                return Err((i, "size"));
            }
            let (name, list) = match word.split_once(':') {
                Some((n, s)) => (n, Some(s)),
                None => (word, None),
            };
            if name.is_empty()
                || name.len() > 24
                || !name
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b"._-".contains(&b))
            {
                return Err((i, "name"));
            }
            if g.find(name).is_some() {
                return Err((i, "duplicate"));
            }
            let mut parents = vec![];
            if let Some(s) = list {
                if s.contains(':') || s.is_empty() {
                    return Err((i, "syntax"));
                }
                for p in s.split(',') {
                    if parents.len() == 12 {
                        return Err((i, "fan-in"));
                    }
                    let x = g.find(p).ok_or((i, "parent"))?;
                    if parents.contains(&x) {
                        return Err((i, "repeated"));
                    }
                    parents.push(x);
                }
            } else if i != 0 {
                return Err((i, "root"));
            }
            g.names.push(name);
            g.parents.push(parents);
        }
        let n = g.names.len();
        if n < 2 {
            return Err((n, "short"));
        }
        for i in 0..n - 1 {
            if !g.parents.iter().any(|p| p.contains(&i)) {
                return Err((i, "sink"));
            }
        }
        Ok(g)
    }
    fn graph(&self) -> String {
        let mut s = String::from("graph");
        for (i, name) in self.names.iter().enumerate() {
            write!(s, " {i}={name}(").unwrap();
            for p in &self.parents[i] {
                write!(s, "{p} ").unwrap();
            }
            s.push(')');
        }
        s
    }
}

fn request(line: &str) -> String {
    if line.len() > 16384 {
        return "error 0 length".into();
    }
    let Some((text, script)) = line.split_once('|') else {
        return "error 0 separator".into();
    };
    let g = match Graph::parse(text) {
        Ok(g) => g,
        Err((i, why)) => return format!("error {i} {why}"),
    };
    let mut out = String::new();
    let mut accepted = Cache::new();
    let mut order = "serial";
    let mut slots = 0;
    let mut held = None;
    let mut desk = Desk::default();
    let mut e = Evidence::start(&g, 1);
    for (i, command) in script.split(';').enumerate() {
        if i == 96 {
            return "error 97 commands".into();
        }
        if i > 0 {
            out.push_str(" / ");
        }
        out.push_str(&match command
            .split_ascii_whitespace()
            .collect::<Vec<_>>()
            .as_slice()
        {
            ["graph"] => g.graph(),
            ["causes"] => g.explain(&e.live),
            ["why", name] => e.why(&g, name),
            ["compare", a, b] => e.compare(&g, &desk, a, b),
            ["outlook", b @ ("1" | "2")] => desk.outlook(&g, &e, b.parse().unwrap()),
            ["rank"] => e.ranked(&g),

            ["mode", w, o] => match layout(w, "2") {
                None => "reject layout".into(),
                Some((n, _)) if matches!(*o, "first" | "last" | "serial") => {
                    slots = n;
                    order = *o;
                    "ready".into()
                }
                _ => "reject order".into(),
            },
            ["hold", w, b] => match layout(w, b) {
                None => "reject layout".into(),
                Some(_) if held.is_some() => "reject occupied".into(),
                Some((n, budget)) => {
                    held = Some(accepted.prepare(&g, &e, n, budget, order));
                    format!("held {}.{}", e.run, e.log.len())
                }
            },
            ["deliver", fault] => match *fault {
                "slot" | "version" | "duplicate" | "missing" | "count" | "visits" | "size"
                | "group" | "ok" => match held.take() {
                    None => "reject empty".into(),
                    Some(batch) if batch.tag != (e.run, e.log.len()) => "reject stale".into(),
                    Some(batch) => match *fault {
                        "slot" | "version" | "missing" | "duplicate" => "reject identity".into(),
                        "ok" => accepted.install(&g, &e, &desk, batch),
                        _ => "reject contents".into(),
                    },
                },
                _ => "reject fault".into(),
            },
            ["cost"] => accepted.stats.clone(),
            ["audit"] => accepted.saved.clone(),
            ["round", w, b] => {
                if let Some((width, budget)) = layout(w, b) {
                    let proposal = accepted.prepare(&g, &e, width, budget, order);
                    accepted.install(&g, &e, &desk, proposal)
                } else {
                    "reject layout".into()
                }
            }
            ["restart"] => {
                accepted = Cache::new();
                desk = Desk::default();
                e = Evidence::start(&g, e.run + 1);
                format!("restart {}", e.run)
            }
            ["state"] => e.state(&g),
            ["play", b @ ("1" | "2"), order @ ("first" | "last"), tape] => {
                play(&g, b.parse().unwrap(), *order == "last", tape)
            }

            [cmd @ ("plan" | "issue"), b @ ("1" | "2")] => {
                let budget = b.parse().unwrap();
                if slots != 0 && (*cmd == "plan" || desk.open.is_empty()) {
                    let proposal = accepted.prepare(&g, &e, slots, budget, order);
                    accepted.install(&g, &e, &desk, proposal);
                }
                if *cmd == "issue" {
                    desk.issue(&g, &e, budget)
                } else {
                    let advice = e.advice(&g, budget);
                    if desk.open.is_empty() {
                        advice
                    } else {
                        format!("{} provisional {advice}", desk.pending(&g, &e))
                    }
                }
            }
            ["pending"] => desk.pending(&g, &e),
            ["reply", r, t, name, v] => desk.reply(&g, &mut e, r, t, name, v),
            ["singles"] => e.tests(&g),
            [v @ ("pass" | "fail" | "skip"), name] => {
                if desk.open.is_empty() {
                    e.report(&g, name, v)
                } else {
                    "reject busy".into()
                }
            }
            _ => format!("reject {} command", i + 1),
        });
        if out.len() > 262144 {
            return format!("error {} output", i + 1);
        }
    }
    out
}

fn main() {
    let mut bytes = vec![];
    if io::stdin().take(1048577).read_to_end(&mut bytes).is_err() {
        println!("error 0 input");
        return;
    }
    if bytes.len() > 1048576 {
        println!("error 0 bytes");
        return;
    }
    let Ok(text) = String::from_utf8(bytes) else {
        println!("error 0 encoding");
        return;
    };
    if text.lines().count() > 2048 {
        println!("error 0 requests");
        return;
    }
    let timing = std::env::args().nth(1).as_deref() == Some("--speed");
    for line in text.lines() {
        if timing {
            let g = Graph::parse(line).unwrap();
            speed::series(&g, false);
            speed::series(&g, true);
        } else {
            println!("{}", request(line));
        }
    }
}

impl Graph<'_> {
    // Walk edges backwards for each independent prediction.
    fn fails(&self, test: usize, cause: usize) -> bool {
        let mut pending = vec![test];
        let mut seen = vec![false; self.names.len()];
        while let Some(id) = pending.pop() {
            if id == cause {
                return true;
            }
            if id > cause && !seen[id] {
                seen[id] = true;
                pending.extend(&self.parents[id]);
            }
        }
        false
    }

    fn path(&self, c: usize, mut node: usize) -> String {
        let mut route = vec![self.names[node]];
        while node != c {
            node = *self.parents[node]
                .iter()
                .filter(|&&p| self.fails(p, c))
                .min()
                .unwrap();
            route.push(self.names[node]);
        }
        route.reverse();
        route.join(">")
    }

    fn explain(&self, possible: &[usize]) -> String {
        let mut s = "causes".to_owned();
        for &c in possible {
            write!(s, " {}", self.path(c, self.names.len() - 1)).unwrap();
        }
        s
    }
}

#[derive(Clone)]
struct Evidence {
    run: usize,
    live: Vec<usize>,
    closed: Vec<bool>,
    log: Vec<String>,
    evidence: Vec<(usize, String)>,
}

impl Evidence {
    fn start(g: &Graph, run: usize) -> Self {
        let n = g.names.len();
        let mut closed = vec![false; n];
        closed[0] = true;
        closed[n - 1] = true;
        Self {
            run,
            live: (1..n).collect(),
            closed,
            log: vec![],
            evidence: vec![],
        }
    }

    fn report(&mut self, g: &Graph, name: &str, value: &str) -> String {
        let Some(id) = g.find(name) else {
            return "reject unknown".into();
        };
        if self.closed[id] {
            return "reject closed".into();
        }
        let (keep, lost): (Vec<_>, Vec<_>) = self
            .live
            .iter()
            .copied()
            .partition(|&c| value == "skip" || g.fails(id, c) == (value == "fail"));
        if keep.is_empty() {
            return "reject conflict".into();
        }
        self.live = keep;
        self.closed[id] = true;
        let why = lost
            .iter()
            .map(|&x| g.names[x])
            .collect::<Vec<_>>()
            .join(",");
        self.evidence.push((id, value.to_owned()));
        self.log.push(format!("{value}-{name}[{why}]"));
        format!("ok {}", self.log.len())
    }

    fn state(&self, g: &Graph) -> String {
        let live = self
            .live
            .iter()
            .map(|&x| g.names[x])
            .collect::<Vec<_>>()
            .join(" ");
        let mut s = format!("run {} v{} live {live} log", self.run, self.log.len());
        for item in &self.log {
            write!(s, " {item}").unwrap();
        }
        s
    }
}

#[derive(Clone, Debug, PartialOrd, Ord, PartialEq, Eq)]
struct Score {
    worst: usize,
    squares: usize,
    ids: Vec<usize>,
    groups: Vec<Vec<usize>>,
}

impl Score {
    fn key(&self) -> (usize, usize, usize, Vec<usize>) {
        (self.worst, self.squares, self.ids.len(), self.ids.clone())
    }

    fn predict(g: &Graph, live: &[usize], ids: Vec<usize>) -> Self {
        let mut groups = vec![vec![]; 1 << ids.len()];
        for &c in live {
            let k = ids
                .iter()
                .fold(0, |k, &t| k * 2 + usize::from(g.fails(t, c)));
            groups[k].push(c);
        }
        let worst = groups.iter().map(Vec::len).max().unwrap();
        let squares = groups.iter().map(|group| group.len().pow(2)).sum();
        Self {
            worst,
            squares,
            ids,
            groups,
        }
    }

    fn name(&self, g: &Graph) -> String {
        self.ids
            .iter()
            .map(|&i| g.names[i])
            .collect::<Vec<_>>()
            .join("+")
    }

    fn detail(&self, g: &Graph) -> String {
        let buckets = self
            .groups
            .iter()
            .map(|group| {
                group
                    .iter()
                    .map(|&i| g.names[i])
                    .collect::<Vec<_>>()
                    .join(",")
            })
            .collect::<Vec<_>>();
        format!(
            "{}={},{}[{}]",
            self.name(g),
            self.worst,
            self.squares,
            buckets.join("|")
        )
    }
}

impl Evidence {
    fn scores(&self, g: &Graph, budget: usize) -> Vec<Score> {
        let mut scores = vec![];
        for i in 0..g.names.len() {
            if !self.closed[i] {
                let single = Score::predict(g, &self.live, vec![i]);
                if single.worst < self.live.len() {
                    scores.push(single);
                }
            }
        }
        if budget == 2 {
            let n = scores.len();
            for i in 0..n {
                for j in i + 1..n {
                    let ids = vec![scores[i].ids[0], scores[j].ids[0]];
                    scores.push(Score::predict(g, &self.live, ids));
                }
            }
        }
        scores
    }

    fn why(&self, g: &Graph, name: &str) -> String {
        let Some(c) = g.find(name) else {
            return "reject unknown".into();
        };
        if c == 0 {
            return format!("excluded {name} root pass");
        }
        let mut evidence = String::new();
        for (i, (id, actual)) in self.evidence.iter().enumerate() {
            let t = *id;
            let expected = if g.fails(t, c) { "fail" } else { "pass" };
            if actual != "skip" && actual != expected {
                let cert = if expected == "fail" {
                    format!("path {}", g.path(c, t))
                } else {
                    let parents = (0..=t)
                        .filter(|&k| g.fails(t, k))
                        .map(|k| g.names[k])
                        .collect::<Vec<_>>();
                    format!("ancestors {}", parents.join(" "))
                };
                return format!(
                    "excluded {name} v{} {} actual {actual} predicted {expected} {cert}",
                    i + 1,
                    g.names[t]
                );
            }
            write!(evidence, " {}={expected}", g.names[t]).unwrap();
            if actual == "skip" {
                evidence.push_str("(skipped)");
            }
        }
        format!(
            "possible {} evidence{evidence}",
            g.path(c, g.names.len() - 1)
        )
    }

    fn compare(&self, g: &Graph, d: &Desk, x: &str, y: &str) -> String {
        let (Some(a), Some(b)) = (g.find(x), g.find(y)) else {
            return "reject unknown".into();
        };
        if a == b {
            return "reject same".into();
        }
        if self.closed[a] || self.closed[b] {
            return "reject closed".into();
        }
        let ids = vec![a.min(b), a.max(b)];
        let options = self.scores(g, 2);
        let Some(pair) = options.iter().find(|s| s.ids == ids) else {
            return "reject constant".into();
        };
        let best = options.iter().min_by_key(|s| s.key()).unwrap();
        let by = if pair.worst != best.worst {
            "worst"
        } else if pair.squares != best.squares {
            "squares"
        } else if pair.ids.len() != best.ids.len() {
            "width"
        } else if pair.ids != best.ids {
            "ids"
        } else {
            "optimal"
        };
        let mut text = if d.open.is_empty() {
            String::new()
        } else {
            format!("{} provisional ", d.pending(g, self))
        };
        write!(
            text,
            "pair {} best {} by {by}",
            pair.detail(g),
            best.detail(g)
        )
        .unwrap();
        for (first, second) in [(ids[0], ids[1]), (ids[1], ids[0])] {
            write!(text, " then {}>{}[", g.names[first], g.names[second]).unwrap();
            for (label, value) in [
                ("pass", Some(false)),
                (" fail", Some(true)),
                (" skip", None),
            ] {
                let subset: Vec<_> = self
                    .live
                    .iter()
                    .copied()
                    .filter(|&c| value.is_none_or(|v| g.fails(first, c) == v))
                    .collect();
                let conditional = Score::predict(g, &subset, vec![second]);
                let sizes: Vec<_> = conditional.groups.iter().map(Vec::len).collect();
                write!(text, "{label}={},{}", sizes[0], sizes[1]).unwrap();
                if !sizes.contains(&0) {
                    text.push('*');
                }
            }
            text.push(']');
        }
        text
    }

    fn ranked(&self, g: &Graph) -> String {
        let mut scores = self.scores(g, 2);
        scores.sort_by_key(Score::key);
        let mut s = "rank".to_string();
        for score in scores {
            write!(s, " {}", score.detail(g)).unwrap();
        }
        s
    }

    fn tests(&self, g: &Graph) -> String {
        let mut s = "tests".to_string();
        for score in self.scores(g, 1) {
            write!(s, " {}", score.detail(g)).unwrap();
        }
        s
    }
}

impl Evidence {
    fn advice(&self, g: &Graph, budget: usize) -> String {
        let mut scores = self.scores(g, budget);
        if self.live.len() == 1 {
            return format!("cause {}", g.names[self.live[0]]);
        }
        if scores.is_empty() {
            let mut s = String::from("ambiguous");
            for &i in &self.live {
                write!(s, " {}", g.names[i]).unwrap();
            }
            s.push_str(" tests");
            for i in 1..g.names.len() - 1 {
                let why = if self.closed[i] {
                    "closed"
                } else if g.fails(i, self.live[0]) {
                    "all-fail"
                } else {
                    "all-pass"
                };
                write!(s, " {}={why}", g.names[i]).unwrap();
            }
            return s;
        }
        let mut changes = vec![];
        let mut best = None;
        for s in &scores {
            if best.as_ref().is_none_or(|key| s.key() < *key) {
                best = Some(s.key());
                changes.push(s.name(g));
            }
        }
        scores.sort_by_key(Score::key);
        let mut text = format!("choose {}", scores[0].detail(g));
        if let Some(next) = scores.get(1) {
            write!(text, " next {}", next.detail(g)).unwrap();
        }
        format!("{text} winners {}", changes.join(" "))
    }
}

#[derive(Default)]
struct Desk {
    next: usize,
    open: std::collections::BTreeMap<usize, usize>,
}

fn number(s: &str) -> Option<usize> {
    if s.len() > 9 || !s.bytes().all(|b| b.is_ascii_digit()) {
        None
    } else {
        s.parse().ok()
    }
}

impl Desk {
    fn outlook(&self, g: &Graph, e: &Evidence, budget: usize) -> String {
        if self.open.is_empty() {
            return "reject empty".into();
        }
        let mut text = format!("outlook {}", self.pending(g, e));
        let values = ["pass", "fail", "skip"];
        let mut scenarios = vec![vec![]];
        for _ in &self.open {
            let mut next = vec![];
            for row in &scenarios {
                for value in values {
                    let mut choice = row.clone();
                    choice.push(value);
                    next.push(choice);
                }
            }
            scenarios = next;
        }
        for row in scenarios {
            let mut trial = e.clone();
            write!(text, " [{} ", row.join("+")).unwrap();
            if self
                .open
                .values()
                .zip(row)
                .all(|(&id, answer)| trial.report(g, g.names[id], answer).starts_with("ok "))
            {
                let remaining: Vec<_> = trial.live.iter().map(|&c| g.names[c]).collect();
                write!(
                    text,
                    "live {} -> {}]",
                    remaining.join(" "),
                    trial.advice(g, budget)
                )
                .unwrap();
            } else {
                text.push_str("conflict]");
            }
        }
        text
    }

    fn pending(&self, g: &Graph, e: &Evidence) -> String {
        let mut s = "pending".to_string();
        for (serial, &id) in &self.open {
            write!(s, " {}.{serial}={}", e.run, g.names[id]).unwrap();
        }
        s
    }
    fn issue(&mut self, g: &Graph, e: &Evidence, budget: usize) -> String {
        if !self.open.is_empty() {
            return "reject busy".into();
        }
        let Some(best) = e.scores(g, budget).into_iter().min_by_key(Score::key) else {
            return "reject finished".into();
        };
        for id in best.ids {
            self.next += 1;
            self.open.insert(self.next, id);
        }
        self.pending(g, e)
    }
    fn reply(
        &mut self,
        g: &Graph,
        e: &mut Evidence,
        r: &str,
        t: &str,
        name: &str,
        v: &str,
    ) -> String {
        let (Some(run), Some(serial)) = (number(r), number(t)) else {
            return "reject number".into();
        };
        if run != e.run {
            return "reject run".into();
        }
        let Some(&id) = self.open.get(&serial) else {
            return "reject ticket".into();
        };
        if name != g.names[id] {
            return "reject revision".into();
        }
        if !matches!(v, "pass" | "fail" | "skip") {
            return "reject answer".into();
        }
        let status = e.report(g, name, v);
        if status.starts_with("ok ") {
            self.open.remove(&serial);
        }
        status
    }
}

fn play(g: &Graph, budget: usize, reverse: bool, tape: &str) -> String {
    if tape.len() != g.names.len() - 2 || !tape.bytes().all(|b| b"pfs".contains(&b)) {
        return "reject tape".into();
    }
    let mut d = Desk::default();
    let mut e = Evidence::start(g, 1);
    let mut text = String::new();
    loop {
        let live = e
            .live
            .iter()
            .map(|&i| g.names[i])
            .collect::<Vec<_>>()
            .join(",");
        write!(text, "[{live}]").unwrap();
        let best = e.scores(g, budget).into_iter().min_by_key(Score::key);
        if !d.open.is_empty() {
            text.push('?');
            if let Some(s) = best {
                text.push_str(&s.name(g));
            }
        } else if let Some(s) = best {
            text.push_str(&s.name(g));
            d.issue(g, &e, budget);
        } else {
            text.push_str(if e.live.len() == 1 {
                "unique"
            } else {
                "ambiguous"
            });
            return text;
        }
        let (&serial, &id) = if reverse {
            d.open.last_key_value()
        } else {
            d.open.first_key_value()
        }
        .unwrap();
        let value = match tape.as_bytes()[id - 1] {
            b'p' => "pass",
            b'f' => "fail",
            _ => "skip",
        };
        let name = g.names[id];
        write!(text, " {name}={value} ").unwrap();
        let status = d.reply(g, &mut e, "1", &serial.to_string(), name, value);
        if status.starts_with("reject") {
            text.push_str(&status);
            return text;
        }
    }
}

fn all(n: usize, budget: usize) -> Vec<Vec<usize>> {
    let mut choices: Vec<_> = (1..=n).map(|i| vec![i]).collect();
    if budget == 2 {
        for i in 1..=n {
            for j in i + 1..=n {
                choices.push(vec![i, j]);
            }
        }
    }
    choices
}

fn layout(w: &str, b: &str) -> Option<(usize, usize)> {
    if matches!(w, "1" | "2" | "3" | "4") && matches!(b, "1" | "2") {
        Some((w.parse().unwrap(), b.parse().unwrap()))
    } else {
        None
    }
}

fn shard(g: &Graph, e: &Evidence, slots: usize, budget: usize, slot: usize) -> Vec<Score> {
    all(g.names.len() - 2, budget)
        .into_iter()
        .skip(slot)
        .step_by(slots)
        .filter(|ids| {
            ids.iter().all(|&id| {
                !e.closed[id]
                    && e.live.iter().any(|&c| g.fails(id, c))
                    && e.live.iter().any(|&c| !g.fails(id, c))
            })
        })
        .map(|ids| Score::predict(g, &e.live, ids))
        .collect()
}

struct Cache {
    previous: Option<(usize, usize, usize)>,
    saved: String,
    stats: String,
}

struct Batch {
    tag: (usize, usize),
    budget: usize,
    fresh: bool,
    parts: Vec<(usize, Vec<Score>)>,
}

impl Cache {
    fn new() -> Self {
        Self {
            previous: None,
            saved: "saved 0.0".into(),
            stats: cost(0, 0, 0, 0),
        }
    }

    fn prepare(&self, g: &Graph, e: &Evidence, width: usize, budget: usize, order: &str) -> Batch {
        let mut parts: Vec<_> = if order == "serial" {
            (0..width)
                .map(|k| (k, shard(g, e, width, budget, k)))
                .collect()
        } else {
            std::thread::scope(|scope| {
                let workers: Vec<_> = (0..width)
                    .map(|k| scope.spawn(move || (k, shard(g, e, width, budget, k))))
                    .collect();
                workers
                    .into_iter()
                    .map(|worker| worker.join().unwrap())
                    .collect()
            })
        };
        if order == "last" {
            parts.reverse();
        }
        Batch {
            tag: (e.run, e.log.len()),
            budget,
            parts,
            fresh: self.previous != Some((e.run, width, budget)),
        }
    }

    fn install(&mut self, g: &Graph, e: &Evidence, d: &Desk, mut batch: Batch) -> String {
        let budget = batch.budget;
        let width = batch.parts.len();
        assert_eq!(batch.tag, (e.run, e.log.len()));
        let mut s = format!("round {}.{}", e.run, e.log.len());
        let mut audit = format!("saved {}.{}", e.run, e.log.len());
        let mut leaders = vec![];
        batch.parts.sort_by_key(|(slot, _)| *slot);
        let mut n = 0;
        for (index, (k, mut scores)) in batch.parts.into_iter().enumerate() {
            assert_eq!(k, index);
            n += scores.len();
            write!(audit, " [{k} ").unwrap();
            for score in &scores {
                let masks = score
                    .groups
                    .iter()
                    .map(|group| group.iter().map(|&i| 1u64 << i).sum::<u64>().to_string())
                    .collect::<Vec<_>>()
                    .join(",");
                write!(audit, "{}={masks} ", score.name(g)).unwrap();
            }
            audit.push(']');
            scores.sort_by_key(Score::key);
            write!(s, " [{k} {}", scores.len()).unwrap();
            for score in scores.into_iter().take(2) {
                let sizes = score
                    .groups
                    .iter()
                    .map(|v| v.len().to_string())
                    .collect::<Vec<_>>()
                    .join(",");
                write!(s, " {}={sizes}", score.name(g)).unwrap();
                leaders.push(score);
            }
            s.push(']');
        }
        leaders.sort_by_key(Score::key);
        let mut reference = e.scores(g, budget);
        reference.sort_by_key(Score::key);
        assert!(leaders.iter().take(2).eq(reference.iter().take(2)));
        if !d.open.is_empty() {
            write!(s, " {} provisional", d.pending(g, e)).unwrap();
        }
        write!(s, " {}", e.advice(g, budget)).unwrap();
        assert_eq!(reference.len(), n);
        self.saved = audit;
        self.previous = Some((e.run, width, budget));
        self.stats = cost(
            n,
            if batch.fresh { n * e.live.len() } else { 0 },
            width,
            leaders.len(),
        );
        s
    }
}

mod speed;

fn cost(n: usize, visits: usize, slots: usize, leaders: usize) -> String {
    format!(
        "visits {visits} scores {n} groups {} reply {}",
        32 * n,
        64 * slots + 48 * n + 72 * leaders
    )
}
