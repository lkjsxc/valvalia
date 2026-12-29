use std::io::{self, BufRead};
type Answer<T> = Result<T, &'static str>;

fn num(s: &str) -> Answer<usize> {
    if s.len() > 4 || !s.bytes().all(|c| c.is_ascii_digit()) {
        return Err("number");
    }
    s.parse().map_err(|_| "number")
}

#[derive(Clone)]
struct Board {
    w: usize,
    h: usize,
    walls: Vec<bool>,
}
impl Board {
    fn read(a: &str, b: &str) -> Answer<Self> {
        let mut rows = vec![];
        let mut heights = vec![];
        for layer in [a, b] {
            let before = rows.len();
            if layer != "~" {
                for s in layer.split('/') {
                    if rows.len() - before >= 16 || s.len() > 16 {
                        return Err("size");
                    }
                    let s = if s == "-" { "" } else { s };
                    if s.contains(|c| c != '.' && c != '#') {
                        return Err("tile");
                    }
                    rows.push(s);
                }
            }
            heights.push(rows.len() - before);
        }
        let h = heights[0];
        if h == 0 || h != heights[1] {
            return Err("height");
        }
        let w = rows.iter().map(|s| s.len()).max().unwrap();
        if w == 0 {
            return Err("width");
        }
        if w * h > 64 {
            return Err("size");
        }
        let mut walls = vec![false; w * h * 2];
        for (i, s) in rows.iter().enumerate() {
            for (j, b) in s.bytes().enumerate() {
                walls[i * w + j] = b == b'#'
            }
        }
        Ok(Self { w, h, walls })
    }
    fn draw(&self) -> String {
        let mut s = format!("{}x{}", self.w, self.h);
        for (i, row) in self.walls.chunks(self.w).enumerate() {
            s.push(if i % self.h == 0 { ' ' } else { '/' });
            for &c in row {
                s.push(if c { '#' } else { '.' })
            }
        }
        s
    }
}
fn run(line: &str) -> Answer<String> {
    if line.len() > 4096 {
        return Err("length");
    }
    let f: Vec<_> = line.split_ascii_whitespace().collect();
    if f.len() < 3 {
        return Err("syntax");
    }
    let b = Board::read(f[1], f[2])?;
    if f[0] == "board" && f.len() == 3 {
        return Ok(b.draw());
    }
    if f[0] == "cell" && f.len() == 6 {
        let (z, y, x) = (num(f[3])?, num(f[4])?, num(f[5])?);
        if z >= 2 || y >= b.h || x >= b.w {
            return Err("outside");
        }
        let i = (z * b.h + y) * b.w + x;
        return Ok(format!("{} {}", i, if b.walls[i] { "#" } else { "." }));
    }
    if f.len() >= 4 && !matches!(f[0], "board" | "cell") {
        let mut nets = vec![];
        let mut owner = vec![0usize; b.walls.len()];
        for (i, entry) in f[3].split(',').enumerate() {
            if i == 8 {
                return Err("nets");
            }
            let v: Vec<_> = entry.split(':').collect();
            if v.len() != 3 {
                return Err("net");
            }
            let name = v[0];
            if name.is_empty() || name.len() > 8 || !name.bytes().all(|c| c.is_ascii_alphanumeric())
            {
                return Err("name");
            }
            if nets.iter().any(|n: &Net| n.name == name) {
                return Err("duplicate");
            }
            let mut reserve = |s| {
                let x = num(s)?;
                if x >= owner.len() {
                    return Err("outside");
                }
                if b.walls[x] {
                    return Err("blocked");
                }
                if owner[x] != 0 {
                    return Err("shared");
                }
                owner[x] = i + 1;
                Ok(x)
            };
            nets.push(Net {
                name: name.into(),
                a: reserve(v[1])?,
                d: reserve(v[2])?,
            });
        }
        if f[0] == "pads" && f.len() == 4 {
            return Ok(nets
                .iter()
                .map(|n| format!("{}:{}>{}", n.name, n.a, n.d))
                .collect::<Vec<_>>()
                .join(" "));
        }
        return command(&b, &nets, &owner, f[0], &f[4..]);
    }
    Err("syntax")
}
struct Net {
    name: String,
    a: usize,
    d: usize,
}
#[allow(unused_variables)]
fn command(b: &Board, nets: &[Net], owner: &[usize], mode: &str, args: &[&str]) -> Answer<String> {
    if mode == "workers" {
        return workers(b, nets, owner, args);
    }
    if mode == "profile" && args.len() == 1 {
        return Ok(profile(b, nets, owner, args[0]));
    }
    if mode == "track" {
        if args.len() != nets.len() {
            return Err("count");
        }
        let mut occupied = owner.to_vec();
        let mut replies = vec![];
        for (i, &s) in args.iter().enumerate() {
            let cells = s.split(',').map(num).collect::<Answer<Vec<_>>>()?;
            if cells.len() > owner.len() {
                return Err("length");
            }
            let mut last = 0;
            for (j, &x) in cells.iter().enumerate() {
                let why = if x >= owner.len() {
                    "outside"
                } else if j == 0 && x != nets[i].a {
                    "source"
                } else if j > 0 && !b.edges(last).contains(&x) {
                    "move"
                } else if b.walls[x] || !(occupied[x] == 0 || occupied[x] == i + 1) {
                    "busy"
                } else {
                    ""
                };
                if !why.is_empty() {
                    return Ok(format!("error {why}@{j}"));
                }
                occupied[x] = usize::MAX;
                last = x;
            }
            if last != nets[i].d {
                return Ok(format!("error destination@{}", cells.len()));
            }
            replies.push(b.show(&cells))
        }
        return Ok(replies.join(" "));
    }
    if mode == "find" && args.is_empty() {
        return Ok(b.show(&b.shortest(&nets[0], owner, 1).0));
    }
    if mode == "explain" && args.is_empty() {
        let path = b.shortest(&nets[0], owner, 1).0;
        return Ok(b.report(nets, owner, owner, 0, &path));
    }
    if mode == "route" && args.is_empty() {
        return Ok(b.serial(nets, owner).0);
    }
    if mode == "edit" {
        return history(b, nets, owner, args, mode);
    }
    if mode == "reuse" {
        return history(b, nets, owner, args, mode);
    }
    if mode == "propose" && args.is_empty() {
        return Ok(speculate(b, nets, owner));
    }
    if mode == "recover" && args.len() == 2 {
        let next = changed(b, owner, args[1]).unwrap();
        let reason = match args[0] {
            "source" | "move" | "end" | "cost" | "vias" | "report" => "content",
            "pad" => "list",
            "reopen" => "instance",
            "detour" | "tie" => "order",
            other => other,
        };
        let reopen = args[0] == "reopen";
        let old = if reopen { &next } else { b };
        return Ok(format!(
            "!{reason}:{};retry:{}",
            snapshot(old, 0, &old.serial(nets, owner).0),
            snapshot(&next, usize::from(!reopen), &next.serial(nets, owner).0)
        ));
    }
    Err("syntax")
}
fn main() {
    for line in io::stdin().lock().lines() {
        println!(
            "{}",
            run(&line.unwrap()).unwrap_or_else(|e| format!("error {e}"))
        );
    }
}

