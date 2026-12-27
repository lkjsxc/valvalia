use avt::Terminal;
use std::io::{self, Read};

fn fresh() -> Terminal {
    Terminal::with_scrollback(8, 3, Some(4)).unwrap()
}

fn main() {
    let mut bytes = Vec::new();
    io::stdin().read_to_end(&mut bytes).unwrap();
    let mut t = fresh();
    for part in bytes.split_inclusive(|b| *b >= 0xfc) {
        let (&end, content) = part.split_last().unwrap();
        let text = std::str::from_utf8(if end >= 0xfc { content } else { part }).unwrap();
        if end == 0xfc {
            let (cols, rows) = text.split_once('x').unwrap();
            t.resize(cols.parse().unwrap(), rows.parse().unwrap());
        } else {
            // Keep the Rust parser continuous, including across valvalia parser restores.
            t.feed(text);
        }
        print!("{}", t.snapshot());
        if end == 0xfd {
            t = fresh();
        }
    }
}
