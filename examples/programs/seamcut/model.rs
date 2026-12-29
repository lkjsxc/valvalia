mod workers;
// Independent Rust witness. Offsets refer to bytes following the command.
use std::io::{self, Read, Write};
type Error = (&'static str, usize);
type Answer<T> = Result<T, Error>;

struct Words<'a> {
    bytes: &'a [u8],
    at: usize,
    start: usize,
}
impl<'a> Words<'a> {
    fn token(&mut self) -> &'a [u8] {
        let s = self.bytes;
        while self.at < s.len() {
            match s[self.at] {
                9..=13 | 32 => self.at += 1,
                b'#' => {
                    while self.at < s.len() && !matches!(s[self.at], 10 | 13) {
                        self.at += 1;
                    }
                }
                _ => break,
            }
        }
        self.start = self.at;
        while self.at < s.len() && !matches!(s[self.at], 9..=13 | 32 | b'#') {
            self.at += 1;
        }
        &s[self.start..self.at]
    }
    fn number(&mut self) -> Answer<usize> {
        let word = self.token();
        if word.is_empty() {
            return Err(("missing", self.start));
        }
        word.iter().enumerate().try_fold(0usize, |n, (i, &v)| {
            if !v.is_ascii_digit() {
                return Err(("digit", self.start + i));
            }
            n.checked_mul(10)
                .and_then(|x| x.checked_add((v - 48) as usize))
                .ok_or(("overflow", self.start + i))
        })
    }
    fn side(&mut self) -> Answer<usize> {
        let n = self.number()?;
        if !(1..=4096).contains(&n) {
            return Err(("side", self.start));
        }
        Ok(n)
    }
    fn image(&mut self) -> Answer<Grid> {
        if self.token() != b"P2" {
            return Err(("magic", self.start));
        }
        let (w, h) = (self.side()?, self.side()?);
        if w * h > 262144 {
            return Err(("area", self.start));
        }
        if self.number()? != 255 {
            return Err(("maximum", self.start));
        }
        (0..h)
            .map(|_| {
                (0..w)
                    .map(|_| u8::try_from(self.number()?).map_err(|_| ("sample", self.start)))
                    .collect()
            })
            .collect()
    }
}
type Grid = Vec<Vec<u8>>;
fn pgm(a: &Grid) -> String {
    let mut s = format!("P2\n{} {}\n255\n", a[0].len(), a.len());
    for n in a.iter().flatten() {
        s += &format!("{n}\n")
    }
    s
}
fn process(packet: &[u8]) -> Answer<String> {
    let mut parts = packet.splitn(2, |b| *b == 10);
    let cmd = std::str::from_utf8(parts.next().unwrap())
        .map_err(|_| ("command", 0))?
        .trim();
    let mut reader = Words {
        bytes: parts.next().ok_or(("command", 0))?,
        at: 0,
        start: 0,
    };
    if cmd == "edges" {
        return replay(&mut reader);
    }
    let a = reader.image()?;
    let mut s = state(&a);
    if cmd.starts_with("resume ") || matches!(cmd, "verify" | "mask" | "map") {
        return archive(s, &reader.bytes[reader.at..], cmd, None);
    }
    let cmd = if let Some(name) = cmd.strip_suffix('+') {
        let m = reader.image()?;
        if m.len() != a.len() || m[0].len() != a[0].len() {
            return Err(("shape", 0));
        }
        for (i, (p, n)) in s
            .iter_mut()
            .flatten()
            .zip(m.into_iter().flatten())
            .enumerate()
        {
            if !matches!(n, 0 | 255) {
                return Err(("mask", i));
            }
            p.mask = n;
        }
        name
    } else {
        cmd
    };
    if cmd == "compare" {
        let resized = state(&reader.image()?);
        return archive(resized, &reader.bytes[reader.at..], cmd, Some(&s));
    }
    if !reader.token().is_empty() {
        return Err(("extra", reader.start));
    }
    if let Some(plan) = cmd.strip_prefix("resize ") {
        return edit(s, plan, Vec::new(), a[0].len(), a.len(), "");
    }
    for mode in ["parallel", "reverse"] {
        if let Some(plan) = cmd.strip_prefix(&format!("{mode} ")) {
            return edit(
                s,
                plan,
                Vec::new(),
                a[0].len(),
                a.len(),
                &format!("quiet-{mode}"),
            );
        }
    }
    if let Some(plan) = cmd.strip_prefix("measure full ") {
        return edit(s, plan, Vec::new(), a[0].len(), a.len(), "measure-full");
    }
    if let Some(plan) = cmd.strip_prefix("measure local ") {
        return edit(s, plan, Vec::new(), a[0].len(), a.len(), "measure-local");
    }
    if let Some(tail) = cmd.strip_prefix("traffic ") {
        let (mode, plan) = tail.split_once(' ').ok_or(("command", 0))?;
        if !matches!(mode, "strips" | "parallel" | "reverse") {
            return Err(("command", 0));
        }
        return edit(
            s,
            plan,
            Vec::new(),
            a[0].len(),
            a.len(),
            &format!("traffic-{mode}"),
        );
    }
    if let Some(tail) = cmd.strip_prefix("audit ") {
        let (mode, plan) = tail.split_once(' ').ok_or(("command", 0))?;
        if !matches!(mode, "full" | "local" | "strips" | "parallel" | "reverse") {
            return Err(("command", 0));
        }
        return edit(s, plan, Vec::new(), a[0].len(), a.len(), mode);
    }
    let seam = trace(&solve(&energy(&s)));
    match cmd {
        "twice" => Ok(inspect(&transpose(&transpose(&s)))),
        "copy" => Ok(pgm(&a)),
        "cost" => Ok(grid(&costs(&a))),
        "cut" => {
            if a[0].len() == 1 {
                return Err(("last", 0));
            }
            Ok(match seam {
                Some((_, path)) => inspect(&remove(&s, &path)),
                None => "impossible\n".to_owned() + &inspect(&s),
            })
        }
        "path" => Ok(describe(seam)),
        _ => Err(("command", 0)),
    }
}
fn main() {
    let mut data = vec![];
    io::stdin().read_to_end(&mut data).unwrap();
    for (i, packet) in data.split(|&b| b == 0).enumerate() {
        if i != 0 {
            io::stdout().write_all(&[0]).unwrap()
        }
        match process(packet) {
            Ok(s) => print!("{s}"),
            Err((tag, n)) => println!("error {tag} {n}"),
        }
    }
}
fn costs(a: &Grid) -> Vec<Vec<usize>> {
    let (w, h) = (a[0].len(), a.len());
    (0..h)
        .map(|y| {
            (0..w)
                .map(|x| {
                    let dx = a[y][x.saturating_sub(1)].abs_diff(a[y][(x + 1).min(w - 1)]);
                    let dy = a[y.saturating_sub(1)][x].abs_diff(a[(y + 1).min(h - 1)][x]);
                    dx as usize + dy as usize
                })
                .collect()
        })
        .collect()
}
fn grid(c: &[Vec<usize>]) -> String {
    c.iter()
        .map(|r| r.iter().map(usize::to_string).collect::<Vec<_>>().join(" ") + "\n")
        .collect()
}
const INF: usize = usize::MAX;
type Table = Vec<Vec<(usize, usize)>>;
fn solve(c: &[Vec<usize>]) -> Table {
    let w = c[0].len();
    let mut t = vec![vec![(INF, INF); w]; c.len()];
    for (y, row) in c.iter().enumerate() {
        for (x, &cost) in row.iter().enumerate() {
            if cost == INF {
                continue;
            }
            if y == 0 {
                t[y][x] = (cost, INF);
                continue;
            }
            let (prev, p) = (0..w)
                .filter(|&k| x.abs_diff(k) <= 1)
                .map(|k| (t[y - 1][k].0, k))
                .min()
                .unwrap();
            if prev != INF {
                t[y][x] = (prev + cost, p)
            }
        }
    }
    t
}
fn trace(t: &Table) -> Option<(usize, Vec<usize>)> {
    let (total, mut x) = t.last()?.iter().enumerate().map(|(x, e)| (e.0, x)).min()?;
    if total == INF {
        return None;
    }
    let mut path = Vec::new();
    for row in t.iter().rev() {
        path.push(x);
        x = row[x].1
    }
    path.reverse();
    Some((total, path))
}
fn describe(seam: Option<(usize, Vec<usize>)>) -> String {
    match seam {
        Some((cost, p)) => format!(
            "path {cost} {}\n",
            p.iter().map(usize::to_string).collect::<Vec<_>>().join(" ")
        ),
        None => "impossible\n".into(),
    }
}

