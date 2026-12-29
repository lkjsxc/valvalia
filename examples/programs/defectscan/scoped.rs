// Independent Rust witness. Workers reuse local indices on every line.
// The owner uses one slot per column to find contacts across all strips.
use std::collections::BTreeMap;
use std::fmt::Write;
use std::io::{self, BufRead};
use std::thread;

#[derive(Clone, Copy)]
struct Span {
    row: usize,
    strip: usize,
    local: usize,
    left: usize,
    right: usize,
}

fn label(row: usize, strip: usize, marks: &[u8], start: usize, stop: usize) -> Vec<Span> {
    let mut runs = Vec::new();
    let mut x = start;
    while x < stop {
        if marks[x] == b'.' {
            x += 1;
            continue;
        }
        let left = x;
        while x < stop && marks[x] == b'#' {
            x += 1;
        }
        runs.push(Span {
            row,
            strip,
            local: runs.len(),
            left,
            right: x,
        });
    }
    runs
}

fn gather(row: usize, marks: &[u8], boundaries: &[usize], scoped: bool) -> Vec<Vec<Span>> {
    let produce = |(id, cut): (usize, &[usize])| label(row, id, marks, cut[0], cut[1]);
    let pieces = boundaries.windows(2).enumerate();
    if scoped {
        thread::scope(|scope| {
            let tasks: Vec<_> = pieces.map(|p| scope.spawn(move || produce(p))).collect();
            tasks.into_iter().map(|job| job.join().unwrap()).collect()
        })
    } else {
        pieces.map(produce).collect()
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
struct Group {
    key: (usize, usize),
    n: usize,
    left: usize,
    bottom: usize,
    right: usize,
    perimeter: usize,
}

impl Group {
    fn new(s: Span) -> Self {
        let n = s.right - s.left;
        Self {
            key: (s.row, s.left),
            n,
            left: s.left,
            bottom: s.row + 1,
            right: s.right,
            perimeter: 2 * n + 2,
        }
    }

    fn combine(&mut self, b: &Group) {
        self.key = self.key.min(b.key);
        self.n += b.n;
        self.left = self.left.min(b.left);
        self.right = self.right.max(b.right);
        self.bottom = self.bottom.max(b.bottom);
        self.perimeter += b.perimeter;
    }

    fn publish(&self, output: &mut String) {
        let (y, x) = self.key;
        writeln!(
            output,
            "group {y} {x} {} {y} {} {} {} {}",
            self.n, self.left, self.bottom, self.right, self.perimeter
        )
        .unwrap();
    }
}

struct Forest {
    up: Vec<usize>,
    groups: Vec<Group>,
}

impl Forest {
    fn root(&mut self, mut id: usize) -> usize {
        while self.up[id] != id {
            self.up[id] = self.up[self.up[id]];
            id = self.up[id];
        }
        id
    }

    fn join(&mut self, a: usize, b: Option<usize>, sides: usize) {
        let Some(other) = b else { return };
        let (a, b) = (self.root(a), self.root(other));
        if a != b {
            self.up[b] = a;
            let old = self.groups[b].clone();
            self.groups[a].combine(&old);
        }
        self.groups[a].perimeter -= sides;
    }
}

fn scan(rows: &[String], rule: usize, cuts: &[usize], scoped: bool, trace: bool) -> String {
    let width = *cuts.last().unwrap();
    let mut live = Vec::new();
    let mut old = vec![None; width];
    let mut result = String::new();
    let (mut count, mut area, mut length) = (0, 0, 0);
    for y in 0..=rows.len() {
        let batches = if y == rows.len() {
            vec![]
        } else {
            gather(y, rows[y].as_bytes(), cuts, scoped)
        };
        let mut next = vec![None; width];
        let mut forest = Forest {
            up: (0..live.len()).collect(),
            groups: live,
        };
        for (slot, batch) in batches.iter().enumerate() {
            for (local, &span) in batch.iter().enumerate() {
                assert_eq!((span.row, span.strip, span.local), (y, slot, local));
                let id = forest.groups.len();
                forest.groups.push(Group::new(span));
                forest.up.push(id);
                if span.left > 0 {
                    forest.join(id, next[span.left - 1], 2);
                }
                for x in span.left..span.right {
                    next[x] = Some(id);
                    forest.join(id, old[x], 2);
                    if rule == 8 {
                        if x > 0 {
                            forest.join(id, old[x - 1], 0);
                        }
                        if x + 1 < width {
                            forest.join(id, old[x + 1], 0);
                        }
                    }
                }
            }
        }
        let mut dense = BTreeMap::new();
        live = Vec::new();
        for id in next.iter_mut().flatten() {
            let root = forest.root(*id);
            *id = *dense.entry(root).or_insert_with(|| {
                live.push(forest.groups[root].clone());
                live.len() - 1
            });
        }
        if trace {
            for span in batches.iter().flatten() {
                let k = live[next[span.left].unwrap()].key;
                writeln!(
                    result,
                    "key {y} {} {} {} {} {} {}",
                    span.strip, span.local, span.left, span.right, k.0, k.1
                )
                .unwrap();
            }
        }
        let mut closed: Vec<_> = forest
            .groups
            .into_iter()
            .enumerate()
            .filter(|(i, _)| forest.up[*i] == *i && !dense.contains_key(i))
            .map(|(_, g)| g)
            .collect();
        closed.sort_by_key(|g| g.key);
        for g in &closed {
            g.publish(&mut result);
            count += 1;
            area += g.n;
            length += g.perimeter;
        }
        if y == rows.len() {
            writeln!(result, "end {count} {area} {length}").unwrap();
        } else {
            writeln!(result, "row {y} {}", closed.len()).unwrap();
        }
        old = next;
    }
    result
}

fn main() {
    let scoped = !std::env::args().any(|a| a == "--serial");
    let mut lines = io::stdin().lock().lines().map(Result::unwrap);
    while let Some(header) = lines.next() {
        let mut parts = header.split_ascii_whitespace();
        let width: usize = parts.next().unwrap().parse().unwrap();
        let rule = parts.next().unwrap_or("4").parse().unwrap();
        let mut cuts = vec![0];
        let field = parts.next().unwrap_or("-");
        if field != "-" {
            cuts.extend(field.split(',').map(|x| x.parse::<usize>().unwrap()));
        }
        cuts.push(width);
        let trace = parts.next() == Some("trace");
        let rows: Vec<_> = lines.by_ref().take_while(|s| s != "end").collect();
        print!("{}", scan(&rows, rule, &cuts, scoped, trace));
    }
}