impl Board {
    fn edges(&self, x: usize) -> Vec<usize> {
        let size = self.w * self.h;
        let mut v = vec![if x < size { x + size } else { x - size }];
        if x % self.w != 0 {
            v.push(x - 1)
        }
        if x % self.w != self.w - 1 {
            v.push(x + 1)
        }
        if x % size >= self.w {
            v.push(x - self.w)
        }
        if x % size < size - self.w {
            v.push(x + self.w)
        }
        v.sort();
        v
    }
    fn show(&self, p: &[usize]) -> String {
        if p.is_empty() {
            return "none".into();
        }
        let mut via = 0;
        let mut s = p[0].to_string();
        for pair in p.windows(2) {
            if pair[0].abs_diff(pair[1]) == self.w * self.h {
                via += 1;
                s.push('v')
            } else {
                s.push('-')
            }
            s.push_str(&pair[1].to_string())
        }
        format!("{}/{via}:{s}", p.len() - 1 + 2 * via)
    }
}

impl Board {
    fn weight(&self, x: usize, y: usize) -> (usize, usize) {
        if x.abs_diff(y) == self.w * self.h {
            (3, 1)
        } else {
            (1, 0)
        }
    }
    // Compute distances to the goal, with no paths on the heap.
    fn shortest(&self, n: &Net, occ: &[usize], who: usize) -> (Vec<usize>, usize) {
        use std::cmp::Reverse;
        use std::collections::BinaryHeap;
        let mut dist = vec![(usize::MAX, 0); occ.len()];
        dist[n.d] = (0, 0);
        let mut queue = BinaryHeap::from([Reverse((0, 0, n.d))]);
        let mut pops = 0;
        while let Some(Reverse((cost, vias, x))) = queue.pop() {
            pops += 1;
            if dist[x] != (cost, vias) {
                continue;
            }
            if x == n.a {
                break;
            }
            for y in self.edges(x) {
                if self.walls[y] || occ[y] != 0 && occ[y] != who {
                    continue;
                }
                let (w, v) = self.weight(x, y);
                let key = (cost + w, vias + v);
                if key < dist[y] {
                    dist[y] = key;
                    queue.push(Reverse((key.0, key.1, y)));
                }
            }
        }
        if dist[n.a].0 == usize::MAX {
            return (vec![], pops);
        }
        let mut path = vec![n.a];
        let mut x = n.a;
        while x != n.d {
            x = self
                .edges(x)
                .into_iter()
                .find(|&y| {
                    let (w, v) = self.weight(x, y);
                    dist[y].0 != usize::MAX && (dist[y].0 + w, dist[y].1 + v) == dist[x]
                })
                .unwrap();
            path.push(x);
        }
        (path, pops)
    }
}