#[derive(Clone, Copy)]
struct Pixel {
    x: usize,
    y: usize,
    value: u8,
    mask: u8,
}
type State = Vec<Vec<Pixel>>;
fn state(a: &Grid) -> State {
    a.iter()
        .enumerate()
        .map(|(y, r)| {
            r.iter()
                .enumerate()
                .map(|(x, &value)| Pixel {
                    x,
                    y,
                    value,
                    mask: 0,
                })
                .collect()
        })
        .collect()
}
fn values(s: &State) -> Grid {
    s.iter()
        .map(|r| r.iter().map(|p| p.value).collect())
        .collect()
}
fn remove(s: &State, path: &[usize]) -> State {
    s.iter()
        .zip(path)
        .map(|(r, &x)| r[..x].iter().chain(&r[x + 1..]).copied().collect())
        .collect()
}
fn inspect(s: &State) -> String {
    let a = values(s);
    let mut text = pgm(&a);
    for (p, c) in s.iter().flatten().zip(costs(&a).into_iter().flatten()) {
        text += &format!("# pixel {} {} {} {}\n", p.x, p.y, p.mask, c)
    }
    text
}

fn energy(s: &State) -> Vec<Vec<usize>> {
    let mut c = costs(&values(s));
    for (p, x) in s.iter().flatten().zip(c.iter_mut().flatten()) {
        if p.mask == 255 {
            *x = INF
        }
    }
    c
}

