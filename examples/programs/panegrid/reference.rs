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
    for a in &log { if a[0] == 4 { decode(a); } }
}
fn decode(a: &[usize]) {
    let bytes: Vec<_> = a[2..].iter().map(|&n| n as u8).collect();
    let n = std::str::from_utf8(&bytes).err().map_or(bytes.len(), |e| e.valid_up_to());
    print!("D");
    for c in std::str::from_utf8(&bytes[..n]).unwrap().chars() {
        match c {
            '\t' => print!(" TAB"), '\r' => print!(" CR"), '\n' => print!(" LF"),
            _ => print!(" {}",c as u32)
        }
    }
    if n!=bytes.len() {print!(" !{n}");}
    println!();
}
