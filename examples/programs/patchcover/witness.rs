// Independent whole-record LCOV reader.
use std::{collections::BTreeMap, env, fs};

type Error = (usize, &'static str);
fn decimal(s: &str, max: u64, at: usize) -> Result<u64, Error> {
    if s.is_empty() || !s.bytes().all(|x| x.is_ascii_digit()) {
        return Err((at, "number"));
    }
    s.parse::<u64>().ok().filter(|n| *n <= max).ok_or((at, "overflow"))
}

fn parse(text: &str) -> Result<String, Error> {
    let mut entries = text.lines().enumerate();
    let path = entries.next().ok_or((1, "end"))?.1.strip_prefix("SF:").ok_or((1, "source"))?;
    if path.is_empty() || path.len() > 192 || !path.bytes().all(|x| x.is_ascii_graphic()) {
        return Err((1, "path"));
    }
    let mut out = format!("file {path}\n");
    let mut rows = BTreeMap::new();
    while let Some((i, row)) = entries.next() {
        let at = i+1;
        if row.len() > 1024 {return Err((at,"length"))}
        if row == "end_of_record" {
            if entries.next().is_some() {return Err((at+1,"extra"))}
            for (k,v) in rows {out += &format!("{k} {v}\n");}
            return Ok(out);
        }
        let (k,v) = row.strip_prefix("DA:").ok_or((at,"field"))?.split_once(',').ok_or((at,"data"))?;
        let key = decimal(k, 1_000_000, at)?;
        if key == 0 {return Err((at,"zero"))}
        let hits = decimal(v,u32::MAX as u64,at)?;
        if rows.insert(key,hits).is_some() {return Err((at,"duplicate"))}
    }
    Err((text.lines().count()+1,"end"))
}

fn main() {
    for path in env::args().skip(1) {
        match parse(&fs::read_to_string(path).unwrap()) {
            Ok(s) => print!("{s}"),
            Err((n,e)) => println!("error {n} {e}"),
        }
        println!(".");
    }
}