struct Cut {
    axis: char,
    w: usize,
    h: usize,
    cost: usize,
    drops: Vec<(usize, Pixel)>,
}
fn save(s: &State, w: usize, h: usize, log: &[Cut], blocked: bool) -> String {
    let mut text = pgm(&values(s));
    let status = if blocked { "impossible" } else { "ok" };
    text += &format!("# seamcut 1 {w} {h} {} {status}\n", log.len());
    for c in log {
        text += &format!(
            "# cut {} {} {} {} {}\n",
            c.w,
            c.h,
            c.cost,
            c.drops.len(),
            c.axis
        );
        for (col, p) in &c.drops {
            text += &format!("# drop {col} {} {} {}\n", p.x, p.y, p.value)
        }
    }
    for p in s.iter().flatten() {
        text += &format!("# keep {} {} {}\n", p.x, p.y, p.mask)
    }
    text
}
fn cell(s: &State, x: usize, y: usize) -> usize {
    let (w, h) = (s[0].len(), s.len());
    s[y][x.saturating_sub(1)]
        .value
        .abs_diff(s[y][(x + 1).min(w - 1)].value) as usize
        + s[y.saturating_sub(1)][x]
            .value
            .abs_diff(s[(y + 1).min(h - 1)][x].value) as usize
}
fn edit(
    mut s: State,
    cmd: &str,
    mut log: Vec<Cut>,
    w: usize,
    h: usize,
    mode: &str,
) -> Answer<String> {
    let verbose = !mode.is_empty() && !mode.starts_with("quiet-");
    let method = mode.strip_prefix("quiet-").unwrap_or(mode);
    let traffic = mode.starts_with("traffic-");
    let method = method.strip_prefix("traffic-").unwrap_or(method);
    let joined = matches!(method, "parallel" | "reverse");
    let mut previous = ' ';
    let mut cached: Vec<Vec<usize>> = Vec::new();
    let mut output = String::new();
    let mut evaluations = 0;
    let mut entries = 0;
    let mut edges = 0;
    let mut blocked = false;
    for (i, token) in cmd.split_whitespace().enumerate() {
        let axis = if token.starts_with('h') { 'H' } else { 'V' };
        let token = token.strip_prefix('h').unwrap_or(token);
        if axis == 'H' {
            s = transpose(&s)
        }
        if !token.bytes().all(|b| b.is_ascii_digit()) {
            return Err(("target", i));
        }
        let n = token.parse::<usize>().map_err(|_| ("target", i))?;
        if n == 0 || n > s[0].len() {
            return Err(("target", i));
        }
        if previous != axis {
            cached = costs(&values(&s));
            evaluations += s.len() * s[0].len();
            previous = axis;
        }
        while s[0].len() > n {
            let mut c = cached.clone();
            for (p, e) in s.iter().flatten().zip(c.iter_mut().flatten()) {
                if p.mask != 0 {
                    *e = INF
                }
            }
            entries += s.len() * s[0].len();
            let t = if joined {
                let t = workers::solve(&c, log.len(), method == "reverse");
                assert_eq!(t, solve(&c));
                t
            } else {
                solve(&c)
            };
            if mode.starts_with("measure-") {
                edges += 2 * s.len() * s[0].len().min(4)
            }
            if (method == "strips" || joined) && verbose {
                edges += 2 * s.len() * s[0].len().min(4);
                if traffic {
                    output += &format!("attempt {} {axis}\n", log.len());
                    output += &links(&t);
                } else {
                    output += &table_text(&t);
                }
            }
            let Some((cost, path)) = trace(&t) else {
                blocked = true;
                break;
            };
            let drops = path.iter().zip(&s).map(|(&x, r)| (x, r[x])).collect();
            log.push(Cut {
                axis,
                w: s[0].len(),
                h: s.len(),
                cost,
                drops,
            });
            s = remove(&s, &path);
            let mut changed = 0;
            cached = (0..s.len())
                .map(|y| {
                    (0..s[0].len())
                        .map(|x| {
                            let k = path[y];
                            if mode.ends_with("full") || mode.is_empty() || x == k || x + 1 == k {
                                changed += 1;
                                cell(&s, x, y)
                            } else {
                                cached[y][x + usize::from(x >= k)]
                            }
                        })
                        .collect()
                })
                .collect();
            evaluations += changed;
            if verbose && !traffic && !mode.starts_with("measure-") {
                output += &format!(
                    "grid {axis} {} {} {changed}\n{}",
                    s[0].len(),
                    s.len(),
                    grid(&cached)
                )
            }
        }
        if axis == 'H' {
            s = transpose(&s)
        }
        if blocked {
            break;
        }
    }
    if verbose {
        output += &format!("work {evaluations} {entries} {edges}\n")
    }
    Ok(output + &save(&s, w, h, &log, blocked))
}