impl Board {
    fn report(&self, nets: &[Net], pads: &[usize], occ: &[usize], i: usize, p: &[usize]) -> String {
        if !p.is_empty() {
            return self.show(p);
        }
        use std::collections::BTreeSet;
        let mut reach = BTreeSet::new();
        let mut border = BTreeSet::new();
        let mut stack = vec![nets[i].a];
        while let Some(x) = stack.pop() {
            if !reach.insert(x) {
                continue;
            }
            for y in self.edges(x) {
                if self.walls[y] || occ[y] != 0 && occ[y] != i + 1 {
                    border.insert(y);
                } else {
                    stack.push(y)
                }
            }
        }
        assert!(!reach.contains(&nets[i].d));
        let cells = reach
            .iter()
            .map(usize::to_string)
            .collect::<Vec<_>>()
            .join(",");
        let reasons = border
            .into_iter()
            .map(|y| {
                let why = if self.walls[y] {
                    "#".into()
                } else if pads[y] != 0 {
                    format!("p{}", nets[pads[y] - 1].name)
                } else {
                    format!("t{}", nets[occ[y] - 1].name)
                };
                format!("{y}={why}")
            })
            .collect::<Vec<_>>()
            .join(",");
        format!("no[{cells}]({reasons})")
    }
}

impl Board {
    fn serial(&self, nets: &[Net], pads: &[usize]) -> (String, Vec<Vec<usize>>) {
        let mut occ = pads.to_vec();
        let mut copper = vec!['0'; occ.len()];
        let mut rows = vec![];
        let mut paths = vec![];
        for (i, n) in nets.iter().enumerate() {
            let (p, _) = self.shortest(n, &occ, i + 1);
            rows.push(format!(
                "{}={}",
                n.name,
                self.report(nets, pads, &occ, i, &p)
            ));
            for &x in &p {
                assert_eq!(copper[x], '0');
                occ[x] = i + 1;
                copper[x] = (b'1' + i as u8) as char;
            }
            paths.push(p);
        }
        (
            format!("{}|{}", rows.join(" "), copper.iter().collect::<String>()),
            paths,
        )
    }
}

