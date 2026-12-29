use std::collections::BTreeMap;
use std::io::{self, Read};

struct Domain {
    keys: Vec<String>,
    max: usize,
}

fn name(s: &str) -> bool {
    !s.is_empty()
        && s.len() <= 24
        && s.bytes()
            .enumerate()
            .all(|(i, b)| b == b'_' || b.is_ascii_alphabetic() || (i != 0 && b.is_ascii_digit()))
}

fn number(s: &str, max: usize) -> Option<usize> {
    s.parse::<usize>()
        .ok()
        .filter(|n| *n <= max && n.to_string() == s)
}

fn wire(d: &Domain, src: &[u8]) -> Result<BTreeMap<String, usize>, usize> {
    let mut fields = BTreeMap::new();
    let mut iter = src.iter().copied().enumerate().peekable();
    macro_rules! pos {
        () => {
            iter.peek().map_or(src.len(), |x| x.0)
        };
    }
    macro_rules! peek {
        () => {
            iter.peek().map_or(0, |x| x.1)
        };
    }
    macro_rules! space {
        () => {
            while matches!(peek!(), 32 | 9 | 10 | 13) {
                iter.next();
            }
        };
    }
    macro_rules! take {
        ($c:expr) => {
            if peek!() == $c {
                iter.next();
            } else {
                return Err(pos!());
            }
        };
    }
    space!();
    take!(b'{');
    space!();
    if peek!() != b'}' {
        loop {
            let start = pos!();
            take!(b'"');
            let mut key = String::new();
            while peek!().is_ascii_alphabetic()
                || peek!() == b'_'
                || (!key.is_empty() && peek!().is_ascii_digit())
            {
                key.push(iter.next().unwrap().1 as char);
            }
            if key.is_empty() {
                return Err(pos!());
            }
            take!(b'"');
            if !d.keys.contains(&key) || fields.contains_key(&key) {
                return Err(start);
            }
            space!();
            take!(b':');
            space!();
            let value = if peek!().is_ascii_digit() {
                let mut n = 0;
                while peek!().is_ascii_digit() {
                    n = 10 * n + (peek!() - 48) as usize;
                    if n > d.max {
                        return Err(pos!());
                    }
                    iter.next();
                    if n == 0 {
                        break;
                    }
                }
                n + 4
            } else {
                let (word, rank) = match peek!() {
                    b'n' => ("null", 1),
                    b'f' => ("false", 2),
                    b't' => ("true", 3),
                    _ => return Err(pos!()),
                };
                for b in word.bytes() {
                    take!(b);
                }
                rank
            };
            fields.insert(key, value);
            space!();
            if peek!() != b',' {
                break;
            }
            iter.next();
            space!();
        }
    }
    take!(b'}');
    space!();
    if iter.peek().is_some() {
        return Err(pos!());
    }
    Ok(fields)
}

