use std::io::{self, Read};

fn decode(raw: &str) -> String {
    let mut s = String::new();
    let mut chars = raw.chars();
    while let Some(c) = chars.next() {
        s.push(if c == '\\' {
            match chars.next().unwrap() {
                'n' => '\n',
                'r' => '\r',
                '\\' => '\\',
                _ => panic!("escape"),
            }
        } else { c });
    }
    s
}

fn escape(s: &str) -> String {
    s.replace('\\', "\\\\").replace('\n', "\\n").replace('\r', "\\r")
}

fn show(s: &str) -> String {
    format!("ok {} {} {} |{}", s.len(), s.chars().count(), s.matches('\n').count(), escape(s))
}

fn main() {
    let mut log = String::new();
    io::stdin().read_to_string(&mut log).unwrap();
    let mut s = String::new();
    for line in log.lines() {
        let (op, arg) = line.split_once(' ').unwrap();
        let t = decode(arg);
        match op {
            "split" => {
                let at: usize = arg.parse().unwrap();
                if at > s.len() { print!("outside "); }
                else if !s.is_char_boundary(at) { print!("continuation "); }
                else {
                    let (l, r) = s.split_at(at);
                    print!("parts {} {} |{}|{} ", l.len(), r.len(), escape(l), escape(r));
                }
            }
            "set" => s = t,
            "left" => s.insert_str(0, &t),
            "right" => s.push_str(&t),
            _ => panic!(),
        }
        println!("{}", show(&s));
    }
}
