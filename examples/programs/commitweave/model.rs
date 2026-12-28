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

use std::collections::BTreeMap;
type Store = BTreeMap<String, Vec<u8>>;
type Paths = BTreeMap<String, String>;
fn save(store: &mut Store, tag: u8, payload: &[u8]) -> String {
    let bytes = frame(tag, payload);
    let key = sha(&bytes);
    store.insert(key.clone(), bytes);
    key
}
fn snapshot(store: &mut Store, paths: &Paths) -> String {
    // Assemble nodes bottom up. Each folder is inserted in its parent
    // only after we know its content name.
    let mut dirs = BTreeMap::<String, Paths>::new();
    dirs.insert(String::new(), Paths::new());
    for (path, key) in paths {
        let (parent, name) = path.rsplit_once('/').unwrap_or(("", path));
        if key.is_empty() {
            dirs.entry(path.clone()).or_default();
        } else {
            dirs.entry(parent.to_string())
                .or_default()
                .insert(name.to_string(), key.clone());
        }
    }
    loop {
        let (dir, items) = dirs.pop_last().unwrap();
        let mut payload = Vec::new();
        for (name, key) in items {
            payload.push(if name.ends_with('/') { b'T' } else { b'B' });
            payload.extend(name.trim_end_matches('/').as_bytes());
            payload.push(0);
            payload.extend(key.as_bytes());
        }
        let id = save(store, b'T', &payload);
        if dir.is_empty() {
            return id;
        }
        let (parent, name) = dir.rsplit_once('/').unwrap_or(("", &dir));
        dirs.entry(parent.to_string())
            .or_default()
            .insert(format!("{name}/"), id);
    }
}
fn expand(store: &Store, key: &str, prefix: &str, out: &mut Paths) {
    let b = &store[key];
    assert_eq!(b[0], b'T');
    if b.len() == 5 && !prefix.is_empty() {
        out.insert(prefix.trim_end_matches('/').to_string(), String::new());
    }
    let mut pos = 5;
    while pos < b.len() {
        let end = pos + 1 + b[pos + 1..].iter().position(|c| *c == 0).unwrap();
        let path = format!(
            "{}{}",
            prefix,
            std::str::from_utf8(&b[pos + 1..end]).unwrap()
        );
        let child = std::str::from_utf8(&b[end + 1..end + 41]).unwrap();
        if b[pos] == b'T' {
            expand(store, child, &format!("{path}/"), out);
        } else {
            out.insert(path, child.to_string());
        }
        pos = end + 41;
    }
}

fn main() {
    let mut paths = Paths::new();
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
        } else if let Some(args) = line.strip_prefix("add ") {
            let (path, value) = args.split_once(' ').unwrap();
            let id = save(&mut store, b'B', &unhex(value));
            paths.insert(path.to_owned(), id.clone());
            println!("add {path} {id}");
        } else if let Some(name) = line.strip_prefix("mkdir ") {
            paths.insert(name.to_owned(), String::new());
            println!("{line}");
        } else if let Some(name) = line.strip_prefix("rm ") {
            paths.retain(|k, _| k != name && !k.starts_with(&format!("{name}/")));
            println!("{line}");
        } else if line == "tree" {
            println!("tree {}", snapshot(&mut store, &paths));
        } else if let Some(root) = line.strip_prefix("walk ") {
            let mut leaves = Paths::new();
            expand(&store, root, "", &mut leaves);
            for (path, id) in leaves {
                if id.is_empty() {
                    println!("dir {path}");
                } else {
                    println!("file {path} {id}");
                }
            }
        } else {
            panic!("unexpected command {line}");
        }
    }
}
