// Independent fixture witness. Use the system SHA-1 implementation.
use std::io::{self, BufRead};
#[link(name = "crypto")]
extern "C" {
    fn SHA1(p: *const u8, n: usize, out: *mut u8) -> *mut u8;
}
fn sha(data: &[u8]) -> String {
    let mut out = [0; 20];
    unsafe {
        SHA1(data.as_ptr(), data.len(), out.as_mut_ptr());
    }
    hex(&out)
}
fn hex(data: &[u8]) -> String {
    data.iter().map(|b| format!("{b:02x}")).collect()
}
fn unhex(s: &str) -> Vec<u8> {
    (0..s.len())
        .step_by(2)
        .map(|i| u8::from_str_radix(&s[i..i + 2], 16).unwrap())
        .collect()
}
fn frame(tag: u8, body: &[u8]) -> Vec<u8> {
    [&[tag][..], &(body.len() as u32).to_be_bytes(), body].concat()
}
type Problem = (&'static str, usize);
fn id(b: &[u8], at: usize) -> Result<usize, Problem> {
    let name = b.get(at..at + 40).ok_or(("short", at))?;
    if let Some(i) = name
        .iter()
        .position(|c| !matches!(c, b'0'..=b'9' | b'a'..=b'f'))
    {
        return Err(("hex", at + i));
    }
    Ok(at + 40)
}
fn decode(b: &[u8]) -> Result<Vec<u8>, Problem> {
    let tag = *b.first().ok_or(("short", 0))?;
    let len = u32::from_be_bytes(b.get(1..5).ok_or(("short", 1))?.try_into().unwrap());
    if len as usize != b.len() - 5 {
        return Err(("length", 1));
    }
    match tag {
        b'B' => (),
        b'C' => {
            id(b, 5)?;
            b.get(45..53).ok_or(("short", 45))?;
            for i in 0..*b.get(53).ok_or(("short", 53))? {
                id(b, 54 + i as usize * 40)?;
            }
        }
        b'T' => {
            let mut prev = vec![];
            let mut pos = 5;
            while pos < b.len() {
                let tag = b[pos];
                if !matches!(tag, b'B' | b'T') {
                    return Err(("kind", pos));
                }
                pos += 1;
                let end = b[pos..].iter().position(|c| *c == 0).ok_or(("nul", pos))?;
                let label = &b[pos..pos + end];
                if matches!(label, b"" | b"." | b"..")
                    || label.iter().any(|c| !c.is_ascii_graphic() || *c == 47)
                {
                    return Err(("label", pos));
                }
                let mut key = label.to_owned();
                if tag == b'T' {
                    key.push(47)
                }
                let next = id(b, pos + label.len() + 1)?;
                if key <= prev {
                    return Err(("order", pos));
                }
                prev = key;
                pos = next;
            }
        }
        _ => return Err(("tag", 0)),
    }
    Ok(frame(tag, &b[5..]))
}

fn main() {
    let mut store = std::collections::BTreeMap::<String, Vec<u8>>::new();
    for line in io::stdin().lock().lines() {
        let line = line.unwrap();
        if let Some(data) = line.strip_prefix("record ") {
            match decode(&unhex(data)) {
                Ok(b) => println!("record {} {}", sha(&b), hex(&b)),
                Err((code, at)) => println!("error {code} {at}"),
            }
        } else if let Some(data) = line.strip_prefix("put ") {
            let raw = decode(&unhex(data)).unwrap();
            let key = sha(&raw);
            println!("put {key}");
            if let Some(old) = store.insert(key, raw.clone()) {
                assert_eq!(old, raw);
            }
        } else if let Some(key) = line.strip_prefix("read ") {
            println!("read {key} {}", hex(&store[key]));
        } else if line == "list" {
            for key in store.keys() {
                println!("loose {key}");
            }
        } else {
            panic!("unexpected command {line}");
        }
    }
}