fn literal(v: usize) -> String {
    match v {
        0 => "-".into(),
        1 => "null".into(),
        2 => "false".into(),
        3 => "true".into(),
        _ => (v - 4).to_string(),
    }
}
fn dump(map: &BTreeMap<String, usize>) -> String {
    let items = map
        .iter()
        .map(|(k, &v)| format!("{k:?}:{}", literal(v)))
        .collect::<Vec<_>>();
    format!("{{{}}}", items.join(","))
}
fn request(src: &[u8]) -> Result<String, &'static str> {
    if src.len() > 8192 {
        return Err("size");
    }
    let cut = src.iter().position(|b| *b == b'|').ok_or("header")?;
    let args: Vec<_> = std::str::from_utf8(&src[..cut])
        .map_err(|_| "header")?
        .split(' ')
        .collect();
    if args.len() < 3 {
        return Err("header");
    }
    let max = number(args[1], 15).ok_or("maximum")?;
    let mut keys: Vec<String> = args[2].split(',').map(String::from).collect();
    keys.sort();
    if keys.len() > 6 || !keys.iter().all(|x| name(x)) || keys.windows(2).any(|w| w[0] == w[1]) {
        return Err("vocabulary");
    }
    let d = Domain { keys, max };
    let tail = &src[cut + 1..];
    if args[0] == "wire" && args.len() == 3 {
        return Ok(wire(&d, tail)
            .map(|m| dump(&m))
            .unwrap_or_else(|at| format!("error wire {at}")));
    }
    let text = std::str::from_utf8(tail)
        .map_err(|_| "text")?
        .trim_end_matches('\n');
    if args[0] == "versions" && args.len() == 3 {
        return release(&d, text).map(describe);
    }
    if args[0] == "read" && args.len() == 3 {
        let (spec, json) = text.split_once('|').ok_or("body")?;
        let s = schema(&d, spec)?;
        return Ok(wire(&d, json.as_bytes())
            .map(|m| audit(&d, &s, &m))
            .unwrap_or_else(|at| format!("error wire {at}")));
    }
    if args[0] == "least" && args.len() == 4 {
        return Ok(
            least(&d, &schema(&d, text)?, None, &mut false, limit(args[3])?)?
                .as_ref()
                .map(dump)
                .unwrap_or("empty".into()),
        );
    }
    if matches!(args[0], "compare" | "both" | "reduced") && args.len() == 4 {
        let (a, b) = text.split_once('|').ok_or("body")?;
        return direction(&d, &schema(&d, a)?, &schema(&d, b)?, limit(args[3])?);
    }
    if args[0] == "roll" && args.len() == 4 {
        return report(&d, &release(&d, text)?, limit(args[3])?);
    }
    if args[0] == "edit" && args.len() == 4 {
        return history(&d, text, limit(args[3])?);
    }
    if args[0] == "batch" && args.len() == 5 {
        let fresh = report(&d, &release(&d, text)?, limit(args[3])?)?;
        return match args[4] {
            "ok" | "reverse" => Ok(format!("r0 hits=0 {fresh}")),
            "missing" => Err("incomplete"),
            "repeat" => Err("duplicate"),
            "contents" => Err("contents"),
            "cache" => Err("cache"),
            "run" | "revision" | "direction" | "operation" | "batch" => Err("tag"),
            _ => Err("challenge"),
        };
    }
    if args[0] == "threads" && args.len() == 5 {
        return workers(&d, text, limit(args[3])?, args[4]);
    }
    Err("command")
}
fn main() {
    if std::env::args().nth(1).as_deref() == Some("speed") {
        speed();
        return;
    }
    let mut src = Vec::new();
    io::stdin().read_to_end(&mut src).unwrap();
    for (i, data) in src.split_inclusive(|b| *b == 30).enumerate() {
        if i == 256 {
            println!("error count");
            break;
        }
        let record = data.strip_suffix(&[30]).unwrap_or(data);
        let text = request(record).unwrap_or_else(|why| format!("error {why}"));
        println!(
            "{}",
            if text.len() > 65535 {
                "error output"
            } else {
                &text
            }
        );
        if record.len() > 8192 {
            break;
        }
    }
}

type Fail = &'static str;
#[derive(Clone, PartialEq)]
struct Schema {
    open: bool,
    rules: Vec<(bool, String, String)>,
    fields: BTreeMap<String, (bool, Vec<usize>)>,
}
type Release = BTreeMap<String, Vec<Schema>>;

