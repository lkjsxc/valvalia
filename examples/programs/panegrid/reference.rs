use std::io::{self, Read};
fn cells<const SIZE: usize>(log: &[Vec<usize>]) {
    let mut flat = [0u64; SIZE];
    let w = SIZE/2;
    let mut cursor = 0;
    let mut last = None;
    for a in log {
        match a[0] {
            1 => { cursor = a[1].min(w-1) + w*a[2].min(1); last = cursor.checked_sub(1).filter(|_|cursor%w!=0); }
            2 => write_cell(&mut flat,w,&mut cursor,&mut last,a[1],a[2]),
            3 => for x in cursor..(cursor+a[1]).min((cursor/w+1)*w) { remove(&mut flat,x); },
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
const HEAD: u64 = 1<<42;
const TAIL: u64 = 1<<43;
fn remove(row: &mut [u64], x: usize) {
    if row[x]&HEAD!=0 { row[x+1]=0; }
    if row[x]&TAIL!=0 { row[x-1]=0; }
    row[x]=0;
}
fn write_cell(row: &mut [u64], w:usize, cursor:&mut usize, last:&mut Option<usize>, c:usize, style:usize) {
    let x=*cursor;
    let attr=(style as u64)<<48;
    match c {
        769|776 => {
            if let Some(mut i)=*last {
                if row[i]&TAIL!=0 { i-=1; }
                if row[i]!=0 { row[i]=(row[i]&!(((1<<21)-1)<<21))+(c as u64)*(1<<21); }
            }
        }
        30028|128578 if x%w==w-1 => (),
        _ => {
            remove(row,x);
            row[x]=attr+c as u64;
            let mut end=x;
            if matches!(c,30028|128578) {
                end+=1;
                remove(row,end);
                row[x]+=HEAD;
                row[end]=attr+TAIL;
            }
            *last=Some(end);
            *cursor=if end%w==w-1 {end} else {end+1};
        }
    }
}
