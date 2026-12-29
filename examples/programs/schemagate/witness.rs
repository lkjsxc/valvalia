use std::collections::BTreeMap;
use std::io::{self, Read};

struct Domain {
    keys: Vec<String>,
    max: usize,
}

fn name(s: &str) -> bool {
    !s.is_empty()
        && s.len() <= 24
        && s.bytes()
            .enumerate()
            .all(|(i, b)| b == b'_' || b.is_ascii_alphabetic() || (i != 0 && b.is_ascii_digit()))
}

fn number(s: &str, max: usize) -> Option<usize> {
    s.parse::<usize>()
        .ok()
        .filter(|n| *n <= max && n.to_string() == s)
}

fn wire(d: &Domain, src: &[u8]) -> Result<BTreeMap<String, usize>, usize> {
    let mut fields = BTreeMap::new();
    let mut iter = src.iter().copied().enumerate().peekable();
    macro_rules! pos {
        () => {
            iter.peek().map_or(src.len(), |x| x.0)
        };
    }
    macro_rules! peek {
        () => {
            iter.peek().map_or(0, |x| x.1)
        };
    }
    macro_rules! space {
        () => {
            while matches!(peek!(), 32 | 9 | 10 | 13) {
                iter.next();
            }
        };
    }
    macro_rules! take {
        ($c:expr) => {
            if peek!() == $c {
                iter.next();
            } else {
                return Err(pos!());
            }
        };
    }
    space!();
    take!(b'{');
    space!();
    if peek!() != b'}' {
        loop {
            let start = pos!();
            take!(b'"');
            let mut key = String::new();
            while peek!().is_ascii_alphabetic()
                || peek!() == b'_'
                || (!key.is_empty() && peek!().is_ascii_digit())
            {
                key.push(iter.next().unwrap().1 as char);
            }
            if key.is_empty() {
                return Err(pos!());
            }
            take!(b'"');
            if !d.keys.contains(&key) || fields.contains_key(&key) {
                return Err(start);
            }
            space!();
            take!(b':');
            space!();
            let value = if peek!().is_ascii_digit() {
                let mut n = 0;
                while peek!().is_ascii_digit() {
                    n = 10 * n + (peek!() - 48) as usize;
                    if n > d.max {
                        return Err(pos!());
                    }
                    iter.next();
                    if n == 0 {
                        break;
                    }
                }
                n + 4
            } else {
                let (word, rank) = match peek!() {
                    b'n' => ("null", 1),
                    b'f' => ("false", 2),
                    b't' => ("true", 3),
                    _ => return Err(pos!()),
                };
                for b in word.bytes() {
                    take!(b);
                }
                rank
            };
            fields.insert(key, value);
            space!();
            if peek!() != b',' {
                break;
            }
            iter.next();
            space!();
        }
    }
    take!(b'}');
    space!();
    if iter.peek().is_some() {
        return Err(pos!());
    }
    Ok(fields)
}

fn literal(v: usize) -> String {
    match v {
        0 => "-".into(),
        1 => "null".into(),
        2 => "false".into(),
        3 => "true".into(),
        _ => (v - 4).to_string(),
    }
}
fn dump(map: &BTreeMap<String, usize>) -> String {
    let items = map
        .iter()
        .map(|(k, &v)| format!("{k:?}:{}", literal(v)))
        .collect::<Vec<_>>();
    format!("{{{}}}", items.join(","))
}
fn request(src: &[u8]) -> Result<String, &'static str> {
    if src.len() > 8192 {
        return Err("size");
    }
    let cut = src.iter().position(|b| *b == b'|').ok_or("header")?;
    let args: Vec<_> = std::str::from_utf8(&src[..cut])
        .map_err(|_| "header")?
        .split(' ')
        .collect();
    if args.len() < 3 {
        return Err("header");
    }
    let max = number(args[1], 15).ok_or("maximum")?;
    let mut keys: Vec<String> = args[2].split(',').map(String::from).collect();
    keys.sort();
    if keys.len() > 6 || !keys.iter().all(|x| name(x)) || keys.windows(2).any(|w| w[0] == w[1]) {
        return Err("vocabulary");
    }
    let d = Domain { keys, max };
    let tail = &src[cut + 1..];
    if args[0] == "wire" && args.len() == 3 {
        return Ok(wire(&d, tail)
            .map(|m| dump(&m))
            .unwrap_or_else(|at| format!("error wire {at}")));
    }
    Err("command")
}
fn main() {
    let mut src = Vec::new();
    io::stdin().read_to_end(&mut src).unwrap();
    for (i, data) in src.split_inclusive(|b| *b == 30).enumerate() {
        if i == 256 {
            println!("error count");
            break;
        }
        let record = data.strip_suffix(&[30]).unwrap_or(data);
        let text = request(record).unwrap_or_else(|why| format!("error {why}"));
        println!(
            "{}",
            if text.len() > 65535 {
                "error output"
            } else {
                &text
            }
        );
        if record.len() > 8192 {
            break;
        }
    }
}