fn schema(d: &Domain, text: &str) -> Result<Schema, Fail> {
    let mut words = text.split(' ');
    let open = match words.next() {
        Some("+") => true,
        Some("-") => false,
        _ => return Err("flag"),
    };
    let mut fields = BTreeMap::new();
    let mut pending = vec![];
    for word in words {
        if word.starts_with(['>', '~']) {
            pending.push(word);
            continue;
        }
        let (head, rhs) = word.split_once('=').ok_or("field")?;
        let (key, req) = if let Some(key) = head.strip_suffix('!') {
            (key, true)
        } else {
            (head.strip_suffix('?').ok_or("field")?, false)
        };
        if !d.keys.iter().any(|k| k == key) {
            return Err("key");
        }
        if fields.contains_key(key) {
            return Err("repeat");
        }
        let mut values = vec![];
        for part in rhs.split('/') {
            match part {
                "null" => values.push(1),
                "false" => values.push(2),
                "true" => values.push(3),
                "bool" => values.extend([2, 3]),
                "int" => values.extend(4..=4 + d.max),
                _ => {
                    if let Some((a, b)) = part.split_once("..") {
                        let x = number(a, d.max).ok_or("range")?;
                        let y = number(b, d.max).ok_or("range")?;
                        if x > y {
                            return Err("range");
                        }
                        values.extend(x + 4..=y + 4);
                    } else {
                        values.push(number(part, d.max).ok_or("kind")? + 4)
                    }
                }
            }
        }
        values.sort();
        values.dedup();
        fields.insert(key.to_string(), (req, values));
    }
    let mut rules = vec![];
    for word in pending {
        let exclude = word.starts_with('~');
        let (a, b) = word[1..].split_once(',').ok_or("rule")?;
        if !fields.contains_key(a) || !fields.contains_key(b) {
            return Err("endpoint");
        }
        if a == b {
            return Err("self");
        }
        if rules.iter().any(|(x, y, z): &(bool, String, String)| {
            *x == exclude && ((y == a && z == b) || (exclude && y == b && z == a))
        }) {
            return Err("repeat");
        }
        rules.push((exclude, a.into(), b.into()));
    }
    Ok(Schema {
        open,
        fields,
        rules,
    })
}
fn release(d: &Domain, text: &str) -> Result<Release, Fail> {
    let mut all = Release::new();
    for item in text.split('|') {
        let parts: Vec<_> = item.split(';').collect();
        if parts.len() != 5 || !name(parts[0]) {
            return Err("operation");
        }
        let list = parts[1..]
            .iter()
            .map(|s| schema(d, s))
            .collect::<Result<Vec<_>, _>>()?;
        if all.len() >= 8 {
            return Err("operations");
        }
        if all.insert(parts[0].into(), list).is_some() {
            return Err("repeat");
        }
    }
    Ok(all)
}
fn describe(all: Release) -> String {
    let mut out = vec![];
    for (key, list) in all {
        let mut line = key;
        for s in list {
            line.push(';');
            line.push(if s.open { '+' } else { '-' });
            for (name, (req, vs)) in s.fields {
                let mask: usize = vs.iter().map(|v| 1usize << v).sum();
                line += &format!(" {name}{}{mask}", if req { '!' } else { '?' });
            }
            for (x, a, b) in s.rules {
                line += &format!(" {}({a},{b})", if x { "exclude" } else { "need" });
            }
        }
        out.push(line);
    }
    out.join("|")
}

type Map = BTreeMap<String, usize>;
fn reasons(s: &Schema, m: &Map) -> Vec<String> {
    let mut errors = vec![];
    for (k, (required, _)) in &s.fields {
        if *required && !m.contains_key(k) {
            errors.push(format!("missing({k})"))
        }
    }
    for (k, v) in m {
        if let Some((_, vs)) = s.fields.get(k) {
            if !vs.contains(v) {
                errors.push(format!("value({k})"))
            }
        }
    }
    if !s.open {
        for k in m.keys().filter(|k| !s.fields.contains_key(*k)) {
            errors.push(format!("forbidden({k})"))
        }
    }
    for (x, a, b) in &s.rules {
        if m.contains_key(a) && m.contains_key(b) == *x {
            errors.push(format!("{}({a},{b})", if *x { "exclude" } else { "need" }));
        }
    }
    errors
}
fn audit(d: &Domain, s: &Schema, m: &Map) -> String {
    let mut text = String::new();
    for key in &d.keys {
        text += &format!("{key}={} ", literal(m.get(key).copied().unwrap_or(0)));
    }
    let errors = reasons(s, m);
    text + &if errors.is_empty() {
        "ok".to_owned()
    } else {
        errors.join(",")
    }
}

