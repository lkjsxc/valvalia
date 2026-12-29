//! Independent line reader and geometric witness. Build with rustc --edition=2021.
mod geometry;
mod measure;
mod sum;
mod trace;
use std::io::{self, BufRead};

type Answer<T> = Result<T, String>;
type Point = [i64; 3];

struct Yard {
    name: String,
    bounds: Vec<(bool, [i64; 4])>,
}

struct Route {
    mode: String,
    gap: i64,
    dwell: i64,
    bins: Vec<i64>,
    yards: Vec<Yard>,
    points: Vec<Point>,
    cuts: Vec<usize>,
    fixes: Vec<Option<Point>>,
}

struct Reader<'a> {
    fields: std::iter::Peekable<std::str::SplitAsciiWhitespace<'a>>,
    next: usize,
}

impl<'a> Reader<'a> {
    fn pop(&mut self) -> Answer<&'a str> {
        let word = self
            .fields
            .next()
            .ok_or_else(|| format!("error {} missing", self.next))?;
        self.next += 1;
        Ok(word)
    }

    fn is(&mut self, s: &str) -> bool {
        self.fields.peek() == Some(&s)
    }

    fn int(&mut self, lo: i64, hi: i64) -> Answer<i64> {
        let field = self.next;
        let n = self
            .pop()?
            .parse()
            .map_err(|_| format!("error {field} integer"))?;
        if !(lo..=hi).contains(&n) {
            return Err(format!("error {field} range"));
        }
        Ok(n)
    }

    fn xy(&mut self) -> Answer<i64> {
        self.int(-500, 500)
    }
}

fn parse(line: &str) -> Answer<Route> {
    if line.len() > 32768 {
        return Err("error 0 length".into());
    }
    let mut r = Reader {
        fields: line.split_ascii_whitespace().peekable(),
        next: 1,
    };
    let mode = r.pop()?.to_owned();
    if mode != "parse"
        && mode != "clip"
        && mode != "edges"
        && mode != "yards"
        && mode != "visits"
        && mode != "trace"
        && mode != "scan"
        && mode != "index"
        && !matches!(mode.as_str(), "live" | "pair" | "reverse" | "audit")
    {
        return Err("error 1 mode".into());
    }
    let gap = r.int(1, 1000000)?;
    let dwell = r.int(1, 1000000)?;
    let mut bins = vec![];
    while r.is("b") {
        if bins.len() == 16 {
            return Err(format!("error {} bins", r.next));
        }
        r.pop()?;
        let v = r.int(1, 1000000)?;
        if bins.last().is_some_and(|prev| *prev >= v) {
            return Err(format!("error {} order", r.next - 1));
        }
        bins.push(v);
    }
    let mut yards: Vec<Yard> = vec![];
    let mut count = 0;
    while r.is("z") {
        let at = r.next;
        if yards.len() == 64 {
            return Err(format!("error {at} zones"));
        }
        r.pop()?;
        let name = r.pop()?.to_owned();
        if name.len() > 16 || !name.bytes().all(|c| c.is_ascii_lowercase()) {
            return Err(format!("error {} name", at + 1));
        }
        if yards.iter().any(|z| z.name == name) {
            return Err(format!("error {} duplicate", at + 1));
        }
        let mut bounds = vec![];
        while r.is("+") || r.is("-") {
            let field = r.next;
            if count == 256 {
                return Err(format!("error {field} rectangles"));
            }
            let hole = r.pop()? == "-";
            let b = [r.xy()?, r.xy()?, r.xy()?, r.xy()?];
            if b[0] >= b[2] || b[1] >= b[3] {
                return Err(format!("error {field} area"));
            }
            count += 1;
            bounds.push((hole, b));
        }
        if bounds.iter().all(|(hole, _)| *hole) {
            return Err(format!("error {at} include"));
        }
        yards.push(Yard { name, bounds });
    }
    if yards.is_empty() {
        return Err(format!("error {} map", r.next));
    }
    let mut points: Vec<Point> = vec![];
    let mut cuts = vec![];
    let mut fixes = vec![];
    let mut corrections = 0;
    let batches = matches!(mode.as_str(), "live" | "pair" | "reverse" | "audit");
    while r.is("p") || (batches && r.is("cut")) {
        if r.is("cut") {
            if cuts.len() == 128 {
                return Err(format!("error {} batches", r.next));
            }
            cuts.push(points.len());
            r.pop()?;
            if r.is("fix") {
                if corrections == 16 {
                    return Err(format!("error {} corrections", r.next));
                }
                r.pop()?;
                fixes.push(Some([r.int(0, 1000000)?, r.xy()?, r.xy()?]));
                corrections += 1;
            } else {
                fixes.push(None);
            }
            continue;
        }
        if points.len() == 512 {
            return Err(format!("error {} samples", r.next));
        }
        r.pop()?;
        let index = r.next;
        let p = [r.int(0, 1000000)?, r.xy()?, r.xy()?];
        if points.last().is_some_and(|q| q[0] >= p[0]) {
            return Err(format!("error {index} time"));
        }
        points.push(p);
    }
    if !r.is("finish") {
        return Err(format!("error {} finish", r.next));
    }
    r.pop()?;
    if r.fields.next().is_some() {
        return Err(format!("error {} trailing", r.next));
    }
    Ok(Route {
        mode,
        gap,
        dwell,
        bins,
        yards,
        points,
        cuts,
        fixes,
    })
}

