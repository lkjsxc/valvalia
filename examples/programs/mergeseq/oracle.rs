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

fn between(a: &[usize], b: &[usize], site: usize, tick: usize) -> Vec<usize> {
    let mut result = vec![];
    for i in 0.. {
        let x = a.get(i).copied().unwrap_or(0);
        let y = if result == b.get(..i).unwrap_or(&[]) {
            b.get(i).copied().unwrap_or(1<<30)
        } else { 1<<30 };
        if y > x+1 {
            result.extend([(x+y)/2, site+1, tick]);
            break;
        }
        result.push(x);
    }
    result
}

fn main() {
    let mut ids = vec![vec![]];
    for line in io::stdin().lock().lines() {
        let line = line.unwrap();
        let w: Vec<_> = line.split_whitespace().collect();
        match w[0] {
            "clock" => clock(&w),
            "id" => {
                let n: Vec<usize> = w[1..].iter().map(|s| s.parse().unwrap()).collect();
                let k = between(&ids[n[2]], &ids[n[3]], n[0], n[1]);
                let rank = ids[1..].iter().filter(|v| **v < k).count();
                println!("{} {}", k.iter().map(usize::to_string).collect::<Vec<_>>().join("."), rank);
                ids.push(k);
            }
            _ => unreachable!(),
        }
    }
}