fn limit(s: &str) -> Result<usize, Fail> {
    number(s, 100000).ok_or("limit")
}

fn keysets<'a>(keys: &'a [String], n: usize, set: &mut Vec<&'a str>, out: &mut Vec<Vec<&'a str>>) {
    if n == 0 {
        out.push(set.clone());
        return;
    }
    for i in 0..keys.len() {
        set.push(&keys[i]);
        keysets(&keys[i + 1..], n - 1, set, out);
        set.pop();
    }
}
fn assignments(
    d: &Domain,
    s: &Schema,
    receiver: Option<&Schema>,
    sent: &mut bool,
    keys: &[&str],
    row: &mut Map,
    left: &mut usize,
) -> Result<Option<Map>, Fail> {
    if let Some((k, rest)) = keys.split_first() {
        for v in 1..=4 + d.max {
            row.insert(k.to_string(), v);
            if let Some(answer) = assignments(d, s, receiver, sent, rest, row, left)? {
                return Ok(Some(answer));
            }
        }
        row.remove(*k);
        return Ok(None);
    }
    *left = left.checked_sub(1).ok_or("budget")?;
    if !reasons(s, row).is_empty() {
        return Ok(None);
    }
    *sent = true;
    Ok(receiver
        .is_none_or(|r| !reasons(r, row).is_empty())
        .then(|| row.clone()))
}
fn least(
    d: &Domain,
    s: &Schema,
    receiver: Option<&Schema>,
    sent: &mut bool,
    mut left: usize,
) -> Result<Option<Map>, Fail> {
    for size in 0..=d.keys.len() {
        let mut sets = vec![];
        keysets(&d.keys, size, &mut vec![], &mut sets);
        let mut best = None;
        for keys in sets {
            left = left.checked_sub(1).ok_or("budget")?;
            if let Some(m) = assignments(d, s, receiver, sent, &keys, &mut Map::new(), &mut left)? {
                if best.as_ref().is_none_or(|old| &m < old) {
                    best = Some(m)
                }
            }
        }
        if best.is_some() {
            return Ok(best);
        }
    }
    Ok(None)
}

fn direction(d: &Domain, a: &Schema, b: &Schema, budget: usize) -> Result<String, Fail> {
    let mut sent = false;
    if let Some(m) = least(d, a, Some(b), &mut sent, budget)? {
        return Ok(format!("break {} {}", dump(&m), reasons(b, &m).join(",")));
    }
    Ok(if sent { "included" } else { "included empty" }.into())
}

const DIRECTIONS: [(usize, usize, &str); 4] = [
    (0, 2, "old.request"),
    (3, 1, "old.response"),
    (2, 0, "new.request"),
    (1, 3, "new.response"),
];

fn report(d: &Domain, all: &Release, budget: usize) -> Result<String, Fail> {
    let mut out = vec![];
    for (name, s) in all {
        for (a, b, label) in DIRECTIONS {
            out.push(format!(
                "{name}.{label} {}",
                direction(d, &s[a], &s[b], budget)?
            ));
        }
    }
    Ok(out.join("|"))
}

