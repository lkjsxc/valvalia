mod data;
mod math;
mod named;
fn answer(cmd: u8, s: &str) -> String {
    match cmd {
        b'K' => data::answer(s),
        b'X' => math::answer(s),
        b'R' => named::answer(s),
        b'?' | b'*' | b'+' => {
            if s.starts_with("~") {
                return if cmd == b'?' { format!("1 0 [{s}]") } else { "err 0 progress".into() };
            }
            let n = s.bytes().take_while(|b| *b == b'a').count();
            if n == 0 && cmd == b'+' { return "err 0 a".into(); }
            let n = if cmd == b'?' { n.min(1) } else { n };
            format!("{n} {n} [{}]", &s[n..])
        },
        b'P' | b'N' | b'B' => {
            if s.starts_with("ab") != (cmd == b'N') { "ok 0" } else { "err 0" }.into()
        },
        b'C' | b'F' => {
            if s.starts_with("ab") { "branch 1 2".into() }
            else if cmd == b'C' && s.starts_with("ac") { "branch 2 2".into() }
            else { format!("err {}", usize::from(s.starts_with('a'))) }
        },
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
        b'T' if s.starts_with("ab") => "ab/ab".into(),
        b'T' => "miss".into(),
        _ => panic!("unknown command"),
    }
}

fn main() {
    for request in std::env::args().skip(1) {
        println!("{}", answer(request.as_bytes()[0], &request[1..]));
    }
}
