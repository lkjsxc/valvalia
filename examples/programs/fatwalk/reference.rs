//! Independent oracle over an immutable byte snapshot. Each cluster has a
//! reverse owner list. Join those lists only after directory enumeration.
use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::io::Read;
type Check<T> = Result<T, &'static str>;

fn le(b: &[u8]) -> usize {
    u16::from_le_bytes(b[..2].try_into().unwrap()) as usize
}
fn dword(b: &[u8]) -> usize {
    u32::from_le_bytes(b[..4].try_into().unwrap()) as usize
}

struct Card<'a> {
    volume: &'a [u8],
    reserved: usize,
    tables: Vec<&'a [u8]>,
    root: &'a [u8],
    blocks: Vec<&'a [u8]>,
}

impl<'a> Card<'a> {
    fn parse(image: &'a [u8]) -> Check<Self> {
        if image.len() > 8 << 20 {
            return Err("oversize");
        }
        let b = image.get(..512).ok_or("truncated")?;
        let span = match b[13] {
            1 => 512,
            2 => 1024,
            _ => return Err("unsupported"),
        };
        let bytes = match (le(&b[19..]), dword(&b[32..])) {
            (0, size) | (size, 0) if size <= 16384 => size * 512,
            _ => return Err("unsupported"),
        };
        let reserved = le(&b[14..]) * 512;
        let width = le(&b[22..]) * 512;
        let copies = b[16] as usize;
        let directory = reserved + width * copies;
        let roots = le(&b[17..]) * 32;
        let start = directory + roots.next_multiple_of(512);
        let count = bytes.saturating_sub(start) / span;
        if b[510..] != [85, 170]
            || le(&b[11..]) != 512
            || !(1..=2).contains(&copies)
            || reserved == 0
            || roots == 0
            || count < 4085
            || count + 2 > width / 2
        {
            return Err("unsupported");
        }
        let volume = image.get(..bytes).ok_or("truncated")?;
        Ok(Card {
            volume,
            reserved,
            tables: volume[reserved..directory].chunks_exact(width).collect(),
            root: &volume[directory..directory + roots],
            blocks: volume[start..].chunks_exact(span).collect(),
        })
    }

    fn append_map(&self, out: &mut String) {
        let mut lengths = vec![("reserved".to_owned(), self.reserved)];
        for (i, table) in self.tables.iter().enumerate() {
            lengths.push((format!("fat{i}"), table.len()));
        }
        lengths.push(("root".into(), self.root.len().next_multiple_of(512)));
        lengths.push(("data".into(), self.blocks.len() * self.blocks[0].len()));
        let mut cursor = 0;
        for (name, len) in lengths {
            *out += &format!("map\t{name}\t{cursor}\t{len}\n");
            cursor += len;
        }
        *out += &format!("map\tslack\t{cursor}\t{}\n", self.volume.len() - cursor);
    }

    fn offset(&self, item: &[u8]) -> usize {
        // Every item is a subslice of the same immutable volume.
        item.as_ptr() as usize - self.volume.as_ptr() as usize
    }