fn archive(mut s: State, data: &[u8], command: &str, source: Option<&State>) -> Answer<String> {
    let mut lines = std::str::from_utf8(data)
        .map_err(|_| ("record", 0))?
        .trim()
        .lines()
        .enumerate();
    let mut record = |name: &str, len: usize, number: usize| -> Answer<Vec<&str>> {
        let (_, line) = lines.next().ok_or(("record", number))?;
        let fields: Vec<_> = line.split_whitespace().collect();
        if fields.len() != len + 2 || fields[..2] != ["#", name] {
            return Err(("record", number));
        }
        Ok(fields[2..].to_vec())
    };
    let fields = record("seamcut", 5, 1)?;
    if fields[0] != "1" || !matches!(fields[4], "ok" | "impossible") {
        return Err(("header", 1));
    }
    let num = |v: &str, n: usize| {
        if !v.bytes().all(|b| b.is_ascii_digit()) {
            return Err(("record", n));
        }
        v.parse::<usize>().map_err(|_| ("record", n))
    };
    let (w, h, count) = (num(fields[1], 1)?, num(fields[2], 1)?, num(fields[3], 1)?);
    if !(1..=4096).contains(&w) || !(1..=4096).contains(&h) || w * h > 262144 || count > w + h - 2 {
        return Err(("dimensions", 1));
    }
    let mut width = w;
    let mut height = h;
    let mut log = Vec::new();
    let mut line = 1;
    for _ in 0..count {
        line += 1;
        let f = record("cut", 5, line)?;
        let (axis, ew, eh) = match f[4] {
            "V" => ('V', width, height),
            "H" => ('H', height, width),
            _ => return Err(("axis", line)),
        };
        let (cw, ch, cost, len) = (
            num(f[0], line)?,
            num(f[1], line)?,
            num(f[2], line)?,
            num(f[3], line)?,
        );
        if cw != ew || ch != eh || cw <= 1 {
            return Err(("dimensions", line));
        }
        if cost > 510 * ch {
            return Err(("sum", line));
        }
        if len != ch {
            return Err(("length", line));
        }
        let mut drops: Vec<(usize, Pixel)> = vec![];
        for _ in 0..len {
            line += 1;
            let f = record("drop", 4, line)?;
            let col = num(f[0], line)?;
            if col >= cw {
                return Err(("column", line));
            }
            if drops.last().is_some_and(|d| d.0.abs_diff(col) > 1) {
                return Err(("jump", line));
            }
            drops.push((
                col,
                Pixel {
                    x: num(f[1], line)?,
                    y: num(f[2], line)?,
                    value: u8::try_from(num(f[3], line)?).map_err(|_| ("value", line))?,
                    mask: 0,
                },
            ));
        }
        log.push(Cut {
            axis,
            w: cw,
            h: ch,
            cost,
            drops,
        });
        if axis == 'H' {
            height -= 1
        } else {
            width -= 1
        }
    }
    if s.len() != height || s[0].len() != width {
        return Err(("dimensions", 1));
    }
    for p in s.iter_mut().flatten() {
        line += 1;
        let f = record("keep", 3, line)?;
        p.x = num(f[0], line)?;
        p.y = num(f[1], line)?;
        p.mask = u8::try_from(num(f[2], line)?).map_err(|_| ("mask", line))?;
        if !matches!(p.mask, 0 | 255) {
            return Err(("mask", line));
        }
    }
    if lines.next().is_some() {
        return Err(("record", line + 1));
    }
    let verify = matches!(command, "verify" | "compare");
    let text = command.strip_prefix("resume ").unwrap_or("0");
    let (count, plan) = text.split_once(' ').unwrap_or((text, ""));
    let n = count.parse::<usize>().map_err(|_| ("undo", 0))?;
    if n > log.len() {
        return Err(("undo", 0));
    }
    let mut selected = s.clone();
    for (i, c) in log.iter().rev().enumerate() {
        if c.axis == 'H' {
            s = transpose(&s)
        }
        for (r, &(x, p)) in s.iter_mut().zip(&c.drops) {
            r.insert(x, p)
        }
        if verify {
            let position = log.len() - 1 - i;
            let (best, route) = trace(&solve(&energy(&s))).ok_or(("blocked", position))?;
            if c.cost != best {
                return Err(("cost", position));
            }
            if route.into_iter().ne(c.drops.iter().map(|p| p.0)) {
                return Err(("route", position));
            }
        }
        if c.axis == 'H' {
            s = transpose(&s)
        }
        if i + 1 == n {
            selected = s.clone()
        }
    }
    for (i, p) in s.iter().flatten().enumerate() {
        if (p.x, p.y) != (i % w, i / w) {
            return Err(("origin", i));
        }
    }
    if let Some(source) = source {
        if source.len() != h || source[0].len() != w {
            return Err(("source-size", 0));
        }
        for (i, (a, b)) in s.iter().flatten().zip(source.iter().flatten()).enumerate() {
            if a.value != b.value {
                return Err(("source-sample", i));
            }
            if a.mask != b.mask {
                return Err(("source-mask", i));
            }
        }
    }
    if verify {
        let removed: usize = log.iter().map(|c| c.h).sum();
        let protected = s.iter().flatten().filter(|p| p.mask != 0).count();
        return Ok(format!(
            "verified {} removed {removed} protected {protected}\n",
            log.len()
        ));
    }
    let masks = |grid: &State| -> Grid {
        grid.iter()
            .map(|row| row.iter().map(|p| p.mask).collect())
            .collect()
    };
    if command == "mask" {
        return Ok(pgm(&masks(&selected)));
    }
    if command == "map" {
        let mut grid = masks(&s);
        for (i, cut) in log.iter().enumerate() {
            for (_, p) in &cut.drops {
                grid[p.y][p.x] = 1 + (i * 253 / (log.len() - 1).max(1)) as u8;
            }
        }
        return Ok(pgm(&grid));
    }
    log.truncate(log.len() - n);
    edit(selected, plan, log, w, h, "")
}

