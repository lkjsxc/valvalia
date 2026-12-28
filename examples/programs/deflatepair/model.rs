// Independent bit vector. The model only needs to accept the test vocabulary.
use std::io::{self, BufRead};
fn bytes(s: &str) -> Vec<u8> {
    (0..s.len()/2).map(|i|u8::from_str_radix(&s[2*i..2*i+2],16).unwrap()).collect()
}
fn hex(d:&[u8])->String {
    if d.is_empty() { return "-".into() }
    d.iter().map(|b| format!("{b:02x}")).collect()
}
fn pack(bits:&[u8])->Vec<u8>{
    bits.chunks(8).map(|s| s.iter().rev().fold(0,|v,b| 2*v+b)).collect()
}
fn reference(w:&[&str])->String {
    let d=bytes(w[1]);
    match w[0] {
        "pack"=>{
            let mut bits=vec![];
            let mut rows=d.chunks_exact(3);
            for r in &mut rows {
                let word=u16::from_le_bytes([r[1],r[2]]);
                for i in 0..r[0] { bits.push(((word>>i)&1) as u8); }
            }
            format!("{} {} {}",hex(&pack(&bits)),bits.len(),hex(rows.remainder()))
        }
        "read"=>{
            let mut pos=0;
            let mut values=vec![];
            for width in bytes(w[2]) {
                let mut v=0u16;
                for i in 0..width {
                    if pos>=8*d.len() {return format!("err short {pos}")}
                    v |= ((d[pos/8]>>(pos%8)) as u16&1)<<i;
                    pos+=1;
                }
                values.extend(v.to_le_bytes());
            }
            format!("{} {pos}",hex(&values))
        }
        _=>panic!()
    }
}
fn main(){
    for line in io::stdin().lock().lines(){
        println!("{}",reference(&line.unwrap().split_whitespace().collect::<Vec<_>>()));
    }
}
