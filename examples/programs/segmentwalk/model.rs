use std::io::{self, Read};

fn header() {
    let mut bytes = vec![1u8, 1];
    bytes.extend(u32::MAX.wrapping_sub(1).to_le_bytes());
    bytes.extend(42u32.to_le_bytes());
    bytes.extend(256u16.to_le_bytes());
    bytes.extend(3u16.to_le_bytes());
    bytes.extend([0, 0]);
    bytes.extend(b"abc");
    let sum = |b: &[u8]| b[..14].iter().chain(&b[16..]).map(|&x| u16::from(x)).sum::<u16>();
    let check = sum(&bytes);
    bytes[14..16].copy_from_slice(&check.to_le_bytes());
    for b in &bytes {
        print!("{b} ");
    }
    println!("| {} {} {} {} {}", bytes[1],
        u32::from_le_bytes(bytes[2..6].try_into().unwrap()),
        u32::from_le_bytes(bytes[6..10].try_into().unwrap()),
        u16::from_le_bytes(bytes[10..12].try_into().unwrap()), bytes.len()-16);
    for i in 0..bytes.len()*8 {
        let mut copy = bytes.clone();
        copy[i/8] ^= 1 << (i%8);
        let invalid = copy[14..16] != sum(&copy).to_le_bytes();
        print!("{}", if invalid { 'x' } else { '!' });
    }
    println!();
}

fn main() {
    let mut script = String::new();
    io::stdin().read_to_string(&mut script).unwrap();
    for line in script.lines() {
        match line {
            "header" => header(),
            _ => panic!("{line}"),
        }
    }
}