    fn class(&self, value: usize) -> &'static str {
        match value {
            0 => "free",
            1 | 0xfff0..=0xfff6 => "reserved",
            0xfff7 => "bad",
            0xfff8.. => "end",
            n if n - 2 < self.blocks.len() => "link",
            _ => "invalid",
        }
    }

    fn append_copies(&self, out: &mut String) {
        let words = self.blocks.len() + 2;
        for (i, table) in self.tables.iter().enumerate() {
            let mut counts = HashMap::new();
            for raw in table.chunks_exact(2).take(words).skip(2) {
                *counts.entry(self.class(le(raw))).or_insert(0usize) += 1;
            }
            *out += &format!("fat\t{i}");
            for kind in ["free", "link", "end", "bad", "reserved", "invalid"] {
                *out += &format!("\t{}", counts.get(kind).unwrap_or(&0));
            }
            *out += "\n";
        }
        if let [a, b] = self.tables.as_slice() {
            for (n, (left, right)) in a
                .chunks_exact(2)
                .zip(b.chunks_exact(2))
                .take(words)
                .enumerate()
            {
                if left == right {
                    continue;
                }
                *out += &format!("diff\t{n}");
                for raw in [left, right] {
                    let word = le(raw);
                    *out += &format!("\t{}\t{word}\t{}", self.offset(raw), self.class(word));
                }
                if n < 2 {
                    *out += "\t-\t0\n";
                } else {
                    let block = self.blocks[n - 2];
                    *out += &format!("\t{}\t{}\n", self.offset(block), block.len());
                }
            }
        }
    }

    fn follow(
        &self,
        entry: &[u8],
        dir: bool,
        size: usize,
        budget: &mut usize,
    ) -> Check<(Vec<usize>, &'static str)> {
        let mut blocks = vec![];
        let mut seen = HashSet::new();
        let mut pos = le(&entry[26..]);
        if !dir && size == 0 && pos == 0 {
            return Ok((blocks, "ok"));
        }
        let reason = loop {
            if !(2..self.blocks.len() + 2).contains(&pos) {
                break "invalid";
            }
            if !seen.insert(pos) {
                break "loop";
            }
            *budget = budget.checked_sub(1).ok_or("claim-limit")?;
            blocks.push(pos);
            let mut values = self.tables.iter().map(|table| le(&table[pos * 2..]));
            let value = values.next().unwrap();
            if values.any(|other| other != value) {
                break "mirror";
            }
            match value {
                0 => break "free",
                1 | 0xfff0..=0xfff6 => break "reserved",
                0xfff7 => break "bad",
                0xfff8.. => {
                    if dir && size != 0 {
                        break "dir-size";
                    }
                    if !dir {
                        let capacity = blocks.len() * self.blocks[0].len();
                        if capacity < size {
                            break "short";
                        }
                        if capacity - size >= self.blocks[0].len() {
                            break "long";
                        }
                    }
                    break "ok";
                }
                _ => pos = value,
            }
        };
        Ok((blocks, reason))
    }
}

fn part(raw: &[u8]) -> Check<&str> {
    let s = std::str::from_utf8(raw)
        .map_err(|_| "name")?
        .trim_end_matches(' ');
    if s.bytes()
        .all(|b| b.is_ascii_graphic() && !b"\"*+,./:;<=>?[\\]|".contains(&b))
    {
        Ok(s)
    } else {
        Err("name")
    }
}

fn runs(blocks: &[usize]) -> String {
    if blocks.is_empty() {
        return "-".into();
    }
    let mut groups: Vec<(usize, usize)> = Vec::new();
    for &n in blocks {
        match groups.last_mut() {
            Some((base, len)) if *base + *len == n => *len += 1,
            _ => groups.push((n, 1)),
        }
    }
    groups
        .iter()
        .map(|(base, len)| format!("{base}+{len}"))
        .collect::<Vec<_>>()
        .join(",")
}

fn long_name(run: &[&[u8]], alias: &[u8]) -> Option<String> {
    if run.is_empty() || run.len() > 20 {
        return None;
    }
    let checksum = alias
        .iter()
        .fold(0u8, |s, b| s.rotate_right(1).wrapping_add(*b));
    let mut units = Vec::new();
    for (index, raw) in run.iter().rev().enumerate() {
        let last = index + 1 == run.len();
        let ordinal = (index + 1) as u8 | if last { 0x40 } else { 0 };
        if raw[0] != ordinal || raw[12] != 0 || raw[13] != checksum || le(&raw[26..]) != 0 {
            return None;
        }
        for area in [&raw[1..11], &raw[14..26], &raw[28..32]] {
            units.extend(area.chunks_exact(2).map(|pair| le(pair) as u16));
        }
    }
    if let Some(i) = units.iter().position(|&u| u == 0) {
        if i <= units.len() - 13 || units[i + 1..].iter().any(|&u| u != 0xffff) {
            return None;
        }
        units.truncate(i);
    }
    if units.len() > 255 || units.contains(&0xffff) {
        return None;
    }
    let name = String::from_utf16(&units).ok()?;
    if name
        .chars()
        .any(|ch| ch < ' ' || "\"*/:<>?\\|".contains(ch))
    {
        return None;
    }
    Some(name)
}

struct Entry {
    slot: usize,
    parent: usize,
    first: usize,
    long: Option<(usize, String)>,
    path: String,
    size: usize,
    dir: bool,
    chain: Vec<usize>,
    reason: &'static str,
}

