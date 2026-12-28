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

fn fields(raw: &[u8]) -> (u64, Vec<&str>, &str) {
    assert_eq!(raw[0], b'C');
    let stamp = u64::from_be_bytes(raw[45..53].try_into().unwrap());
    let end = 54 + raw[53] as usize * 40;
    let parents = raw[54..end]
        .chunks_exact(40)
        .map(|s| std::str::from_utf8(s).unwrap())
        .collect();
    (stamp, parents, std::str::from_utf8(&raw[end..]).unwrap())
}
fn selected(store: &Store, id: &str, path: &str) -> Paths {
    let root = std::str::from_utf8(&store[id][5..45]).unwrap();
    let mut leaves = Paths::new();
    expand(store, root, "", &mut leaves);
    leaves.retain(|p, _| p == path || p.starts_with(&format!("{path}/")));
    leaves
}
fn history(store: &Store, start: &str, path: &str) -> String {
    use std::fmt::Write;
    let mut out = String::new();
    let mut pending = vec![start];
    let mut reachable = std::collections::BTreeSet::new();
    let mut matches = vec![];
    while let Some(id) = pending.pop() {
        if !reachable.insert(id) {
            continue;
        }
        let (ts, parents, message) = fields(&store[id]);
        if path.is_empty()
            || selected(store, id, path)
                != parents
                    .first()
                    .map(|p| selected(store, p, path))
                    .unwrap_or_default()
        {
            matches.push((ts, id, message));
        }
        pending.extend(parents);
    }
    matches.sort_unstable();
    for (ts, name, message) in matches.iter().rev() {
        writeln!(out, "log {ts} {name} {message}").unwrap();
    }
    writeln!(out, "end {}", matches.len()).unwrap();
    out
}

// Independently flatten both complete graphs into path->tree name maps.
// Unequal directory names at the same path identify the objects a cold
// simultaneous walk must fetch. Deduplicate those names globally.
fn tree_names(store: &Store, key: &str, prefix: &str, out: &mut Paths) {
    out.insert(prefix.to_owned(), key.to_owned());
    let mut body = &store[key][5..];
    while !body.is_empty() {
        let end = body.iter().position(|b| *b == 0).unwrap();
        if body[0] == b'T' {
            let label = std::str::from_utf8(&body[1..end]).unwrap();
            let name = std::str::from_utf8(&body[end + 1..end + 41]).unwrap();
            tree_names(store, name, &format!("{prefix}{label}/"), out);
        }
        body = &body[end + 41..];
    }
}
fn diff_maps(store: &Store, commit: &str) -> (Paths, Paths) {
    let root = std::str::from_utf8(&store[commit][5..45]).unwrap();
    let mut dirs = Paths::new();
    tree_names(store, root, "", &mut dirs);
    let mut files = Paths::new();
    expand(store, root, "", &mut files);
    let leaves = files
        .into_iter()
        .map(|(name, id)| {
            if id.is_empty() {
                (format!("{name}/"), id)
            } else {
                (name, id)
            }
        })
        .collect();
    (dirs, leaves)
}
fn diff(store: &Store, a: &str, b: &str) {
    use std::collections::BTreeSet;
    let (a_dirs, left) = diff_maps(store, a);
    let (b_dirs, right) = diff_maps(store, b);
    let mut loaded = BTreeSet::new();
    for (p, id) in &a_dirs {
        if Some(id) != b_dirs.get(p) {
            loaded.insert(id);
        }
    }
    for (p, id) in &b_dirs {
        if Some(id) != a_dirs.get(p) {
            loaded.insert(id);
        }
    }
    for path in left.keys().chain(right.keys()).collect::<BTreeSet<_>>() {
        match (left.get(path), right.get(path)) {
            (None, Some(_)) => println!("A {path}"),
            (Some(_), None) => println!("D {path}"),
            (Some(x), Some(y)) if x != y => println!("M {path}"),
            _ => (),
        }
    }
    println!("loaded {}", loaded.len());
}

// Compute shortest distance directly on the edit graph, keeping the whole
// cost matrix. Diagonals are legal only for equal lines.
fn lines(a: &[u8], b: &[u8]) {
    let split = |c: &u8| *c == 10;
    let x: Vec<_> = a.split_inclusive(split).collect();
    let y: Vec<_> = b.split_inclusive(split).collect();
    let (n, m) = (x.len(), y.len());
    let mut d = vec![vec![0; m + 1]; n + 1];
    for i in (0..=n).rev() {
        for j in (0..=m).rev() {
            d[i][j] = if i == n {
                m - j
            } else if j == m {
                n - i
            } else if x[i] == y[j] {
                d[i + 1][j + 1]
            } else {
                1 + d[i + 1][j].min(d[i][j + 1])
            };
        }
    }
    let (mut i, mut j) = (0, 0);
    let mut result = Vec::<u8>::new();
    while i < n || j < m {
        if i < n && j < m && x[i] == y[j] {
            result.extend(x[i]);
            println!("={}", hex(x[i]));
            i += 1;
            j += 1;
        } else if i < n && d[i][j] == d[i + 1][j] + 1 {
            println!("-{}", hex(x[i]));
            i += 1;
        } else {
            result.extend(y[j]);
            println!("+{}", hex(y[j]));
            j += 1;
        }
    }
    assert_eq!(result, b);
    println!("edits {} {}", d[0][0], hex(&result));
}

