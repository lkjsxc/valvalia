mod scoped;
// Independent whole-record LCOV reader.
use std::{collections::BTreeMap, env, fs};

type Error = (usize, &'static str);
fn decimal(s: &str, max: u64, at: usize) -> Result<u64, Error> {
    if s.is_empty() || !s.bytes().all(|x| x.is_ascii_digit()) {
        return Err((at, "number"));
    }
    s.parse::<u64>()
        .ok()
        .filter(|n| *n <= max)
        .ok_or((at, "overflow"))
}

#[derive(Default, PartialEq, Clone)]
struct Record {
    name: String,
    path: String,
    rows: BTreeMap<u64, u64>,
}
type Report = Vec<Record>;

fn parse(text: &str, default: &str) -> Result<Report, Error> {
    let lines: Vec<_> = text.lines().collect();
    let mut report = Report::new();
    let mut i = 0;
    while i < lines.len() {
        let mut name = default;
        if let Some(t) = lines[i].strip_prefix("TN:") {
            if lines[i].len() > 1024 {
                return Err((i + 1, "length"));
            }
            if !t.is_empty() {
                if t.len() > 192 || !t.bytes().all(|x| x.is_ascii_graphic()) {
                    return Err((i + 1, "test"));
                }
                name = t;
            }
            i += 1;
            if lines.get(i).is_some_and(|line| line.starts_with("TN:")) {
                return Err((i + 1, "test"));
            }
        }
        let at = i + 1;
        if lines.get(i).is_some_and(|line| line.len() > 1024) {
            return Err((at, "length"));
        }
        let path = lines
            .get(i)
            .ok_or((at, "end"))?
            .strip_prefix("SF:")
            .ok_or((at, "source"))?;
        if path.is_empty() || path.len() > 192 || !path.bytes().all(|x| x.is_ascii_graphic()) {
            return Err((at, "path"));
        }
        i += 1;
        let mut rows = BTreeMap::new();
        let mut totals = BTreeMap::new();
        loop {
            let n = i + 1;
            let line = *lines.get(i).ok_or((n, "end"))?;
            i += 1;
            if line.len() > 1024 {
                return Err((n, "length"));
            }
            if line == "end_of_record" {
                break;
            }
            let (kind, value) = line.split_once(':').ok_or((n, "field"))?;
            match kind {
                "LF" | "LH" => {
                    if totals.insert(kind, (n, decimal(value, 4096, n)?)).is_some() {
                        return Err((n, "total"));
                    }
                }
                "DA" => {
                    if !totals.is_empty() {
                        return Err((n, "order"));
                    }
                    let (k, v) = value.split_once(',').ok_or((n, "data"))?;
                    let key = decimal(k, 1_000_000, n)?;
                    if key == 0 {
                        return Err((n, "zero"));
                    }
                    if rows.len() == 4096 {
                        return Err((n, "rows"));
                    }
                    if rows.insert(key, decimal(v, u32::MAX as u64, n)?).is_some() {
                        return Err((n, "duplicate"));
                    }
                }
                _ => return Err((n, "field")),
            }
        }
        for (key, actual, error) in [
            ("LF", rows.len(), "found"),
            ("LH", rows.values().filter(|n| **n > 0).count(), "hit"),
        ] {
            if let Some(&(n, count)) = totals.get(key) {
                if count != actual as u64 {
                    return Err((n, error));
                }
            }
        }
        if report.len() == 256 {
            return Err((at, "records"));
        }
        if report.iter().any(|r| r.name == name && r.path == path) {
            return Err((at, "pair"));
        }
        report.push(Record {
            name: name.into(),
            path: path.into(),
            rows,
        });
    }
    Ok(report)
}

fn show(report: &Report) -> String {
    let mut out = String::new();
    for r in report {
        out += &format!("file {} {}\n", r.path, r.name);
        for (k, v) in &r.rows {
            out += &format!("{k} {v}\n");
        }
    }
    out
}

fn main() {
    if env::args().nth(1).as_deref() == Some("--scoped") {
        scoped::check(std::path::Path::new(&env::args().nth(2).unwrap()));
        return;
    }
    for path in env::args().skip(1) {
        match parse(&fs::read_to_string(path).unwrap(), "job") {
            Ok(r) => print!("{}", show(&r)),
            Err((n, e)) => println!("error {n} {e}"),
        }
        println!(".");
    }
}