fn append_slots(rows: &[Entry], text: &mut String) {
    for (i, row) in rows.iter().enumerate() {
        *text += &format!(
            "slot\t{}\t{}\t{}\t{}\t",
            i + 1,
            row.slot,
            row.parent,
            row.first
        );
        if let Some((offset, name)) = &row.long {
            *text += &format!("{offset}\t{name}\n");
        } else {
            *text += "-\t-\n";
        }
    }
}

type Owners = BTreeMap<usize, Vec<usize>>;

fn reverse(rows: &[Entry]) -> Owners {
    let mut result = Owners::new();
    for (i, row) in rows.iter().enumerate() {
        for &c in &row.chain {
            result.entry(c).or_default().push(i + 1);
        }
    }
    result
}

fn csv(values: &BTreeSet<usize>) -> String {
    values
        .iter()
        .map(usize::to_string)
        .collect::<Vec<_>>()
        .join(",")
}

fn append_owners(card: &Card, rows: &[Entry], owners: &Owners, out: &mut String) {
    let mut spans: Vec<(usize, usize, BTreeSet<usize>)> = Vec::new();
    for (&cluster, ids) in owners {
        let group: BTreeSet<_> = ids.iter().map(|id| rows[id - 1].slot).collect();
        match spans.last_mut() {
            Some((base, len, prior)) if *base + *len == cluster && *prior == group => *len += 1,
            _ => spans.push((cluster, 1, group)),
        }
    }
    for (first, count, group) in spans {
        *out += &format!("own\t{first}\t{count}\t{}\n", csv(&group));
    }
    let mut edges = BTreeMap::<_, BTreeSet<_>>::new();
    let mut cycles = BTreeMap::<_, BTreeSet<_>>::new();
    for row in rows {
        for pair in row.chain.windows(2) {
            edges
                .entry((pair[0], pair[1]))
                .or_default()
                .insert(row.slot);
        }
        if row.reason == "loop" {
            let from = *row.chain.last().unwrap();
            let to = le(&card.tables[0][from * 2..]);
            assert!(row.chain.contains(&to));
            cycles.entry((from, to)).or_default().insert(row.slot);
            edges.entry((from, to)).or_default().insert(row.slot);
        }
    }
    for (tag, pairs) in [("edge", edges), ("loop", cycles)] {
        for ((a, b), group) in pairs {
            if tag == "loop" || group.len() > 1 {
                *out += &format!("{tag}\t{a}\t{b}\t{}\n", csv(&group));
            }
        }
    }
}

fn append_orphans(card: &Card, owners: &Owners, out: &mut String) {
    let end = card.blocks.len() + 2;
    let words: Vec<_> = card.tables[0].chunks_exact(2).take(end).map(le).collect();
    let right = card.tables.last().unwrap();
    let mut state = vec![""; end];
    let mut pool = BTreeSet::new();
    for c in 2..end {
        state[c] = if owners.contains_key(&c) {
            "claimed"
        } else if words[c] != le(&right[2 * c..]) {
            "uncertain"
        } else {
            match card.class(words[c]) {
                "link" | "end" | "invalid" => {
                    pool.insert(c);
                    "orphan"
                }
                tag => tag,
            }
        };
    }
    *out += "space";
    for name in ["claimed", "orphan", "free", "bad", "reserved", "uncertain"] {
        *out += &format!("\t{}", state.iter().filter(|&&s| s == name).count());
    }
    let shared = owners.values().filter(|set| set.len() > 1).count();
    *out += &format!("\t{shared}\n");
    for name in ["bad", "reserved"] {
        let ids: Vec<_> = (2..end).filter(|&c| state[c] == name).collect();
        *out += &format!("{name}\t{}\n", runs(&ids));
    }
    let mut counts = BTreeMap::new();
    for &c in &pool {
        if pool.contains(&words[c]) {
            *counts.entry(words[c]).or_insert(0usize) += 1;
        }
    }
    for (c, n) in &counts {
        if *n > 1 {
            *out += &format!("join\t{c}\t{n}\n");
        }
    }
    let mut pending = pool.clone();
    let heads = pool.iter().filter(|&c| !counts.contains_key(c));
    for &start in heads.chain(pool.iter()) {
        if !pending.contains(&start) {
            continue;
        }
        let mut path = Vec::new();
        let mut seen = HashSet::new();
        let mut node = start;
        while pending.remove(&node) {
            path.push(node);
            seen.insert(node);
            node = words[node];
        }
        let tag = if node >= end {
            card.class(node)
        } else if seen.contains(&node) {
            "cycle"
        } else if pool.contains(&node) {
            "join"
        } else {
            state[node]
        };
        *out += &format!("orphan\t{}\t{tag}\t{node}\n", runs(&path));
    }
    assert!(pending.is_empty());
}

