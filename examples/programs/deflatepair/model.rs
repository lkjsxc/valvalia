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
        "store"=>{
            let mut out=vec![];
            let mut rest=&d[..];
            loop {
                let n=rest.len().min(65535) as u16;
                out.push((rest.len()<=65535) as u8);
                out.extend(n.to_le_bytes());
                out.extend((!n).to_le_bytes());
                out.extend(&rest[..n as usize]);
                rest=&rest[n as usize..];
                if rest.is_empty(){break}
            }
            hex(&out)
        }
        "unstore"=>{
            let mut out=vec![];
            let mut i=0;
            loop {
                let n=u16::from_le_bytes([d[i+1],d[i+2]]);
                if !n!=u16::from_le_bytes([d[i+3],d[i+4]]) {
                    return format!("err complement {}",8*(i+3))
                }
                out.extend(&d[i+5..i+5+n as usize]);
                let last=d[i]&1!=0;
                i+=5+n as usize;
                if last{break}
            }
            hex(&out)
        }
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
            format!("{} {pos} {}",hex(&values),hex(&d[(pos+7)/8..]))
        }
        "matches"=>hex(&trace(&tokens(&d))),
        "expand"=>{
            let mut out=d;
            let (n,dist):(usize,usize)=(w[2].parse().unwrap(),w[3].parse().unwrap());
            if dist==0||dist>out.len().min(32768){return format!("err distance {}",out.len())}
            for _ in 0..n {out.push(out[out.len()-dist])}
            hex(&out)
        }
        _=>panic!()
    }
}
fn main(){
    for line in io::stdin().lock().lines(){
        println!("{}",reference(&line.unwrap().split_whitespace().collect::<Vec<_>>()));
    }
}

fn tokens(d:&[u8])->Vec<(usize,usize)>{
    let hash=|i:usize| (289*d[i] as usize+17*d[i+1] as usize+d[i+2] as usize)%4096;
    let mut result=vec![];
    let mut i=0;
    while i<d.len(){
        let mut best=(d[i] as usize,0);
        if i+3<=d.len(){
            for j in (i.saturating_sub(32768)..i).rev().filter(|&j|hash(j)==hash(i)).take(64){
                let n=d[i..].iter().zip(&d[j..]).take(258).take_while(|(a,b)|a==b).count();
                if n>=3 && (best.1==0 || n>best.0) { best=(n,i-j); }
            }
        }
        result.push(best);
        i+=if best.1==0 {1}else{best.0};
    }
    result
}
fn trace(ts:&[(usize,usize)])->Vec<u8>{
    ts.iter().flat_map(|&(v,d)|[v as u16,d as u16]).flat_map(u16::to_le_bytes).collect()
}