fn number(n: usize) -> [u8; 4] {
    u32::try_from(n).unwrap().to_be_bytes()
}
fn delta(base: &[u8], target: &[u8]) -> Vec<u8> {
    let mut out = number(target.len()).to_vec();
    let mut pending = Vec::<u8>::new();
    let flush = |data: &mut Vec<u8>, out: &mut Vec<u8>| {
        if !data.is_empty() {
            out.push(b'I');
            out.extend(number(data.len()));
            out.append(data);
        }
    };
    let mut rest = target;
    while !rest.is_empty() {
        if rest.len() >= 10 {
            if let Some(pos) = base.windows(10).position(|w| w[..4] == rest[..4]) {
                let length = base[pos..]
                    .iter()
                    .zip(rest)
                    .take_while(|(a, b)| a == b)
                    .count();
                if length >= 10 {
                    flush(&mut pending, &mut out);
                    out.push(b'C');
                    out.extend(number(pos));
                    out.extend(number(length));
                    rest = &rest[length..];
                    continue;
                }
            }
        }
        pending.push(rest[0]);
        rest = &rest[1..];
    }
    flush(&mut pending, &mut out);
    out
}
fn word(bytes: &[u8], at: usize) -> Result<usize, Problem> {
    Ok(u32::from_be_bytes(
        bytes
            .get(at..at + 4)
            .ok_or(("short", at))?
            .try_into()
            .unwrap(),
    ) as usize)
}
fn patch(base: &[u8], cmd: &[u8]) -> Result<Vec<u8>, Problem> {
    let len = word(cmd, 0)?;
    if len > 1 << 24 {
        return Err(("delta-limit", 0));
    }
    let mut pos = 4;
    let mut result = vec![];
    while pos < cmd.len() {
        let at = pos;
        let tag = cmd[pos];
        pos += 1;
        let (n, bytes) = match tag {
            b'C' => {
                let start = word(cmd, pos)?;
                let n = word(cmd, pos + 4)?;
                pos += 8;
                (n, base.get(start..start + n).ok_or(("outside", at))?)
            }
            b'I' => {
                let n = word(cmd, pos)?;
                pos += 4;
                if n + result.len() > len {
                    return Err(("output", at));
                }
                let bytes = cmd.get(pos..pos + n).ok_or(("short", pos))?;
                pos += n;
                (n, bytes)
            }
            _ => return Err(("opcode", at)),
        };
        if n == 0 {
            return Err(("empty-op", at));
        }
        if result.len() + n > len {
            return Err(("output", at));
        }
        result.extend_from_slice(bytes);
    }
    if result.len() != len {
        return Err(("incomplete", pos));
    }
    Ok(result)
}

fn pack(store: &Store, verbose: bool) -> (Vec<u8>, String) {
    use std::fmt::Write;
    let mut index = b"CWP1".to_vec();
    let mut payloads = Vec::new();
    index.extend(number(store.len()));
    let mut reports = String::new();
    let mut depths = Vec::<usize>::new();
    let mut previous = None;
    let mut count = 0;
    for (rank, (name, bytes)) in store.iter().enumerate() {
        assert_eq!(sha(bytes), *name);
        let (mut base, mut depth) = (u32::MAX as usize, 0);
        let mut payload = bytes.clone();
        if bytes[0] == b'B' {
            if let Some((prev, old)) = previous {
                if count % 5 != 0 && bytes.len() > 13 {
                    let candidate = delta(old, bytes);
                    if candidate.len() < bytes.len() {
                        if verbose {
                            assert_eq!(patch(old, &candidate).unwrap(), *bytes);
                        }
                        payload = candidate;
                        base = prev;
                        depth = depths[prev] + 1;
                    }
                }
            }
            previous = Some((rank, bytes.as_slice()));
            count += 1;
        }
        let offset = 8 + 52 * store.len() + payloads.len();
        index.extend(name.as_bytes());
        index.extend(number(offset));
        index.extend(number(payload.len()));
        index.extend(number(base));
        if verbose {
            writeln!(reports, "index {name} {offset} {} {depth}", payload.len()).unwrap();
        }
        payloads.extend(payload);
        depths.push(depth);
    }
    writeln!(
        reports,
        "pack {} {} {}",
        store.len(),
        depths.iter().filter(|d| **d > 0).count(),
        depths.iter().max().unwrap_or(&0)
    )
    .unwrap();
    index.extend(payloads);
    (index, reports)
}

fn write_loose(root: &std::path::Path, store: &Store, id: &str) {
    use std::io::Write;
    let dir = root.join(&id[..2]);
    if let Err(e) = std::fs::create_dir(&dir) {
        assert_eq!(e.kind(), std::io::ErrorKind::AlreadyExists);
    }
    let mut f = std::fs::File::create_new(dir.join(&id[2..])).unwrap();
    f.write_all(&store[id]).unwrap();
}