// A damaged terminal link taints its source. For a cycle, taint the
// whole repeated component, including the initial visit to its head.
fn readable<'a>(card: &Card, row: &'a Entry, owners: &Owners) -> &'a [usize] {
    let path = &row.chain;
    let bound = match row.reason {
        "loop" => {
            let start = le(&card.tables[0][2 * path.last().unwrap()..]);
            path.iter().position(|&c| c == start).unwrap()
        }
        "bad" | "reserved" | "free" | "invalid" | "mirror" => path.len().saturating_sub(1),
        _ => path.len(),
    };
    let limit = bound.min(row.size.div_ceil(card.blocks[0].len()));
    let cut = path[..limit].iter().position(|n| owners[n].len() > 1);
    &path[..cut.unwrap_or(limit)]
}

fn append_plans(card: &Card, rows: &[Entry], owners: &Owners, out: &mut String) {
    for row in rows.iter().filter(|r| !r.dir) {
        let mut left = row.size;
        let mut spans: Vec<(usize, usize)> = Vec::new();
        for &c in readable(card, row, owners) {
            let block = card.blocks[c - 2];
            let at = card.offset(block);
            let len = left.min(block.len());
            match spans.last_mut() {
                Some((base, n)) if *base + *n == at => *n += len,
                _ => spans.push((at, len)),
            }
            left -= len;
        }
        let mut parts: Vec<_> = spans.iter().map(|(a, n)| format!("{a}+{n}")).collect();
        if parts.is_empty() {
            parts.push("-".into());
        }
        *out += &format!(
            "plan\t{}\t{}\t{}\t{}\n",
            row.slot,
            row.size,
            row.size - left,
            parts.join(",")
        );
    }
}

fn number(s: &str) -> Check<usize> {
    s.parse::<usize>().map_err(|_| "plan")
}

// Consume the candidate's numeric ranges. Independently visit the snapshot's
// actual cluster slices and compare both their physical positions and bytes.
fn verify_plans(card: &Card) -> Check<String> {
    let mut input = String::new();
    std::io::stdin()
        .take(1_048_577)
        .read_to_string(&mut input)
        .map_err(|_| "plan")?;
    if input.len() > 1_048_576 || (!input.is_empty() && !input.ends_with('\n')) {
        return Err("plan");
    }
    let rows = scan(card)?;
    let owners = reverse(&rows);
    let mut plans = input.split_terminator('\n');
    let mut files = 0;
    let mut bytes = 0;
    for row in rows.iter().filter(|r| !r.dir) {
        let fields: Vec<_> = plans.next().ok_or("plan")?.split('\t').collect();
        if fields.len() != 5
            || fields[0] != "plan"
            || number(fields[1])? != row.slot
            || number(fields[2])? != row.size
        {
            return Err("plan");
        }
        let path = readable(card, row, &owners);
        let unit = card.blocks[0].len();
        let expected = row.size.min(path.len() * unit);
        if number(fields[3])? != expected || (fields[4] == "-") != path.is_empty() {
            return Err("plan");
        }
        let mut reconstructed = Vec::new();
        if !path.is_empty() {
            for part in fields[4].split(',') {
                let (start, count) = part.split_once('+').ok_or("plan")?;
                let (start, count) = (number(start)?, number(count)?);
                if count == 0 || count > expected - reconstructed.len() {
                    return Err("plan");
                }
                let end = start.checked_add(count).ok_or("plan")?;
                let bytes = card.volume.get(start..end).ok_or("plan")?;
                for (i, segment) in bytes.chunks(unit).enumerate() {
                    let position = reconstructed.len();
                    let block = card.blocks[path[position / unit] - 2];
                    if start + i * unit != card.offset(block)
                        || segment.len() != unit.min(expected - position)
                    {
                        return Err("plan");
                    }
                    reconstructed.extend_from_slice(segment);
                }
            }
        }
        if reconstructed.len() != expected {
            return Err("plan");
        }
        for (&cluster, got) in path.iter().zip(reconstructed.chunks(unit)) {
            let actual = card.blocks[cluster - 2];
            if &actual[..got.len()] != got {
                return Err("plan");
            }
        }
        bytes += expected;
        files += 1;
    }
    if plans.next().is_some() {
        return Err("plan");
    }
    Ok(format!("verified\t{files}\t{bytes}\n"))
}

