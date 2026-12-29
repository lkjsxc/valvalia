mod scoped;
// Rust witness. Each line is a command and two tab-separated templates.
use std::fmt::Write;
use std::io::{self, BufRead};

struct Name<'a>(&'a str);
impl<'a> From<&'a str> for Name<'a> {
    fn from(value: &'a str) -> Self {
        Self(value)
    }
}

fn tokens(text: &str, id: &str, output: &mut String) -> Result<(), String> {
    let mut it = text.char_indices().peekable();
    while let Some((lo, ch)) = it.next() {
        let kind = match ch {
            '[' => "open",
            ']' => "close",
            '|' => "bar",
            '$' if it.next_if(|&(_, c)| c == '$').is_some() => "dollar",
            '$' => {
                if !it.peek().is_some_and(|(_, c)| c.is_ascii_alphabetic()) {
                    return Err(format!("error {id} 1 {} dollar\n", lo + 3));
                }
                while it.next_if(|(_, c)| c.is_ascii_alphabetic()).is_some() {}
                "name"
            }
            _ => {
                while it.next_if(|(_, c)| !"[]|$".contains(*c)).is_some() {}
                "text"
            }
        };
        let hi = it.peek().map_or(text.len(), |p| p.0);
        write!(output, "{id} K {kind} {lo}..{hi}").unwrap();
        if kind == "name" {
            let name: Name = text[lo + 1..hi].into();
            write!(output, " {}", name.0).unwrap();
        }
        output.push('\n');
    }
    Ok(())
}

fn answer(cmd: &str, a: &str, b: &str) -> Result<String, String> {
    let mut out = String::new();
    match cmd {
        "tokens 0" => {
            tokens(a, "source", &mut out)?;
            tokens(b, "fr", &mut out)?;
        }
        _ if cmd.starts_with("time ") => return Ok(measure(cmd, a, b)),
        _ if cmd.starts_with("check ") => {
            let max = cmd[6..].parse().unwrap();
            let plan = Plan::new(a, b, max);
            let failure = plan
                .points
                .iter()
                .copied()
                .find(|&n| !plan.test(n, false).0);
            out.push_str("fr K ");
            out.push_str(&plan.verdict(failure));
        }
        _ => panic!("unknown command {cmd}"),
    }
    Ok(out)
}

fn main() {
    for line in io::stdin().lock().lines() {
        let line = line.unwrap();
        let mut it = line.split('\t');
        let cmd = it.next().unwrap();
        let source = it.next().unwrap();
        if cmd.starts_with("parallel ") || cmd.starts_with("revise ") {
            print!(
                "{}.\n",
                scoped::answer(cmd, source, &it.collect::<Vec<_>>())
            );
            continue;
        }
        let got = answer(cmd, source, it.next().unwrap());
        print!("{}.\n", got.unwrap_or_else(|e| e));
    }
}

use std::collections::{BTreeMap, BTreeSet};
enum Node {
    Text,
    Name(String),
    Choice {
        lo: usize,
        hi: usize,
        divisor: Option<usize>,
        value: usize,
        arms: [Vec<Node>; 2],
    },
}

// Shared positive cases have already passed the fixture grammar.
fn parse(s: &str, i: &mut usize, exact: &mut BTreeSet<usize>) -> Vec<Node> {
    let bytes = s.as_bytes();
    let mut nodes = Vec::new();
    while *i < bytes.len() {
        let lo = *i;
        let term = match bytes[*i] {
            b'|' | b']' => break,
            b'[' => {
                *i += 1;
                let (test, _) = s[*i..].split_once('|').unwrap();
                let (d, v) = test.split_once('=').unwrap();
                let divisor = d.strip_prefix('%').map(|n| n.parse().unwrap());
                let value = v.parse().unwrap();
                if divisor.is_none() {
                    exact.insert(value);
                }
                *i += test.len() + 1;
                let yes = parse(s, i, exact);
                assert_eq!(bytes[*i], b'|');
                *i += 1;
                let no = parse(s, i, exact);
                assert_eq!(bytes[*i], b']');
                *i += 1;
                Node::Choice {
                    lo,
                    hi: *i,
                    divisor,
                    value,
                    arms: [yes, no],
                }
            }
            b'$' if bytes[*i + 1] == b'$' => {
                *i += 2;
                Node::Text
            }
            b'$' => {
                *i += 1;
                while *i < bytes.len() && bytes[*i].is_ascii_alphabetic() {
                    *i += 1;
                }
                Node::Name(s[lo + 1..*i].to_owned())
            }
            _ => {
                while *i < bytes.len() && !b"$[|]".contains(&bytes[*i]) {
                    *i += 1;
                }
                Node::Text
            }
        };
        nodes.push(term);
    }
    nodes
}