fn speed(root: &std::path::Path) {
    use std::time::Instant;
    let script = std::io::read_to_string(io::stdin()).unwrap();
    let mut store = Store::new();
    let mut work = Paths::new();
    let mut tip = String::new();
    let start = Instant::now();
    for line in script.lines() {
        if let Some(data) = line.strip_prefix("add ") {
            let (path, bytes) = data.split_once(' ').unwrap();
            let id = save(&mut store, b'B', &unhex(bytes));
            write_loose(root, &store, &id);
            work.insert(path.to_owned(), id);
        } else {
            let mut parts = line.strip_prefix("commit ").unwrap().splitn(3, ' ');
            let time = parts.next().unwrap().parse::<u64>().unwrap();
            assert_eq!(parts.next().unwrap(), "-");
            let tree = snapshot(&mut store, &work);
            write_loose(root, &store, &tree);
            let mut data = tree.as_bytes().to_vec();
            data.extend(time.to_be_bytes());
            data.push((!tip.is_empty()) as u8);
            data.extend(tip.as_bytes());
            data.extend(parts.next().unwrap().as_bytes());
            tip = save(&mut store, b'C', &data);
            write_loose(root, &store, &tip);
        }
    }
    println!("commits {}", start.elapsed().as_nanos());
    let start = Instant::now();
    let log = history(&store, &tip, "");
    println!("history {}", start.elapsed().as_nanos());
    let start = Instant::now();
    let (data, _) = pack(&store, false);
    std::fs::write(root.join("objects.cwp"), data).unwrap();
    println!("repack {}", start.elapsed().as_nanos());
    print!("{log}");
}

fn main() {
    if let Some(root) = std::env::args().nth(1) {
        return speed(std::path::Path::new(&root));
    }
    let mut paths = Paths::new();
    let mut head = String::from("main");
    let mut refs = BTreeMap::<String, String>::new();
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
            let (path, value) = args.split_once(' ').unwrap_or((args, ""));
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
        } else if let Some(name) = line.strip_prefix("branch ") {
            let id = refs[&head].clone();
            println!("branch {name} {id}");
            refs.insert(name.to_owned(), id);
        } else if let Some(name) = line.strip_prefix("checkout ") {
            let id = &refs[name];
            head = name.to_owned();
            let tree = std::str::from_utf8(&store[id][5..45]).unwrap();
            paths.clear();
            expand(&store, tree, "", &mut paths);
            println!("checkout {name} {id} {tree}");
        } else if line == "refs" {
            println!("head {head}");
            for (name, key) in &refs {
                println!("ref {name} {key}");
            }
        } else if let Some(args) = line.strip_prefix("commit ") {
            let mut parts = args.splitn(3, ' ');
            let time = parts.next().unwrap().parse::<u64>().unwrap();
            let second = parts.next().unwrap();
            let message = parts.next().unwrap();
            let root = snapshot(&mut store, &paths);
            let mut body = root.as_bytes().to_vec();
            body.extend(time.to_be_bytes());
            body.push(refs.contains_key(&head) as u8 + (second != "-") as u8);
            if let Some(prev) = refs.get(&head) {
                body.extend(prev.as_bytes());
            }
            if second != "-" {
                body.extend(refs[second].as_bytes());
            }
            body.extend(message.as_bytes());
            let key = save(&mut store, b'C', &body);
            println!("commit {head} {key} {root}");
            refs.insert(head.clone(), key);
        } else if line == "log" || line.starts_with("log ") {
            print!(
                "{}",
                history(
                    &store,
                    &refs[&head],
                    line.strip_prefix("log ").unwrap_or(""),
                )
            );
        } else if let Some(args) = line.strip_prefix("diff ") {
            let (a, b) = args.split_once(' ').unwrap();
            diff(&store, &refs[a], &refs[b]);
        } else if let Some(args) = line.strip_prefix("lines ") {
            let (a, b) = args.split_once(' ').unwrap();
            lines(&store[&paths[a]][5..], &store[&paths[b]][5..]);
        } else if let Some(args) = line.strip_prefix("delta ") {
            let (a, b) = args.split_once(' ').unwrap();
            let (base, target) = (&store[&paths[a]][5..], &store[&paths[b]][5..]);
            let stream = delta(base, target);
            let rebuilt = patch(base, &stream).unwrap();
            assert_eq!(rebuilt, target);
            println!("delta {} {}", hex(&stream), hex(&rebuilt));
        } else if let Some(args) = line.strip_prefix("apply ") {
            let (a, stream) = args.split_once(' ').unwrap();
            match patch(&store[&paths[a]][5..], &unhex(stream)) {
                Ok(result) => println!("apply {}", hex(&result)),
                Err((code, pos)) => println!("error {code} {pos}"),
            }
        } else if line == "pack" {
            let (_, report) = pack(&store, true);
            print!("{report}");
        } else if let Some(key) = line.strip_prefix("get ") {
            println!("get {key} {}", hex(&store[key]));
        } else {
            panic!("unexpected command {line}");
        }
    }
}
