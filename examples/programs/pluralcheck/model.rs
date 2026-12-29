// Rust witness. Each line is a command and two tab-separated templates.
use std::fmt::Write;
use std::io::{self, BufRead};

struct Name<'a>(&'a str);
impl<'a> From<&'a str> for Name<'a> {
    fn from(value: &'a str) -> Self { Self(value) }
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
        _ => panic!("unknown command {cmd}"),
    }
    Ok(out)
}

fn main() {
    for line in io::stdin().lock().lines() {
        let line = line.unwrap();
        let mut it = line.split('\t');
        let got = answer(it.next().unwrap(), it.next().unwrap(), it.next().unwrap());
        print!("{}.\n", got.unwrap_or_else(|e| e));
    }
}