fn transpose(s: &State) -> State {
    (0..s[0].len())
        .map(|x| s.iter().map(|row| row[x]).collect())
        .collect()
}

fn table_text(t: &Table) -> String {
    let h = t.len();
    let n = t[0].len().min(4);
    let mut s = format!(
        "edges {} {} rows {} pending 0\n",
        2 * n * h,
        2 * (n - 1) * (h - 1),
        n * h
    );
    for row in t {
        s += &row
            .iter()
            .map(|&(v, p)| match (v, p) {
                (INF, _) => "-".into(),
                (_, INF) => v.to_string(),
                _ => format!("{v}/{p}"),
            })
            .collect::<Vec<_>>()
            .join(" ");
        s.push('\n')
    }
    s
}

fn replay(r: &mut Words) -> Answer<String> {
    let (w, cut, row, count) = (r.number()?, r.number()?, r.number()?, r.number()?);
    let n = w.min(4);
    let mut map = std::collections::BTreeMap::new();
    for _ in 0..count {
        let (c, y, k) = (r.number()?, r.number()?, r.number()?);
        let (a, b) = ((r.number()?, r.number()?), (r.number()?, r.number()?));
        if c != cut {
            return Err(("cut-tag", k));
        }
        if y != row {
            return Err(("row-tag", k));
        }
        if k >= 4 {
            return Err(("strip", k));
        }
        if k >= n {
            return Err(("empty", k));
        }
        if map.insert(k, (a, b)).is_some() {
            return Err(("duplicate", k));
        }
        let start = |j: usize| (w / 4) * j + j.min(w % 4);
        if a.0 != start(k) || b.0 != start(k + 1) - 1 {
            return Err(("boundary", k));
        }
        if a.0 == b.0 && a.1 != b.1 {
            return Err(("inconsistent", k));
        }
    }
    if map.len() != n {
        return Err(("incomplete", map.len()));
    }
    let mut text = format!("accepted {}\n", 2 * n);
    for i in 0..n {
        if i > 0 {
            let (x, v) = map[&(i - 1)].1;
            text += &format!("{i} left {x} {v}\n")
        }
        if i + 1 < n {
            let (x, v) = map[&(i + 1)].0;
            text += &format!("{i} right {x} {v}\n")
        }
    }
    Ok(text)
}

fn links(t: &Table) -> String {
    let mut text = table_text(t).lines().next().unwrap().to_owned() + "\n";
    let w = t[0].len();
    let trace = trace(t);
    let mut split = 0;
    for id in 0..w.min(4) - 1 {
        split += w / 4 + usize::from(id < w % 4);
        for (a, b) in [(split - 1, split), (split, split - 1)] {
            let count = t.len() - 1;
            let reachable = t[..count].iter().filter(|row| row[a].0 != INF).count();
            let parents = t[1..].iter().filter(|row| row[b].1 == a).count();
            let chosen = trace.as_ref().map_or(0, |(_, p)| {
                p.windows(2).filter(|pair| *pair == [a, b]).count()
            });
            text += &format!("link {a} {b} {count} {reachable} {parents} {chosen}\n");
        }
    }
    text
}
