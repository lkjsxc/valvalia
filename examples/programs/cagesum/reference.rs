// Independent count oracle. The node budget belongs to the other search.
mod batch;
mod difficulty;
mod explain;
mod journal;
mod proof;
mod reader;
mod residual;
mod source;
mod validator;
use std::io::{self, BufRead};

struct Puzzle {
    n: usize,
    side: usize,
    grid: Vec<usize>,
    cages: Vec<(usize, Vec<usize>)>,
}

fn number(s: &str) -> Option<usize> {
    if s.len() > 9 || !s.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    s.parse().ok()
}

fn parse(line: &[u8]) -> Option<Puzzle> {
    let mut fields = std::str::from_utf8(line).ok()?.split(' ');
    let n = number(fields.next()?)?;
    let side = match n {
        4 => 2,
        9 => 3,
        _ => return None,
    };
    number(fields.next()?)?;
    let grid: Vec<_> = fields
        .next()?
        .bytes()
        .map(|b| match b {
            b'.' => Some(0),
            b'1'..=b'9' if usize::from(b - b'0') <= n => Some(usize::from(b - b'0')),
            _ => None,
        })
        .collect::<Option<_>>()?;
    if grid.len() != n * n {
        return None;
    }
    let mut cages = Vec::new();
    let mut seen = vec![false; n * n];
    for cage in fields {
        let (sum, cells) = cage.split_once(':')?;
        let sum = number(sum)?;
        if !(1..=n * (n + 1) / 2).contains(&sum) {
            return None;
        }
        let mut indices = Vec::new();
        for cell in cells.split(',') {
            let i = number(cell)?;
            if std::mem::replace(seen.get_mut(i)?, true) {
                return None;
            }
            indices.push(i);
        }
        if indices.len() > n {
            return None;
        }
        cages.push((sum, indices));
    }
    seen.into_iter().all(|x| x).then_some(Puzzle {
        n,
        side,
        grid,
        cages,
    })
}

// Fill one entire cage at a time, smallest free count first. Try digits
// descending, testing peers directly and checking sums as integers.
fn search(
    p: &Puzzle,
    grid: &mut [usize],
    c: usize,
    offset: usize,
    total: usize,
    found: &mut Vec<String>,
) {
    if c == p.cages.len() {
        found.push(grid.iter().map(|&d| char::from(b'0' + d as u8)).collect());
        return;
    }
    let (target, cells) = &p.cages[c];
    if offset == cells.len() {
        if total == *target {
            search(p, grid, c + 1, 0, 0, found);
        }
        return;
    }
    let i = cells[offset];
    let peer = |j| {
        i / p.n == j / p.n
            || i % p.n == j % p.n
            || (i / p.n / p.side == j / p.n / p.side && i % p.n / p.side == j % p.n / p.side)
    };
    for d in (1..=p.n).rev() {
        if p.grid[i] != 0 && p.grid[i] != d {
            continue;
        }
        let left = cells.len() - offset - 1;
        if total + d + left > *target || total + d + left * p.n < *target {
            continue;
        }
        if cells.iter().any(|&j| grid[j] == d)
            || grid.iter().enumerate().any(|(j, &x)| x == d && peer(j))
        {
            continue;
        }
        grid[i] = d;
        search(p, grid, c, offset + 1, total + d, found);
        grid[i] = 0;
        if found.len() == 2 {
            return;
        }
    }
}

// Check the final values without using the search's peer relation or
// traversal order. Sorting a unit must recover the exact digit alphabet.
fn valid(p: &Puzzle, text: &str) -> bool {
    if text.len() != p.n * p.n || !text.bytes().all(|b| b.is_ascii_digit()) {
        return false;
    }
    let g: Vec<_> = text.bytes().map(|b| usize::from(b - b'0')).collect();
    if p.grid.iter().zip(&g).any(|(&a, &b)| a != 0 && a != b) {
        return false;
    }
    let unit = |mut v: Vec<usize>| {
        v.sort_unstable();
        v.into_iter().eq(1..=p.n)
    };
    for k in 0..p.n {
        if !unit(g[k * p.n..(k + 1) * p.n].to_vec())
            || !unit(g.iter().skip(k).step_by(p.n).copied().collect())
        {
            return false;
        }
        let top = (k / p.side) * p.side * p.n + (k % p.side) * p.side;
        let mut block = Vec::new();
        for row in 0..p.side {
            let start = top + row * p.n;
            block.extend_from_slice(&g[start..start + p.side]);
        }
        if !unit(block) {
            return false;
        }
    }
    p.cages.iter().all(|(sum, cells)| {
        let mut v: Vec<_> = cells.iter().map(|&i| g[i]).collect();
        v.sort_unstable();
        v.windows(2).all(|w| w[0] != w[1]) && v.iter().sum::<usize>() == *sum
    })
}

