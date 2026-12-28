fn answer(cmd: u8, s: &str) -> String {
    match cmd {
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
