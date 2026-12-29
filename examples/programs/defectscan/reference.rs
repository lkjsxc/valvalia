use std::io::{self, BufRead};

fn runs(y: usize, line: &[u8]) {
    print!("runs {y}");
    let mut start = None;
    for (x, &b) in line.iter().chain([&b'.']).enumerate() {
        if b == b'#' {
            start.get_or_insert(x);
        } else if let Some(left) = start.take() {
            print!(" {left}-{x}");
        }
    }
    println!();
}

fn main() {
    let mut lines = io::stdin().lock().lines().map(Result::unwrap);
    while let Some(header) = lines.next() {
        let width: usize = header.split_whitespace().next().unwrap().parse().unwrap();
        for (row, line) in lines.by_ref().enumerate() {
            if line == "end" {
                println!("end");
                break;
            }
            assert_eq!(line.len(), width);
            runs(row, line.as_bytes());
        }
    }
}