fn records(r: &Route) -> String {
    let mut s = format!("route {} {}", r.gap, r.dwell);
    for b in &r.bins {
        s += &format!(" b {b}");
    }
    for z in &r.yards {
        s += &format!(" z {}", z.name);
        for (hole, [x, y, u, v]) in &z.bounds {
            let sign = if *hole { "-" } else { "+" };
            s += &format!(" {sign} {x} {y} {u} {v}");
        }
    }
    for [t, x, y] in &r.points {
        s += &format!(" p {t} {x} {y}");
    }
    s
}

fn run(line: &str) -> Answer<String> {
    let r = parse(line)?;
    if std::env::args().nth(1).as_deref() == Some("timed") {
        return Ok(measure::timed(&r));
    }
    match r.mode.as_str() {
        "clip" | "edges" => {
            if r.yards.len() != 1 || r.yards[0].bounds.len() != 1 || r.points.len() != 2 {
                return Err("error 1 shape".into());
            }
            if r.points[1][0] - r.points[0][0] > r.gap {
                return Ok("unknown".into());
            }
            let z = &r.yards[0];
            Ok(match geometry::spans(z, r.points[0], r.points[1]).first() {
                Some((a, b)) if r.mode == "edges" => format!(
                    "piece {} {a} {b} {} {}",
                    z.name,
                    (*a == geometry::tick(r.points[0][0])) as u8,
                    (*b == geometry::tick(r.points[1][0])) as u8
                ),
                Some((a, b)) => format!("piece {} {a} {b}", z.name),
                None => "empty".into(),
            })
        }
        "yards" => {
            let mut out = vec![];
            for w in r.points.windows(2).filter(|p| p[1][0] - p[0][0] <= r.gap) {
                for z in &r.yards {
                    for (a, b) in geometry::spans(z, w[0], w[1]) {
                        out.push(format!("piece {} {a} {b}", z.name));
                    }
                }
            }
            Ok(if out.is_empty() {
                "empty".into()
            } else {
                out.join("|")
            })
        }
        "visits" | "trace" | "scan" | "index" => Ok(trace::trace(&r, &r.points)),
        "live" | "pair" | "reverse" | "audit" => Ok(trace::stream(&r)),
        "parse" => Ok(records(&r)),
        _ => unreachable!(),
    }
}

fn main() {
    for line in io::stdin().lock().split(b'\n') {
        match String::from_utf8(line.unwrap()) {
            Ok(s) => {
                let answer = run(&s).unwrap_or_else(|e| e);
                if answer.len() > 1048576 {
                    println!("error 1 output");
                } else {
                    println!("{answer}");
                }
            }
            Err(_) => println!("error 0 utf8"),
        }
    }
}
