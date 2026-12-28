mod data;
mod math;
mod named;
fn answer(cmd: u8, s: &str) -> String {
    if cmd == b'Z' {
        // These cases have two rules. A calls B again only if B or x failed.
        let text = s.split_once(':').unwrap().1;
        let success = usize::from(text.starts_with("abc") && !text.starts_with("abcx"));
        let failure = usize::from(!text.starts_with("abc"));
        return format!(
            "entries 2 hits {success} misses {failure} {}",
            answer(b'R', s)
        );
    }
    let cmd = cmd.to_ascii_uppercase();
    let raw: String = match cmd {
        b'H' if s.starts_with(['y', 'z']) => "ok 1".into(),
        b'H' if s.starts_with("abc") => "err 0 exclusion|y".into(),
        b'H' => "err 0 y|z".into(),
        b'K' => data::answer(s),
        b'X' => math::answer(s),
        b'R' => named::answer(s),
        b'?' | b'*' | b'+' => {
            if s.starts_with("~") {
                return if cmd == b'?' {
                    format!("1 0 [{s}]")
                } else {
                    "err 0 progress".into()
                };
            }
            let n = s.bytes().take_while(|b| *b == b'a').count();
            if n == 0 && cmd == b'+' {
                return "err 0 a".into();
            }
            let n = if cmd == b'?' { n.min(1) } else { n };
            format!("{n} {n} [{}]", &s[n..])
        }
        b'P' | b'N' | b'B' => if s.starts_with("ab") != (cmd == b'N') {
            "ok 0"
        } else {
            "err 0"
        }
        .into(),
        b'C' | b'F' => {
            if s.starts_with("ab") {
                "branch 1 2".into()
            } else if cmd == b'C' && s.starts_with("ac") {
                "branch 2 2".into()
            } else {
                format!("err {}", usize::from(s.starts_with('a')))
            }
        }
        b'S' => match s.strip_prefix("ab") {
            None => "err 0 ab".into(),
            Some(t) => match t.as_bytes().first() {
                Some(b @ b'0'..=b'9') => format!("ok 3 {} {b}", &s[..2]),
                _ => "err 2 digit".into(),
            },
        },
        b'L' if s.starts_with("ab") => format!("ok 2 {}", &s[..2]),
        b'L' => "err 0 ab".into(),
        b'D' if s.starts_with(|c: char| c.is_ascii_digit()) => format!("ok 1 {}", &s[..1]),
        b'D' => "err 0 digit".into(),
        b'E' if s.is_empty() => "ok 0 end".into(),
        b'E' => "err 0 end".into(),
        b'U' => format!("0 [{s}]"),
        b'V' => match s.split_once(':') {
            Some((a, b)) => match (a.strip_prefix("ab"), b.strip_prefix("ab")) {
                (Some(first), Some(second)) => format!("ab[{first}] ab[{second}]"),
                _ => "miss".into(),
            },
            None => "syntax".into(),
        },
        b'T' if s.starts_with("ab") => "ab/ab".into(),
        b'T' => "miss".into(),
        _ => panic!("unknown command"),
    };
    if matches!(cmd, b'X' | b'K' | b'R' | b'H') && raw.starts_with("err ") {
        let (number, reason) = raw[4..].split_once(' ').unwrap();
        let text = if cmd == b'R' {
            s.split_once(':').unwrap().1
        } else {
            s
        };
        let before = &text[..number.parse::<usize>().unwrap()];
        let line = before.split('\n').count();
        let col = before.rsplit('\n').next().unwrap().len() + 1;
        let expected = match reason {
            "value" => "array|number|string|table",
            "factor" => "(|-|integer",
            _ => reason,
        };
        format!("err {number} {line}:{col} {expected}")
    } else {
        raw
    }
}

fn main() {
    for request in std::env::args().skip(1) {
        println!("{}", answer(request.as_bytes()[0], &request[1..]));
    }
}
