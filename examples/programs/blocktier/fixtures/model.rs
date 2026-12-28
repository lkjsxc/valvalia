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
            _ => panic!("{mode}"),
        }
    }
}