fn alias(row: &Entry) -> &str {
    row.path.rsplit('/').next().unwrap()
}

fn long_text(row: &Entry) -> &str {
    row.long.as_ref().map(|(_, s)| s.as_str()).unwrap_or("")
}

fn evidence<'a>(card: &Card, rows: &'a [Entry]) -> BTreeMap<usize, (&'a Entry, String, bool)> {
    let owners = reverse(rows);
    rows.iter()
        .map(|row| {
            let shared = row.chain.iter().any(|c| owners[c].len() > 1);
            let tag = if row.dir { "D" } else { "F" };
            let flags = if shared { "shared" } else { "unique" };
            let text = format!(
                "{tag}|{}|{}|{}|{}|{}|{}|{flags}|{}|{}|{}",
                alias(row),
                long_text(row),
                row.size,
                row.first,
                runs(&row.chain),
                row.reason,
                row.parent,
                card.offset(card.blocks[0]),
                card.blocks[0].len()
            );
            (row.slot, (row, text, row.reason == "ok" && !shared))
        })
        .collect()
}

fn compare_cards(before: &Card, after: &Card) -> Check<String> {
    let left = scan(before)?;
    let right = scan(after)?;
    let a = evidence(before, &left);
    let b = evidence(after, &right);
    let same_layout = before.offset(before.blocks[0]) == after.offset(after.blocks[0])
        && before.blocks[0].len() == after.blocks[0].len();
    let mut out = String::new();
    for at in a.keys().chain(b.keys()).copied().collect::<BTreeSet<_>>() {
        match (a.get(&at), b.get(&at)) {
            (None, Some((_, new, _))) => out += &format!("delta\t{at}\tadd\t-\t{new}\n"),
            (Some((_, old, _)), None) => out += &format!("delta\t{at}\tremove\t{old}\t-\n"),
            (Some((x, old, ok_a)), Some((y, new, ok_b))) if old != new => {
                let labels = (alias(x), long_text(x)) == (alias(y), long_text(y));
                let allocation = x.chain == y.chain;
                let tag = if !ok_a || !ok_b || !same_layout || x.parent != y.parent {
                    "uncertain"
                } else if x.dir != y.dir {
                    "reuse"
                } else if x.chain.is_empty() || y.chain.is_empty() {
                    "uncertain"
                } else {
                    match (labels, allocation, x.size == y.size) {
                        (true, true, false) => "size",
                        (false, true, true) => "rename",
                        (true, false, true) => "move",
                        (false, false, _) => "reuse",
                        _ => "uncertain",
                    }
                };
                out += &format!("delta\t{at}\t{tag}\t{old}\t{new}\n");
            }
            _ => {}
        }
    }
    Ok(out)
}

fn fold_bytes(state: u64, input: &[u8]) -> u64 {
    input.iter().fold(state, |s, b| {
        (s ^ u64::from(*b)).wrapping_mul(1099511628211)
    })
}

fn token(stamp: u64, record: &[u8], next: usize) -> u64 {
    let state = fold_bytes(stamp, &record[..20]);
    fold_bytes(state, &(next as u32).to_le_bytes()).max(1)
}