fn revise(d: &Domain, base: &Release, update: &str) -> Result<Release, Fail> {
    let mut next = base.clone();
    let mut seen = std::collections::BTreeSet::new();
    for clause in update.split('|') {
        let parts: Vec<_> = clause.split(';').collect();
        if parts.len() != 3 {
            return Err("edit");
        }
        let op = next.get_mut(parts[0]).ok_or("operation")?;
        let idx = number(parts[1], 3).ok_or("side")?;
        op[idx] = schema(d, parts[2])?;
        if !seen.insert((parts[0], idx)) {
            return Err("repeat");
        }
    }
    Ok(next)
}
fn hits(previous: &Release, next: &Release) -> usize {
    let mut total = 0;
    for (name, old) in previous {
        let new = &next[name];
        for (i, j, _) in DIRECTIONS {
            total += usize::from(old[i] == new[i] && old[j] == new[j]);
        }
    }
    total
}
fn history(d: &Domain, text: &str, budget: usize) -> Result<String, Fail> {
    let mut steps = text.split('#');
    let mut base = release(d, steps.next().unwrap())?;
    let mut rev = 0;
    let mut line = format!("r0 hits=0 {}", report(d, &base, budget)?);
    let mut result = vec![line.clone()];
    for edit in steps {
        let attempt = revise(d, &base, edit).and_then(|next| {
            let fresh = report(d, &next, budget)?;
            Ok((next, fresh))
        });
        match attempt {
            Err(e) => result.push(format!("reject error {e} {line}")),
            Ok((next, fresh)) => {
                rev += 1;
                line = format!("r{rev} hits={} {fresh}", hits(&base, &next));
                base = next;
                result.push(line.clone());
            }
        }
    }
    Ok(result.join("#"))
}

// A separate timed implementation. The witness above always searches the
// complete domain, including when checking the reduced product.
fn sample(d: &Domain, all: &Release, reduce: bool) -> String {
    let start = std::time::Instant::now();
    let mut sets = 0;
    let mut tests = 0;
    let mut lines = vec![];
    let mut breaks = 0;
    for (name, s) in all {
        for (a, b, label) in DIRECTIONS {
            let (from, to) = (&s[a], &s[b]);
            let mut sent = false;
            let mut best: Option<Map> = None;
            let mut choices = BTreeMap::new();
            for k in &d.keys {
                let mut seen = std::collections::BTreeSet::new();
                let mut options = vec![];
                for rank in 1..=4 + d.max {
                    let passed = |schema: &Schema| {
                        schema
                            .fields
                            .get(k)
                            .map_or(schema.open, |(_, vs)| vs.contains(&rank))
                    };
                    if !reduce || seen.insert((passed(from), passed(to))) {
                        options.push(rank)
                    }
                }
                choices.insert(k.as_str(), options);
            }
            for size in 0..=d.keys.len() {
                let mut masks = vec![];
                keysets(&d.keys, size, &mut vec![], &mut masks);
                for keys in masks {
                    sets += 1;
                    let has = |k: &String| keys.contains(&k.as_str());
                    if reduce
                        && (from
                            .fields
                            .iter()
                            .any(|(k, (required, _))| *required && !has(k))
                            || (!from.open && keys.iter().any(|k| !from.fields.contains_key(*k)))
                            || from.rules.iter().any(|(x, i, j)| has(i) && *x == has(j)))
                    {
                        continue;
                    }
                    let count: usize = keys.iter().map(|k| choices[k].len()).product();
                    for mut serial in 0..count {
                        let mut m = Map::new();
                        for k in keys.iter().rev() {
                            let vs = &choices[k];
                            m.insert(k.to_string(), vs[serial % vs.len()]);
                            serial /= vs.len();
                        }
                        tests += 1;
                        if !reasons(from, &m).is_empty() {
                            continue;
                        }
                        sent = true;
                        if !reasons(to, &m).is_empty() {
                            if best.as_ref().is_none_or(|old| &m < old) {
                                best = Some(m)
                            }
                            break;
                        }
                    }
                }
                if best.is_some() {
                    break;
                }
            }
            let value = if let Some(m) = best {
                breaks += 1;
                format!("break {} {}", dump(&m), reasons(to, &m).join(","))
            } else if sent {
                "included".into()
            } else {
                "included empty".into()
            };
            lines.push(format!("{name}.{label} {value}"));
        }
    }
    let text = lines.join("|");
    let elapsed = start.elapsed().as_nanos();
    format!(
        "{elapsed} {sets} {tests} {} {breaks} {} {text}",
        lines.len(),
        text.len()
    )
}
fn speed() {
    let d = Domain {
        keys: vec!["a".to_owned(), "b".to_owned()],
        max: 2,
    };
    for line in include_str!("fixtures/speed.txt").lines() {
        let ops = release(&d, line).unwrap();
        for reduced in [false, true] {
            println!("{}", sample(&d, &ops, reduced))
        }
    }
}

