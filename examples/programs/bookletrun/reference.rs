use std::io::{self, Read};

type Error = (usize, &'static str);

fn process(line: &str) -> Result<String, Error> {
    let mut fields = line.split_whitespace();
    let name = fields.next().ok_or((1, "missing"))?;
    if !matches!(name, "plan" | "replay") {
        return Err((1, "mode"));
    }
    let mut values = [0usize; 5];
    for (i, limit) in [1_000_000_000, 1024, 8, 64, 128].into_iter().enumerate() {
        let pos = i + 2;
        let word = fields.next().ok_or((pos, "missing"))?;
        for b in word.bytes() {
            if !b.is_ascii_digit() { return Err((pos, "decimal")); }
            values[i] = 10 * values[i] + usize::from(b - b'0');
            if values[i] > limit { return Err((pos, "limit")); }
        }
        if values[i] == 0 { return Err((pos, "zero")); }
    }
    let [id, pages, copies, section, tray] = values;
    let keys = pages.div_ceil(4) * copies;
    if keys > 512 { return Err((4, "sheets")); }
    if fields.next().is_some() { return Err((7, "extra")); }
    Ok(format!("job {id} {name} {pages} {copies} {section} {tray} {keys}\n"))
}

fn main() {
    let mut data = String::new();
    io::stdin().read_to_string(&mut data).unwrap();
    for (i, line) in data.lines().enumerate() {
        match process(line) {
            Ok(text) => print!("{text}"),
            Err((pos, why)) => println!("error {} {pos} {why}", i + 1),
        }
    }
}