fn query(card: &Card, image: &[u8]) -> Check<String> {
    let mut request = Vec::new();
    if !std::fs::symlink_metadata("query.bin").is_ok_and(|m| m.is_file()) {
        return Err("io");
    }
    std::fs::File::open("query.bin")
        .map_err(|_| "io")?
        .take(4 + 36 * 512 + 1)
        .read_to_end(&mut request)
        .map_err(|_| "io")?;
    if !request.starts_with(b"FQ1\0")
        || request.len() > 4 + 36 * 512
        || request.len() == 4
        || (request.len() - 4) % 36 != 0
    {
        return Err("query");
    }
    let rows = scan(card)?;
    let owners = reverse(&rows);
    let checksum = fold_bytes(14695981039346656037, image);
    let mut out = String::new();
    for (i, rec) in request[4..].chunks_exact(36).enumerate() {
        let fields: Vec<_> = rec[..28].chunks_exact(4).map(dword).collect();
        let [parent, kind, low, high, limit, mut start, all] =
            <[usize; 7]>::try_from(fields).unwrap();
        let supplied = u64::from_le_bytes(rec[28..].try_into().unwrap());
        if kind > 7 || !(1..=128).contains(&limit) || all > 1 {
            return Err("query");
        }
        if low >= high || high > card.volume.len() {
            return Err("interval");
        }
        let matches = rows
            .iter()
            .filter(|row| {
                if parent != 0xffffffff && parent != row.parent {
                    return false;
                }
                let shared = row.chain.iter().any(|c| owners[c].len() > 1);
                let selected = match kind {
                    0 => true,
                    1 => row.reason == "ok" && !shared,
                    2 => row.reason != "ok",
                    3 => shared,
                    4 => row.reason == "mirror",
                    5 => row.reason == "loop",
                    6 => row.reason == "bad",
                    7 => row.reason == "short",
                    _ => unreachable!(),
                };
                let overlaps = |at: usize, size: usize| at < high && low < at + size;
                selected
                    && (overlaps(row.slot, 32)
                        || row.chain.iter().any(|&id| {
                            let data = card.blocks[id - 2];
                            overlaps(card.offset(data), data.len())
                        }))
            })
            .map(|row| row.slot)
            .collect::<Vec<_>>();
        if (start == 0 && supplied != 0)
            || (start > 0 && (start >= matches.len() || supplied != token(checksum, rec, start)))
        {
            return Err("continuation");
        }
        loop {
            let end = matches.len().min(start + limit);
            let (next, stamp) = if end < matches.len() {
                (end, token(checksum, rec, end))
            } else {
                (0, 0)
            };
            let mut listing = matches[start..end]
                .iter()
                .map(usize::to_string)
                .collect::<Vec<_>>()
                .join(",");
            if listing.is_empty() {
                listing.push('-');
            }
            out += &format!("page\t{i}\t{start}\t{next}\t{stamp}\t{listing}\n");
            if all == 0 || next == 0 {
                break;
            }
            start = next;
        }
    }
    Ok(out)
}

enum Work<'a> {
    Entries(&'a [u8], String, usize),
    Cluster(usize, String, usize),
}

fn scan(card: &Card) -> Check<Vec<Entry>> {
    enumerate(card, &mut BTreeSet::new())
}

fn enumerate(card: &Card, sectors: &mut BTreeSet<usize>) -> Check<Vec<Entry>> {
    let mut work = vec![Work::Entries(card.root, String::new(), 0)];
    let mut visited = HashSet::new();
    let mut rows = vec![];
    let mut pending = vec![Vec::<&[u8]>::new(); 17];
    let mut parents = [0usize; 17];
    let mut claims = 8192;
    let mut slots = 0;
    // A directory's pending continuations have the same depth and parent.
    while let Some(item) = work.pop() {
        let (data, parent, depth) = match item {
            Work::Entries(bytes, path, depth) => (bytes, path, depth),
            Work::Cluster(n, path, depth) => {
                if !visited.insert(n) {
                    work.truncate(work.partition_point(|x| x.depth() < depth));
                    continue;
                }
                (card.blocks[n - 2], path, depth)
            }
        };
        if data.is_empty() {
            continue;
        }
        slots += 1;
        if slots > 4096 {
            return Err("slot-limit");
        }
        let (e, tail) = data.split_at(32);
        sectors.insert(card.offset(e) / 512);
        if e[0] == 0 {
            work.truncate(work.partition_point(|x| x.depth() < depth));
            continue;
        }
        work.push(Work::Entries(tail, parent.clone(), depth));
        let run = &mut pending[depth];
        if e[0] != 229 && e[11] == 15 {
            if e[0] & 0x40 != 0 || run.len() == 20 {
                run.clear();
            }
            run.push(e);
            continue;
        }
        let long = long_name(run, &e[..11]).map(|name| (card.offset(run[0]), name));
        run.clear();
        if e[0] == 229 || e[11] & 8 != 0 || matches!(&e[..11], b".          " | b"..         ") {
            continue;
        }
        if rows.len() == 128 {
            return Err("entry-limit");
        }
        let base = part(&e[..8])?;
        if base.is_empty() {
            return Err("name");
        }
        let suffix = part(&e[8..11])?;
        let mut path = format!("{parent}/{base}");
        if !suffix.is_empty() {
            path += ".";
            path += suffix;
        }
        let size = dword(&e[28..]);
        let dir = e[11] & 16 != 0;
        let slot = card.offset(e);
        let (chain, reason) = card.follow(e, dir, size, &mut claims)?;
        if dir {
            if depth == 16 {
                return Err("depth-limit");
            }
            parents[depth + 1] = slot;
            pending[depth + 1].clear();
            for &c in chain.iter().rev() {
                work.push(Work::Cluster(c, path.clone(), depth + 1));
            }
        }
        rows.push(Entry {
            slot,
            parent: parents[depth],
            first: le(&e[26..]),
            long,
            path,
            size,
            dir,
            chain,
            reason,
        });
    }
    Ok(rows)
}

