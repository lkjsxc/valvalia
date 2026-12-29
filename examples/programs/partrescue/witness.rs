// Standalone comparison for well-formed commands, using only the Rust library.
use std::io::{self, BufRead};

fn decode(s: &str) -> Vec<u8> {
    if s == "-" { return vec![]; }
    (0..s.len()).step_by(2)
        .map(|i| u8::from_str_radix(&s[i..i+2],16).unwrap()).collect()
}

fn hex(bytes: &[u8]) -> String {
    if bytes.is_empty() { return "-".into(); }
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

fn pack(cols: usize, width: usize, mut data: Vec<u8>) {
    let len = data.len();
    let rows = len.div_ceil(cols * width);
    data.resize(rows * cols * width, 0);
    println!("G {rows} {cols} {width} {len}");
    let mut file = vec![];
    for (i, block) in data.chunks_exact(width).enumerate() {
        let word = hex(block);
        println!("D {} {} {word}", i / cols, i % cols);
        file.extend(decode(&word));
    }
    file.truncate(len);
    assert_eq!(file, data[..len]);
    for (kind, count) in [('R',rows),('C',cols)] {
        for line in 0..count {
            let blocks = data.chunks_exact(width).enumerate().filter(|(i,_)| {
                if kind == 'R' { i / cols == line } else { i % cols == line }
            });
            let mut sum = vec![0; width];
            for (_, block) in blocks {
                for (byte, add) in sum.iter_mut().zip(block) { *byte ^= add; }
            }
            println!("{kind} {line} {}",hex(&sum));
        }
    }
    println!(".");
}

fn main() {
    for line in io::stdin().lock().lines() {
        let line = line.unwrap();
        let words: Vec<_> = line.split_whitespace().collect();
        assert_eq!(words[0], "P");
        pack(words[1].parse().unwrap(), words[2].parse().unwrap(), decode(words[3]));
    }
}