fn solutions(p: &mut Puzzle) -> Vec<String> {
    p.cages
        .sort_by_key(|(_, cells)| cells.iter().filter(|&&i| p.grid[i] == 0).count());
    let mut found = vec![];
    search(p, &mut vec![0; p.grid.len()], 0, 0, 0, &mut found);
    found
}

// Check the mathematical part of a classifier record. Exact work accounting
// and ordered discovery are separately replayed by the Python snapshot search.
fn result_ok(line: &[u8]) -> bool {
    let Some((case, report)) = std::str::from_utf8(line)
        .ok()
        .and_then(|s| s.split_once('\t'))
    else {
        return false;
    };
    let Some(mut p) = parse(case.as_bytes()) else {
        return report == "error";
    };
    let fields: Vec<_> = report.split(' ').collect();
    if fields.len() < 2 || number(fields[1]).is_none() {
        return false;
    }
    let witnesses = &fields[2..];
    if !witnesses.iter().all(|w| valid(&p, w)) {
        return false;
    }
    let found = solutions(&mut p);
    match (fields[0], witnesses) {
        ("exhausted", [] | [_]) => true,
        ("none", []) => found.is_empty(),
        ("unique", [a]) => found.len() == 1 && found[0] == *a,
        ("multiple", [a, b]) => found.len() == 2 && a != b,
        _ => false,
    }
}

fn main() {
    let mode = std::env::args().nth(1);
    for line in io::stdin().lock().split(b'\n') {
        let line = line.unwrap();
        if mode.as_deref() == Some("journal") {
            println!("{}", journal::check(&line));
            continue;
        }
        if mode.as_deref() == Some("source") {
            println!("{}", source::validate(&line));
            continue;
        }
        if mode.as_deref() == Some("proof") {
            println!("{}", proof::replay(&line));
            continue;
        }
        if mode.as_deref() == Some("trace") {
            println!("{}", explain::replay(&line));
            continue;
        }
        if mode.as_deref() == Some("result") {
            println!("{}", result_ok(&line));
            continue;
        }
        if mode.as_deref() == Some("verify") {
            let ok = std::str::from_utf8(&line)
                .ok()
                .and_then(|s| s.split_once('\t'))
                .and_then(|(case, grid)| parse(case.as_bytes()).map(|p| valid(&p, grid)))
                .unwrap_or(false);
            println!("{ok}");
            continue;
        }
        if let Some(body) = line.strip_prefix(b"L\t") {
            println!("{}", batch::replay(body).unwrap_or("error"));
            continue;
        }
        if let Some(body) = line.strip_prefix(b"M\t") {
            println!("{}", difficulty::record(body).as_deref().unwrap_or("error"));
            continue;
        }
        if let Some(body) = line.strip_prefix(b"A\t") {
            println!("{}", difficulty::check(body).unwrap_or("error"));
            continue;
        }
        if let Some(body) = line.strip_prefix(b"J\t") {
            println!("{}", journal::record(body).as_deref().unwrap_or("error"));
            continue;
        }
        if let Some(body) = line.strip_prefix(b"G\t") {
            println!("{}", source::record(body).as_deref().unwrap_or("error"));
            continue;
        }
        if let Some(body) = line.strip_prefix(b"K\t") {
            println!("{}", reader::check(body));
            continue;
        }
        if let Some(body) = line.strip_prefix(b"P\t") {
            println!("{}", proof::record(body).as_deref().unwrap_or("error"));
            continue;
        }
        if let Some(body) = line.strip_prefix(b"T\t") {
            println!("{}", explain::show(body).as_deref().unwrap_or("error"));
            continue;
        }
        if let Some(body) = line.strip_prefix(b"C\t") {
            println!("{}", residual::table(body).as_deref().unwrap_or("error"));
            continue;
        }
        if let Some(body) = line.strip_prefix(b"U\t") {
            println!("{}", residual::audit(body).as_deref().unwrap_or("error"));
            continue;
        }
        if let Some(body) = line.strip_prefix(b"V\t") {
            println!("{}", validator::reduce(body));
            continue;
        }
        let Some(mut p) = parse(&line) else {
            println!("error");
            continue;
        };
        match solutions(&mut p).as_slice() {
            [] => println!("none"),
            [a] => println!("unique {a}"),
            [a, b] => println!("multiple {a} {b}"),
            _ => unreachable!(),
        }
    }
}