fn changed(b: &Board, pads: &[usize], batch: &str) -> Result<Board, String> {
    let mut next = b.clone();
    let mut seen = std::collections::HashSet::new();
    for (i, s) in batch.split(',').enumerate() {
        if i >= 16 {
            return Err("edits@16".into());
        }
        if s.len() < 2 || !s.starts_with(['+', '-']) {
            return Err(format!("edit@{i}"));
        }
        let x = num(&s[1..]).map_err(|e| format!("{e}@{i}"))?;
        if x >= pads.len() {
            return Err(format!("outside@{i}"));
        }
        if pads[x] != 0 {
            return Err(format!("pad@{i}"));
        }
        if !seen.insert(x) {
            return Err(format!("repeat@{i}"));
        }
        next.walls[x] = s.starts_with('+');
    }
    Ok(next)
}
fn snapshot(b: &Board, revision: usize, result: &str) -> String {
    let walls: String = b.walls.iter().map(|x| if *x { '#' } else { '.' }).collect();
    format!("{revision}:{walls}:{result}")
}
fn history(b: &Board, nets: &[Net], pads: &[usize], args: &[&str], _mode: &str) -> Answer<String> {
    if args.len() > 8 {
        return Err("batches");
    }
    let mut b = b.clone();
    let mut revision = 0;
    let mut text = snapshot(&b, revision, &b.serial(nets, pads).0);
    for &batch in args {
        text.push(';');
        match changed(&b, pads, batch) {
            Ok(next) => {
                revision += 1;
                b = next;
            }
            Err(e) => text.push_str(&format!("!{e}:")),
        }
        text.push_str(&snapshot(&b, revision, &b.serial(nets, pads).0));
    }
    Ok(text)
}

fn speculate(b: &Board, nets: &[Net], pads: &[usize]) -> String {
    let (actual, paths) = b.serial(nets, pads);
    let mut claims = vec![];
    let mut owners = vec![None; pads.len()];
    let mut redo = 0;
    for (i, n) in nets.iter().enumerate() {
        let p = b.shortest(n, pads, i + 1).0;
        let mut s = format!("{}={}", n.name, b.show(&p));
        let mut stale = p.is_empty() && i > 0;
        if stale {
            s.push_str("!refresh")
        }
        for x in p {
            if let Some(name) = owners[x] {
                stale = true;
                s.push_str(&format!("!{x}={name}"));
            }
        }
        redo += stale as usize;
        for &x in &paths[i] {
            owners[x] = Some(&n.name)
        }
        claims.push(s)
    }
    format!("{} redo={redo} {actual}", claims.join(" "))
}

struct Measured {
    paths: Vec<Vec<usize>>,
    reports: Vec<String>,
    pops: usize,
    searches: usize,
}

fn timed_paths(
    b: &Board,
    nets: &[Net],
    pads: &[usize],
    cache: Option<(&Board, &Measured)>,
) -> Measured {
    let mut result = Measured {
        paths: vec![],
        reports: vec![],
        pops: 0,
        searches: 0,
    };
    let mut taken = pads.to_vec();
    let mut old_prefix = vec![false; pads.len()];
    for (i, net) in nets.iter().enumerate() {
        let mut reuse = None;
        if let Some((old, m)) = cache {
            let path = &m.paths[i];
            let open = (0..taken.len())
                .any(|x| (old_prefix[x] || old.walls[x]) && !b.walls[x] && taken[x] == 0);
            if !open
                && !path.is_empty()
                && path
                    .iter()
                    .all(|&x| !b.walls[x] && (taken[x] == 0 || taken[x] == i + 1))
            {
                reuse = Some(path.clone());
            }
            for &x in path {
                old_prefix[x] = true
            }
        }
        let path = reuse.unwrap_or_else(|| {
            result.searches += 1;
            let (p, pops) = b.shortest(net, &taken, i + 1);
            result.pops += pops;
            p
        });
        let report = if path.is_empty() {
            b.report(nets, pads, &taken, i, &path)
        } else {
            String::new()
        };
        for &x in &path {
            taken[x] = i + 1
        }
        result.paths.push(path);
        result.reports.push(report);
    }
    result
}

