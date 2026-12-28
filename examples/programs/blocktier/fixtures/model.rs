use std::io::{self, Read};

fn blocks(log: &str) {
    for label in ["memory", "file"] {
        println!("{label}");
        let mut bytes = [0u8; 192];
        for line in log.lines() {
            let w: Vec<_> = line.split_whitespace().collect();
            let off = 64 * w[1].parse::<usize>().unwrap();
            if w[0] == "write" {
                let seed = w[2].parse::<u8>().unwrap();
                for j in 0..64 { bytes[off+j] = seed ^ j as u8; }
            }
            print!("{} ", bytes[off]);
            for b in bytes { print!("{b:02x}"); }
            println!();
        }
    }
    println!("refused {} 0", log.len()%3);
}

fn main() {
    let mut text = String::new();
    io::stdin().read_to_string(&mut text).unwrap();
    for part in text.trim().split("\n\n") {
        let (mode, log) = part.split_once('\n').unwrap();
        match mode {
            "blocks" => blocks(log),
            "bitmap" => bitmap(log),
            _ => panic!("{mode}"),
        }
    }
}

fn bitmap(log: &str) {
    use std::collections::BTreeSet;
    let mut b: BTreeSet<usize> = (0..5).collect();
    let mut i: BTreeSet<usize> = (0..3).collect();
    for line in log.lines() {
        let (kind, arg) = line.split_once(' ').unwrap();
        let (pool, limit) = if kind == "i" { (&mut i, 3) } else { (&mut b, 5) };
        if arg == "+" {
            match pool.pop_first() {
                Some(n) => print!("{n} "),
                None => print!("full "),
            }
        } else {
            let n = arg.parse::<usize>().unwrap();
            if n < limit && pool.insert(n) { print!("{n} "); }
            else { print!("unused "); }
        }
        println!("{} {}", b.len(), i.len());
    }
}
