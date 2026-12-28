use std::io::{self, Read};
fn cells<const SIZE: usize>(log: &[Vec<usize>]) {
    let mut flat = [0u64; SIZE];
    let w = SIZE/2;
    let mut cursor = 0;
    for a in log {
        match a[0] {
            1 => cursor = a[1].min(w-1) + w*a[2].min(1),
            2 => {
                flat[cursor] = a[1] as u64 + (a[2] as u64)*(1<<48);
                if cursor%w != w-1 { cursor += 1; }
            }
            3 => flat[cursor..(cursor+a[1]).min((cursor/w+1)*w)].fill(0),
            _ => continue
        }
        print!("C {} {}",cursor%w,cursor/w);
        for c in flat {print!(" {c}");}
        println!();
    }
}
fn main() {
    let mut text = String::new();
    io::stdin().read_to_string(&mut text).unwrap();
    let log: Vec<Vec<usize>> = text.lines().map(|l|l.split_whitespace().map(|s|s.parse().unwrap()).collect()).collect();
    cells::<8>(&log);
    cells::<16>(&log);
}