fn profile(b: &Board, nets: &[Net], pads: &[usize], batch: &str) -> String {
    use std::time::Instant;
    let cache = timed_paths(b, nets, pads, None);
    let next = changed(b, pads, batch).unwrap();
    let start = Instant::now();
    let full = timed_paths(&next, nets, pads, None);
    let t = start.elapsed().as_nanos();
    let start = Instant::now();
    let reuse = timed_paths(&next, nets, pads, Some((b, &cache)));
    let r = start.elapsed().as_nanos();
    let (serial, paths) = next.serial(nets, pads);
    assert_eq!(paths, full.paths);
    assert_eq!(paths, reuse.paths);
    assert_eq!(full.reports, reuse.reports);
    let header = 6 + nets.iter().map(|n| n.name.len() + 4).sum::<usize>();
    let mut bytes = header + 2 + 2 * pads.len();
    let mut messages = header;
    let mut done = vec![false; pads.len()];
    let mut redo = 0;
    for (i, n) in nets.iter().enumerate() {
        bytes += 6 + cache.paths[i].len() + cache.reports[i].len();
        let p = next.shortest(n, pads, i + 1).0;
        messages += 9 + p.len();
        if p.is_empty() {
            messages += next.report(nets, pads, pads, i, &p).len();
        }
        if p.is_empty() && i > 0 || p.iter().any(|&x| done[x]) {
            redo += 1
        }
        for &x in &paths[i] {
            done[x] = true
        }
    }
    format!(
        "{t} {r} {} {} {} {} {redo} {bytes} {messages} {serial}",
        full.pops, reuse.pops, full.searches, reuse.searches
    )
}

#[derive(Default, Clone)]
struct Slot {
    round: usize,
    searches: usize,
    hits: usize,
    proposals: Vec<(usize, Vec<usize>)>,
}

fn scoped(
    b: &Board,
    old: &Board,
    nets: &[Net],
    pads: &[usize],
    states: &[Slot],
    reverse: bool,
) -> Vec<Slot> {
    let width = states.len();
    let cleared = old.walls.iter().zip(&b.walls).any(|(&a, &z)| a && !z);
    let mut deliveries = std::thread::scope(|scope| {
        let mut tasks = vec![];
        for (slot, prior) in states.iter().enumerate() {
            tasks.push(scope.spawn(move || {
                let mut current = prior.clone();
                current.round += 1;
                current.proposals.clear();
                for (j, i) in (slot..nets.len()).step_by(width).enumerate() {
                    let cached =
                        prior.proposals.get(j).map(|(_, p)| p).filter(|p| {
                            !cleared && !p.is_empty() && p.iter().all(|&x| !b.walls[x])
                        });
                    let path = if let Some(p) = cached {
                        current.hits += 1;
                        p.clone()
                    } else {
                        current.searches += 1;
                        b.shortest(&nets[i], pads, i + 1).0
                    };
                    current.proposals.push((i, path));
                }
                (slot, current)
            }))
        }
        tasks
            .into_iter()
            .map(|handle| handle.join().unwrap())
            .collect::<Vec<_>>()
    });
    if reverse {
        deliveries.reverse()
    }
    let mut slots = vec![None; width];
    for (i, result) in deliveries {
        assert_eq!(result.round, states[i].round + 1);
        assert!(slots[i].replace(result).is_none());
    }
    slots.into_iter().map(Option::unwrap).collect()
}

