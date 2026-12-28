use std::io::{self, BufRead};

fn probes() -> Result<(), &'static str> {
    let mut lines = io::stdin().lock().lines().map(Result::unwrap);
    while let Some(line) = lines.next() {
        let words: Vec<_> = line.split(' ').collect();
        let ["probe", id, raw] = words[..] else { return Err("syntax") };
        let bytes = if raw == "-" { "" } else { raw };
        if bytes.len() % 2 != 0 || !bytes.bytes().all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase()) {
            return Err("hex");
        }
        let data: Vec<_> = (0..bytes.len()).step_by(2)
            .map(|i| u8::from_str_radix(&bytes[i..i+2], 16).unwrap()).collect();
        println!("ask {id} 0 0 {}", hex(&data));
        let reply = lines.next().ok_or("eof")?;
        let fields: Vec<_> = reply.split(' ').collect();
        if fields[1..4] != [id,"0","0"] { return Err("identity"); }
        let state = match &fields[4..] {
            ["fail", s] if s.len() == 1 && s.as_bytes()[0].is_ascii_uppercase() => "start",
            ["pass"] | ["invalid"] => "skip",
            _ => return Err("verdict"),
        };
        println!("{state} {id} {}", fields[4..].join(" "));
    }
    Ok(())
}

fn hex(data: &[u8]) -> String {
    if data.is_empty() { return "-".into() }
    data.iter().map(|b| format!("{b:02x}")).collect()
}

fn main() {
    if let Err(error) = probes() { println!("error {error}"); }
}