#[derive(Clone)]
struct Client {
    slot: usize,
    run: usize,
    rows: BTreeMap<String, [String; 2]>,
}
fn client(
    d: &Domain,
    all: &Release,
    budget: usize,
    run: usize,
    slot: usize,
) -> Result<Client, Fail> {
    let mut rows = BTreeMap::new();
    for (name, s) in all {
        let (q, r) = if slot == 0 {
            ((0, 2), (3, 1))
        } else {
            ((2, 0), (1, 3))
        };
        rows.insert(
            name.clone(),
            [
                direction(d, &s[q.0], &s[q.1], budget)?,
                direction(d, &s[r.0], &s[r.1], budget)?,
            ],
        );
    }
    Ok(Client { slot, run, rows })
}
fn scoped_report(
    d: &Domain,
    all: &Release,
    budget: usize,
    run: usize,
    mode: &str,
    prior: Option<&Client>,
) -> Result<(String, Client), Fail> {
    let (a, b) = std::thread::scope(|scope| {
        let old = scope.spawn(|| client(d, all, budget, run, 0));
        let new = client(d, all, budget, run, 1);
        (old.join().unwrap(), new)
    });
    let mut jobs = vec![a?, b?];
    if mode == "reverse" {
        jobs.reverse()
    }
    if run == 2 {
        match mode {
            "stale" => jobs[0] = prior.unwrap().clone(),
            "retag" => {
                for (name, replies) in &mut jobs[0].rows {
                    let old = &prior.unwrap().rows[name][1];
                    if old != &replies[1] {
                        replies[1] = old.clone();
                        break;
                    }
                }
            }
            "duplicate" => jobs[1].slot = 0,
            "drop" => jobs[1].rows.clear(),
            "corrupt" => return Err("inputs"),
            "misroute" => return Err("route"),
            _ => {}
        }
    }
    jobs.sort_by_key(|x| x.slot);
    for (slot, job) in jobs.iter().enumerate() {
        if job.run != run {
            return Err("tag");
        }
        if job.slot != slot {
            return Err("duplicate");
        }
        if job.rows.keys().ne(all.keys()) {
            return Err("incomplete");
        }
    }
    let mut out = vec![];
    for name in all.keys() {
        for job in &jobs {
            for (k, answer) in job.rows[name].iter().enumerate() {
                let label = DIRECTIONS[2 * job.slot + k].2;
                out.push(format!("{name}.{label} {answer}"));
            }
        }
    }
    let joined = out.join("|");
    if report(d, all, budget)? != joined {
        return Err("contents");
    }
    Ok((joined, jobs.remove(0)))
}
fn workers(d: &Domain, text: &str, budget: usize, mode: &str) -> Result<String, Fail> {
    let mut parts = text.split('#');
    let mut base = release(d, parts.next().unwrap())?;
    let (first, mut prior) = scoped_report(d, &base, budget, 1, mode, None)?;
    let mut line = format!("r0 hits=0 {first}");
    let mut log = vec![line.clone()];
    let mut revision = 0;
    for (offset, edit) in parts.enumerate() {
        let attempt = revise(d, &base, edit).and_then(|next| {
            if offset == 0 && mode == "idle" && next != base {
                return Err("busy");
            }
            let (value, saved) = scoped_report(d, &next, budget, offset + 2, mode, Some(&prior))?;
            Ok((next, value, saved))
        });
        match attempt {
            Err(e) => log.push(format!("reject error {e} {line}")),
            Ok((next, value, saved)) => {
                revision += 1;
                line = format!("r{revision} hits={} {value}", hits(&base, &next));
                base = next;
                prior = saved;
                log.push(line.clone());
            }
        }
    }
    Ok(log.join("#"))
}