fn worker_result(
    b: &Board,
    nets: &[Net],
    pads: &[usize],
    slots: &[Slot],
    revision: usize,
) -> String {
    let (text, expected) = b.serial(nets, pads);
    let mut occ = pads.to_vec();
    let mut rows = vec![];
    for (i, n) in nets.iter().enumerate() {
        let (j, p) = &slots[i % slots.len()].proposals[i / slots.len()];
        assert_eq!(i, *j);
        assert_eq!(p, &b.shortest(n, pads, i + 1).0);
        let settled = if p.is_empty() || p.iter().any(|&x| occ[x] != 0 && occ[x] != i + 1) {
            b.shortest(n, &occ, i + 1).0
        } else {
            p.clone()
        };
        assert_eq!(settled, expected[i]);
        rows.push(format!(
            "{}={}",
            n.name,
            b.report(nets, pads, &occ, i, &settled)
        ));
        for x in settled {
            occ[x] = i + 1
        }
    }
    assert_eq!(text.split('|').next().unwrap(), rows.join(" "));
    let stats = slots
        .iter()
        .map(|s| format!("{}/{}/{}", s.round, s.searches, s.hits))
        .collect::<Vec<_>>()
        .join(",");
    let mut raw = vec![];
    let mut entries = std::collections::BTreeMap::<usize, Vec<String>>::new();
    for (i, n) in nets.iter().enumerate() {
        let (_, p) = &slots[i % slots.len()].proposals[i / slots.len()];
        raw.push(format!("{}={}", n.name, b.report(nets, pads, pads, i, p)));
        let mut via = vec![false; p.len()];
        for (j, pair) in p.windows(2).enumerate() {
            if b.weight(pair[0], pair[1]).1 > 0 {
                via[j] = true;
                via[j + 1] = true;
            }
        }
        for (step, &x) in p.iter().enumerate() {
            let suffix = if via[step] { "v" } else { "" };
            entries
                .entry(x)
                .or_default()
                .push(format!("{}@{step}{suffix}", n.name));
        }
    }
    let mut cells = vec![];
    for (x, claimants) in entries {
        if claimants.len() < 2 {
            continue;
        }
        let winner = expected
            .iter()
            .position(|p| p.contains(&x))
            .map(|i| nets[i].name.as_str())
            .unwrap_or(".");
        cells.push(format!("{x}[{}]={winner}", claimants.join(",")));
    }
    format!(
        "{}@{stats}~{}~{}",
        snapshot(b, revision, &text),
        raw.join(" "),
        cells.join("/")
    )
}

fn workers(b: &Board, nets: &[Net], pads: &[usize], args: &[&str]) -> Answer<String> {
    if !(2..=10).contains(&args.len()) {
        return Err("batches");
    }
    let width = num(args[0])?;
    if ![1, 2, 4].contains(&width) {
        return Err("slots");
    }
    let reverse = match args[1] {
        "forward" => false,
        "reverse" => true,
        _ => return Err("order"),
    };
    let empty = vec![Slot::default(); width];
    let mut slots = scoped(b, b, nets, pads, &empty, reverse);
    let mut board = b.clone();
    let mut revision = 0;
    let mut text = worker_result(b, nets, pads, &slots, revision);
    for &word in &args[2..] {
        text.push(';');
        if let Some(why) = word.strip_prefix("fault:") {
            let candidate = scoped(&board, &board, nets, pads, &slots, reverse);
            let chosen = if reverse {
                nets.len().min(width) - 1
            } else {
                0
            };
            let reason = if why == "content" && !candidate[chosen].proposals[0].1.is_empty() {
                "cache"
            } else {
                why
            };
            text.push_str(&format!("!{reason}:"));
        } else {
            let open = word.starts_with("open:");
            let batch = word.strip_prefix("open:").unwrap_or(word);
            match changed(&board, pads, batch) {
                Ok(next) => {
                    if open {
                        text.push_str("!instance:retry:");
                        revision = 0;
                        slots = scoped(&next, &next, nets, pads, &empty, reverse);
                    } else {
                        revision += 1;
                        slots = scoped(&next, &board, nets, pads, &slots, reverse);
                    }
                    board = next;
                }
                Err(why) => {
                    if open {
                        return Ok(format!("error {why}"));
                    }
                    text.push_str(&format!("!{why}:"))
                }
            }
        }
        text.push_str(&worker_result(&board, nets, pads, &slots, revision));
    }
    Ok(text)
}
