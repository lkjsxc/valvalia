use std::io::{self, Read};

fn blocks(log: &str) {
    for label in ["memory", "file"] {
        println!("{label}");
        let mut bytes = [0u8; 192];
        for line in log.lines() {
            let w: Vec<_> = line.split_whitespace().collect();
            let off = 64 * w[1].parse::<usize>().unwrap();
            if w[0] == "write" {
                let seed = w[2].parse::<u8>().unwrap();
                for j in 0..64 { bytes[off+j] = seed ^ j as u8; }
            }
            print!("{} ", bytes[off]);
            for b in bytes { print!("{b:02x}"); }
            println!();
        }
    }
    println!("refused {} 0", log.len()%3);
}

fn main() {
    let mut text = String::new();
    io::stdin().read_to_string(&mut text).unwrap();
    for part in text.trim().split("\n\n") {
        let (mode, log) = part.split_once('\n').unwrap();
        match mode {
            "blocks" => blocks(log),
            "bitmap" => bitmap(log),
            "inode" => inode(log),
            "extent" => extent(log),
            "directory" => directory(log),
            "paths" => paths(log),
            "journal" => journal(log),
            "cache" => cache(log),
            "verify" => verify(log),
            "audit" => audit(log),
            "benchmark" => benchmark(log),
            "parallel" => parallel(log),
            _ => panic!("{mode}"),
        }
    }
}

fn bitmap(log: &str) {
    use std::collections::BTreeSet;
    let mut b: BTreeSet<usize> = (0..5).collect();
    let mut i: BTreeSet<usize> = (0..3).collect();
    for line in log.lines() {
        let (kind, arg) = line.split_once(' ').unwrap();
        let (pool, limit) = if kind == "i" { (&mut i, 3) } else { (&mut b, 5) };
        if arg == "+" {
            match pool.pop_first() {
                Some(n) => print!("{n} "),
                None => print!("full "),
            }
        } else {
            let n = arg.parse::<usize>().unwrap();
            if n < limit && pool.insert(n) { print!("{n} "); }
            else { print!("unused "); }
        }
        println!("{} {}", b.len(), i.len());
    }
}

fn checksum(bytes: &[u8]) -> usize {
    bytes.iter().fold(1, |s,b| (257*s + usize::from(*b)) % 65521)
}
fn inode(log: &str) {
    for line in log.lines() {
        let w: Vec<_> = line.split_whitespace().collect();
        let mut b = [0u8;64];
        b[0] = if w[2]=="dir" {2} else {1};
        b[1] = w[0].parse().unwrap();
        b[2] = w[1].parse().unwrap();
        for i in [3,4] {
            b[2*i-2..2*i].copy_from_slice(&w[i].parse::<u16>().unwrap().to_le_bytes());
        }
        let sum = checksum(&b[..62]);
        b[62..].copy_from_slice(&(sum as u16).to_le_bytes());
        println!("{} {} {} {} {} {}", w[0],w[1],b[0]==2,w[3],w[4],sum);
        for bit in 0..512 {
            let mut bad = b;
            bad[bit/8] ^= 1<<(bit%8);
            print!("{}", (checksum(&bad[..62]) == u16::from_le_bytes([bad[62],bad[63]]) as usize) as u8);
        }
        println!();
    }
}

fn extent(log: &str) {
    let mut disk = std::collections::BTreeMap::new();
    for line in log.lines() {
        let w: Vec<usize> = line.split_whitespace().map(|v| v.parse().unwrap()).collect();
        for j in 0..w[2] { disk.insert(w[0]+j, w[1]+j); }
        let mut skip = 0;
        for (&s,&d) in &disk {
            if s < skip { continue; }
            let mut n = 1;
            while disk.get(&(s+n)) == Some(&(d+n)) { n+=1; }
            print!("{s}:{d}+{n} ");
            skip = s+n;
        }
        for k in 0..12 {
            match disk.get(&k) { Some(p)=>print!(" {p}"), None=>print!(" -") }
        }
        println!();
    }
}