fn index(card: &Card) -> Check<String> {
    let mut sectors = BTreeSet::new();
    let rows = enumerate(card, &mut sectors)?;
    let owners = reverse(&rows);
    let mut conflicts = vec![BTreeSet::new(); rows.len()];
    for group in owners.values().filter(|list| list.len() > 1) {
        for &id in group {
            conflicts[id - 1].extend(group.iter().copied().filter(|&other| other != id));
        }
    }
    let mut text = String::new();
    for (i, (row, peers)) in rows.iter().zip(conflicts).enumerate() {
        let kind = if row.dir { "D" } else { "F" };
        text += &format!(
            "{}\t{kind}\t{}\t{}\t{}\t{}",
            i + 1,
            row.path,
            row.size,
            runs(&row.chain),
            row.reason
        );
        if !peers.is_empty() {
            text += "+shared=";
            text += &peers
                .iter()
                .map(usize::to_string)
                .collect::<Vec<_>>()
                .join(",");
        }
        text += "\n";
    }
    card.append_map(&mut text);
    card.append_copies(&mut text);
    append_slots(&rows, &mut text);
    append_owners(card, &rows, &owners, &mut text);
    append_orphans(card, &owners, &mut text);
    append_plans(card, &rows, &owners, &mut text);
    // Expected metadata requests of a sector reader. This oracle took a snapshot.
    let blocks = sectors.len() + 1;
    let tables = card.tables.len();
    let bytes = 512 * blocks + 2 * tables * (card.blocks.len() + 2);
    text += &format!("work\t{}\t{bytes}\n", blocks + tables);
    Ok(text)
}

impl Work<'_> {
    fn depth(&self) -> usize {
        match self {
            Self::Entries(_, _, n) | Self::Cluster(_, _, n) => *n,
        }
    }
}

fn read_image(name: &str) -> Check<Vec<u8>> {
    // The witness accepts only stable generated regular files.
    if !std::fs::symlink_metadata(name).is_ok_and(|m| m.is_file()) {
        return Err("io");
    }
    let mut image = Vec::new();
    std::fs::File::open(name)
        .map_err(|_| "io")?
        .take((8 << 20) + 1)
        .read_to_end(&mut image)
        .map_err(|_| "io")?;
    Ok(image)
}

fn run() -> Check<String> {
    let image = read_image("card.img")?;
    let mode = std::env::args().nth(1);
    if mode.as_deref() == Some("--geometry") {
        let b = image.get(..512).ok_or("truncated")?;
        return Ok(format!(
            "{} {} {} {} {} {} {} {}\n",
            le(&b[11..]),
            b[13],
            le(&b[14..]),
            b[16],
            le(&b[17..]),
            le(&b[19..]),
            le(&b[22..]),
            dword(&b[32..])
        ));
    }
    let card = Card::parse(&image)?;
    match mode.as_deref() {
        None => index(&card),
        Some("--verify") => verify_plans(&card),
        Some("query") => query(&card, &image),
        Some("compare") => {
            let after = read_image("after.img")?;
            compare_cards(&card, &Card::parse(&after)?)
        }
        _ => Err("usage"),
    }
}

fn main() {
    match run() {
        Ok(output) => print!("{output}"),
        Err(code) => {
            eprintln!("{code}");
            std::process::exit(2);
        }
    }
}
