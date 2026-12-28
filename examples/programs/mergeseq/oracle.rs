use std::io::{self, BufRead};

fn clock(w: &[&str]) {
    let v: Vec<usize> = w[1..].iter().map(|s| s.parse().unwrap()).collect();
    let pairs = v[..3].iter().zip(&v[3..]);
    let lt = pairs.clone().any(|(x,y)| x < y);
    let gt = pairs.clone().any(|(x,y)| x > y);
    let order = match (lt, gt) {
        (true,true) => "concurrent",
        (true,false) => "before",
        (false,true) => "after",
        _ => "equal",
    };
    print!("{order} {}", !lt);
    for (x,y) in pairs { print!(" {}", x.max(y)); }
    println!();
}

fn main() {
    for line in io::stdin().lock().lines() {
        let line = line.unwrap();
        let w: Vec<_> = line.split_whitespace().collect();
        match w[0] {
            "clock" => clock(&w),
            _ => unreachable!(),
        }
    }
}