fn directory(log: &str) {
    let mut slots = [None;4];
    let mut ids = std::collections::BTreeMap::new();
    for line in log.lines() {
        let w: Vec<_> = line.split_whitespace().collect();
        let a = w[1];
        let old = ids.get(a).copied();
        let pos = slots.iter().position(|v| *v == Some(a));
        match w[0] {
            "add" if old.is_some() => print!("exists"),
            "add" if ids.len()==4 => print!("dir-full"),
            "add" => {
                *slots.iter_mut().find(|s| s.is_none()).unwrap() = Some(a);
                ids.insert(a,w[2]);
                print!("{}", w[2]);
            }
            _ if old.is_none()=>print!("missing"),
            "rename" if ids.contains_key(w[2])=>print!("exists"),
            op=>{
                print!("{}",old.unwrap());
                if op!="lookup" {
                    ids.remove(a);
                    slots[pos.unwrap()]=None;
                    if op=="rename" {
                        slots[pos.unwrap()] = Some(w[2]);
                        ids.insert(w[2],old.unwrap());
                    }
                }
            }
        }
        for s in slots.iter().flatten() { print!(" {s}={}",ids[s]); }
        print!(" |");
        for name in ids.keys() { print!(" {name}"); }
        println!();
    }
}

fn paths(log: &str) {
    let names = [("",0),("a",1),("a/b",2),("a/file",3)];
    'line: for path in log.lines() {
        let mut stack = Vec::new();
        for (n,part) in path.split('/').filter(|p| !p.is_empty()).enumerate() {
            if stack.last() == Some(&"file") { println!("not-dir {n}"); continue 'line; }
            match part {
                "." => (),
                ".." => { stack.pop(); }
                p if p.len()>14 => { println!("name {n}"); continue 'line; }
                p => stack.push(p),
            }
            if !names.iter().any(|(s,_)| *s == stack.join("/")) {
                println!("missing {n}");
                continue 'line;
            }
        }
        println!("node {}",names.iter().find(|(s,_)| *s == stack.join("/")).unwrap().1);
    }
}

fn journal(log: &str) {
    let mut image = [0u8;192];
    let n = log.lines().count();
    for cut in 0..=n {
        if cut == n {
            for line in log.lines() {
                let (id,seed) = line.split_once(' ').unwrap();
                let off = id.parse::<usize>().unwrap() * 64;
                for j in 0..64 { image[off+j] = seed.parse::<u8>().unwrap() ^ j as u8; }
            }
        }
        print!("cut {cut} {} ",if cut==n {n} else {0});
        for b in image { print!("{b:02x}"); }
        println!();
    }
}

fn cache(log: &str) {
    let mut tags = [None;2];
    let mut pins = [0;8];
    let mut recent = [false;8];
    let mut dirty = [false;8];
    let mut values = [0;8];
    values[0] = 4;
    let mut hand = 0;
    for line in log.lines() {
        let (op,id) = line.split_once(' ').unwrap();
        let n = id.parse::<usize>().unwrap();
        if op == "unpin" { pins[n]-=1; continue; }
        if let Some(s) = tags.iter().position(|x| *x==Some(n)) {
            println!("hit {n} {s}");
        } else {
            println!("miss {n}");
            if tags.iter().all(|x| x.is_some_and(|i| pins[i]>0)) {
                println!("pinned");
                continue;
            }
            loop {
                let s = hand;
                hand = 1-hand;
                if let Some(old) = tags[s] {
                    if pins[old]>0 { continue; }
                    if recent[old] { recent[old]=false; continue; }
                    if dirty[old] { println!("back {old} {s}"); dirty[old]=false; }
                    println!("evict {old} {s}");
                }
                tags[s] = Some(n);
                println!("fill {n} {s}");
                break;
            }
        }
        recent[n] = true;
        if op=="write" { values[n]+=1; dirty[n]=true; }
        if op=="pin" { pins[n]+=1; }
        println!("value {}",values[n]);
        if op=="pair" { println!("pair held {}",values[n]); }
    }
    for (s,id) in tags.iter().enumerate() {
        if let Some(n) = *id {
            if dirty[n] { println!("back {n} {s}"); }
        }
    }
}

type Tree = std::collections::BTreeMap<String, Vec<u8>>;

fn tree(files: &Tree) {
    println!("tree");
    let mut rows=Vec::new();
    for (name,bytes) in files {
        if name.ends_with('/') { rows.push(name.clone()); continue; }
        let sum = bytes.iter().fold(2166136261u32, |s,b| (s^(*b as u32)).wrapping_mul(16777619));
        rows.push(format!("{name} {} {sum:08x}", bytes.len()));
    }
    rows.sort();
    for row in rows { println!("{row}"); }
}

fn verify(log: &str) {
    let mut v = Tree::new();
    let mut stable = vec![v.clone()];
    for line in log.lines() {
        let w: Vec<_> = line.split_whitespace().collect();
        match w[0] {
            "mkdir"=>{v.insert(format!("{}/",w[1]),vec![]);}
            "create"=>{v.insert(w[1].into(),vec![]);}
            "unlink"=>{v.remove(w[1]).unwrap();}
            "rename"=>{let f=v.remove(w[1]).unwrap(); v.insert(w[2].into(),f);}
            "write"=>{
                let f=v.get_mut(w[1]).unwrap();
                let i=w[2].parse::<usize>().unwrap();
                f.resize(f.len().max(i+w[3].len()),0);
                f[i..i+w[3].len()].copy_from_slice(w[3].as_bytes());
            }
            "read"=>{
                print!("read {} ",w[1]);
                for b in v[w[1]].iter().skip(w[2].parse().unwrap()).take(w[3].parse().unwrap()) {
                    print!("{b:02x}");
                }
                println!();
            }
            "sync"=>{stable.push(v.clone()); println!("sync {}",stable.len()-1); tree(&v);}
            "crash"=>{v=stable.last().unwrap().clone(); println!("crash {}",stable.len()-1); tree(&v);}
            _=>panic!("{line}"),
        }
    }
    tree(&v);
}

fn audit(log: &str) {
    let root = std::env::args().nth(1).unwrap();
    for name in log.lines() {
        println!("audit {name}");
        let mut raw = std::fs::read(std::path::Path::new(&root).join(name)).unwrap();
        assert_eq!(raw.len(),147*64);
        let record = &raw[49*64..51*64];
        if record[0] == 0x42 && checksum(&record[..126])+1 ==
           u16::from_le_bytes([record[126],record[127]]) as usize {
            let begin = record[3] as usize * 64;
            let copy = [&record[6..68],&record[4..6]].concat();
            raw[begin..begin+64].copy_from_slice(&copy);
        }
        let pages: Vec<_> = raw.chunks_exact(64).collect();
        let mut errors = Vec::new();
        let nodes = raw[4];
        let mask = u32::from_le_bytes(raw[9..13].try_into().unwrap());
        for (kind,stored,actual) in [("node",raw[8],nodes.count_zeros()),
                                     ("data",raw[13],mask.count_zeros())] {
            if stored as u32 != actual {
                errors.push(format!("{kind}-count {stored} {actual}"));
            }
        }
        let mut linked = std::collections::BTreeSet::from([0]);
        let mut used = [None;32];
        for id in 0..8 {
            if nodes & (1<<id) == 0 {continue;}
            let b = pages[id+1];
            if b[0] == 2 {
                for slot in pages[id+9].chunks(16) {
                    if slot[0] > 0 {linked.insert(slot[1] as usize);}
                }
            } else {
                for run in b[8..].chunks(3).take(b[3] as usize) {
                    for p in run[1]..run[1]+run[2] {
                        let owner=&mut used[p as usize];
                        if let Some(prior)=*owner {
                            errors.push(format!("double {p} {prior} {id}"));
                        } else {*owner=Some(id);}
                    }
                }
            }
        }
        for id in 0..8 {
            if nodes & (1<<id)!=0 && !linked.contains(&id) {
                errors.push(format!("orphan {id}"));
            }
        }
        for (i,owner) in used.iter().enumerate() {
            match (mask & (1<<i) != 0, owner) {
                (true,None)=>errors.push(format!("leak {i}")),
                (false,Some(n))=>errors.push(format!("unmarked {i} {n}")),
                _=>(),
            }
        }
        if errors.is_empty() {println!("ok");}
        for e in errors {println!("{e}");}
    }
}

fn fnv(bytes: &[u8]) -> u32 {
    bytes.iter().fold(2166136261u32, |s, b| (s ^ *b as u32).wrapping_mul(16777619))
}

fn benchmark(log: &str) {
    use std::fmt::Write;
    let count = log.strip_prefix("trace ").unwrap().parse::<usize>().unwrap();
    let mut data: Vec<_> = (0..16).flat_map(|id| (0..64).map(move |j| (id*13+j) as u8)).collect();
    let mut observed = Vec::new();
    let mut writes = 0;
    let mut slots = [None;3];
    let mut dirty = [false;16];
    let mut hot = [false;16];
    let mut hand = 0;
    for phase in 0..4 {
        let mut events = String::new();
        for i in 0..count {
            let id = match phase {
                0=>i%3, 1=>(7*i)%16, 2=>(5*i+3)%16, _ if i%8==0=>(i/8)%16, _=>i%2
            };
            let store = match phase {
                0|1=>i%4==0, 2=>i%4!=0, _=>i%3==0
            };
            if let Some(s) = slots.iter().position(|x| *x==Some(id)) {
                writeln!(events,"hit {id} {s}").unwrap();
            } else {
                writeln!(events,"miss {id}").unwrap();
                let s = loop {
                    let s = hand;
                    hand = (s+1)%3;
                    if let Some(old) = slots[s] {
                        if std::mem::take(&mut hot[old]) {continue;}
                        if std::mem::take(&mut dirty[old]) {
                            writeln!(events,"back {old} {s}").unwrap();
                        }
                        writeln!(events,"evict {old} {s}").unwrap();
                    }
                    break s;
                };
                writeln!(events,"fill {id} {s}").unwrap();
                slots[s]=Some(id);
            }
            hot[id]=true;
            let index = id*64+(i*11 + i/16 + phase)%64;
            if store {
                writes+=1;
                data[index]^=(1+i%251) as u8;
                dirty[id]=true;
            } else {
                observed.push(data[index]);
            }
        }
        for (s,tag) in slots.iter().enumerate() {
            if let Some(n) = tag {
                if std::mem::take(&mut dirty[*n]) {
                    writeln!(events,"back {n} {s}").unwrap();
                }
            }
        }
        println!("phase {phase} read {} write {writes} {:08x} {:08x}",
                 observed.len(), fnv(&observed), fnv(&data));
        println!("movements {} {:08x}", events.len(), fnv(events.as_bytes()));
    }
    for page in data.chunks(64) {
        for b in page {print!("{b:02x}");}
        println!();
    }
}

// Sequential specification. Evaluate the reader on the old map before
// modifying either file. No cache, disk layout or concurrency machinery.
fn parallel(log: &str) {
    let mut lines = log.lines();
    let pair: Vec<_> = lines.next().unwrap().split_whitespace().skip(1).collect();
    let mut files = Tree::new();
    for name in &pair {
        files.insert(name.to_string(), vec![b'.';64]);
    }
    let mut pending = Vec::new();
    let mut epoch = 1;
    for line in lines {
        let w: Vec<_> = line.split_whitespace().collect();
        if w[0] == "patch" {
            let nums: Vec<usize> = w[2..].iter().map(|s| s.parse().unwrap()).collect();
            pending.push((w[1], nums[0], nums[1], nums[2]));
            continue;
        }
        assert_eq!(line,"publish");
        let mut observations=Vec::new();
        for name in &pair {
            for &(path, start, len, _) in &pending {
                if *name != path {continue;}
                let bytes = &files[path];
                let mut offset = start;
                for _ in 0..len {
                    observations.push(bytes[offset]);
                    offset=(offset+17)%64;
                }
            }
        }
        println!("snapshot {epoch} {:08x} {:08x} {:08x}",
                 fnv(&files[pair[0]]),fnv(&files[pair[1]]),fnv(&observations));
        for &(name, start, len, seed) in &pending {
            let page = files.get_mut(name).unwrap();
            for i in 0..len {
                page[(start+17*i)%64] ^= (seed+31*i+i/64) as u8;
            }
        }
        for name in &pair {
            let changes: usize = pending.iter().filter(|p| p.0==*name).map(|p| p.2).sum();
            println!("writer {name} {changes} {:08x}",fnv(&files[*name]));
        }
        epoch+=1;
        pending.clear();
    }
    assert!(pending.is_empty());
    tree(&files);
}