struct Plan {
    source: Vec<Node>,
    translation: Vec<Node>,
    points: Vec<usize>,
}

impl Plan {
    fn new(a: &str, b: &str, max: usize) -> Self {
        let mut exact = BTreeSet::new();
        let source = parse(a, &mut 0, &mut exact);
        let translation = parse(b, &mut 0, &mut exact);
        exact.retain(|&n| n <= max);
        let mut points = exact.clone();
        for r in 0..60 {
            if let Some(n) = (r..=max).step_by(60).find(|n| !exact.contains(n)) {
                points.insert(n);
            }
        }
        Self {
            source,
            translation,
            points: points.into_iter().collect(),
        }
    }

    fn test(&self, n: usize, details: bool) -> (bool, usize, String) {
        let mut x = Trace::default();
        let mut y = Trace::default();
        x.walk(&self.source, n, details);
        y.walk(&self.translation, n, details);
        let ok = x.freq == y.freq;
        let mut out = String::new();
        if details {
            writeln!(out, "{} {n}", if ok { "pass" } else { "fail" }).unwrap();
            x.show("source", &mut out);
            y.show("translation", &mut out);
            for name in x.freq.keys().chain(y.freq.keys()).collect::<BTreeSet<_>>() {
                let a = x.freq.get(name).copied().unwrap_or(0);
                let b = y.freq.get(name).copied().unwrap_or(0);
                if a != b {
                    writeln!(
                        out,
                        "{} {name} {}",
                        if a > b { "missing" } else { "extra" },
                        a.abs_diff(b)
                    )
                    .unwrap();
                }
            }
        }
        (ok, x.visits + y.visits, out)
    }

    fn verdict(&self, n: Option<usize>) -> String {
        n.map_or_else(|| "pass\n".to_string(), |k| self.test(k, true).2)
    }
}

#[derive(Default)]
struct Trace<'a> {
    path: String,
    names: String,
    freq: BTreeMap<&'a str, usize>,
    visits: usize,
}

impl<'a> Trace<'a> {
    fn walk(&mut self, nodes: &'a [Node], n: usize, details: bool) {
        for node in nodes {
            self.visits += 1;
            match node {
                Node::Text => {}
                Node::Name(name) => {
                    *self.freq.entry(name).or_default() += 1;
                    if details {
                        write!(self.names, " {name}").unwrap();
                    }
                }
                Node::Choice {
                    lo,
                    hi,
                    divisor,
                    value,
                    arms,
                } => {
                    let yes = divisor.map_or(n, |d| n % d) == *value;
                    if details {
                        write!(self.path, " {lo}..{hi}{}", if yes { "Y" } else { "N" }).unwrap();
                    }
                    self.walk(&arms[usize::from(!yes)], n, details);
                }
            }
        }
    }
    fn show(&self, id: &str, out: &mut String) {
        write!(
            out,
            "{id} path{}\n{id} names{}\n{id} freq",
            self.path, self.names
        )
        .unwrap();
        for (name, count) in &self.freq {
            write!(out, " {name}={count}").unwrap();
        }
        out.push('\n');
    }
}

fn measure(cmd: &str, a: &str, b: &str) -> String {
    let (_, mode) = cmd.split_once(' ').unwrap();
    let (kind, max) = mode.split_once(' ').unwrap();
    let m = max.parse().unwrap();
    let plan = Plan::new(a, b, m);
    let points = if kind == "scan" {
        (0..=m).collect::<Vec<_>>()
    } else {
        plan.points.clone()
    };
    let mut first = None;
    let mut visits = 0;
    let start = std::time::Instant::now();
    for &n in &points {
        let (ok, v, _) = plan.test(n, false);
        visits += v;
        if !ok && first.is_none() {
            first = Some(n);
        }
    }
    let elapsed = start.elapsed().as_nanos();
    let evidence = plan.verdict(first);
    format!(
        "{} {} {} {} {} {}\n{}",
        elapsed,
        points.len(),
        plan.points.len(),
        m + 1 - points.len(),
        visits,
        evidence.len(),
        evidence
    )
}
