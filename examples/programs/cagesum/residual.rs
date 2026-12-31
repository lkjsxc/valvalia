// Derive the reference sets from ascending combinations of the available
// digits. This reducer keeps no incremental candidate or undo state.
use crate::{number, parse, valid, Puzzle};
use std::collections::BTreeMap;
use std::fmt::Write;

fn groups(available: usize) -> BTreeMap<(usize, usize), Vec<usize>> {
    fn choose(
        digits: &[usize],
        taken: &mut Vec<usize>,
        result: &mut BTreeMap<(usize, usize), Vec<usize>>,
    ) {
        let sum = taken.iter().sum();
        let mask = taken.iter().fold(0, |bits, d| bits | 1 << (d - 1));
        result.entry((taken.len(), sum)).or_default().push(mask);
        for (i, &d) in digits.iter().enumerate() {
            taken.push(d);
            choose(&digits[i + 1..], taken, result);
            taken.pop();
        }
    }
    let digits: Vec<_> = (1..=9)
        .filter(|d| available & (1 << (d - 1)) != 0)
        .collect();
    let mut result = BTreeMap::new();
    choose(&digits, &mut vec![], &mut result);
    result
}

pub fn table(body: &[u8]) -> Option<String> {
    let (width, raw) = std::str::from_utf8(body).ok()?.split_once('\t')?;
    let n = number(width)?;
    let unused = number(raw)?;
    if !matches!(n, 4 | 9) || unused >= 1 << n {
        return None;
    }
    let mut out = String::new();
    for ((left, target), mut members) in groups(unused) {
        members.sort_unstable();
        let union = members.iter().fold(0, |a, b| a | b);
        if !out.is_empty() {
            out.push(' ');
        }
        write!(out, "{left}/{target}/{union}=").ok()?;
        for (i, set) in members.into_iter().enumerate() {
            if i > 0 {
                out.push(',');
            }
            write!(out, "{set}").ok()?;
        }
    }
    Some(out)
}

pub struct View {
    row: usize,
    column: usize,
    square: usize,
    available: usize,
    left: usize,
    pub target: usize,
    pub support: usize,
    pub raw: usize,
    pub mask: usize,
}

fn bit(d: usize) -> usize {
    if d == 0 {
        0
    } else {
        1 << (d - 1)
    }
}

// Test existence directly, branching on whether to include each digit.
// Use the actual remaining target, independent of the table above.
fn support(n: usize, available: usize, count: usize, total: usize) -> usize {
    fn exists(pool: usize, count: usize, total: usize) -> bool {
        if count == 0 {
            return total == 0;
        }
        if pool == 0 || pool.count_ones() < count as u32 || total == 0 {
            return false;
        }
        let d = pool.trailing_zeros() as usize + 1;
        let rest = pool & (pool - 1);
        d <= total && (exists(rest, count - 1, total - d) || exists(rest, count, total))
    }
    let mut mask = 0;
    for d in 1..=n {
        if available & bit(d) != 0
            && count > 0
            && total >= d
            && exists(available ^ bit(d), count - 1, total - d)
        {
            mask |= bit(d);
        }
    }
    mask
}

pub fn view(p: &Puzzle, grid: &[usize], i: usize) -> Option<View> {
    let n = p.n;
    if *grid.get(i)? != 0 {
        return None;
    }
    let full = (1 << n) - 1;
    let (mut row, mut column, mut square) = (0, 0, 0);
    for (j, &v) in grid.iter().enumerate() {
        if i / n == j / n {
            row |= bit(v);
        }
        if i % n == j % n {
            column |= bit(v);
        }
        if i / n / p.side == j / n / p.side && i % n / p.side == j % n / p.side {
            square |= bit(v);
        }
    }
    let (total, cells) = p.cages.iter().find(|(_, cells)| cells.contains(&i))?;
    let left = cells.iter().filter(|&&j| grid[j] == 0).count();
    let target = total.checked_sub(cells.iter().map(|&j| grid[j]).sum())?;
    let available = cells.iter().fold(full, |mask, &j| mask & !bit(grid[j]));
    let support = support(n, available, left, target);
    let raw = full & !(row | column | square);
    Some(View {
        row,
        column,
        square,
        available,
        left,
        target,
        support,
        raw,
        mask: raw & support,
    })
}

pub fn audit(body: &[u8]) -> Option<String> {
    let mut parts = std::str::from_utf8(body).ok()?.split('\t');
    let p = parse(parts.next()?.as_bytes())?;
    let answer = parts.next()?;
    let order = parts
        .next()?
        .split(',')
        .map(number)
        .collect::<Option<Vec<_>>>()?;
    if parts.next().is_some()
        || !valid(&p, answer)
        || order.len() != p.grid.len()
        || p.grid.iter().any(|&x| x != 0)
    {
        return None;
    }
    let mut board = p.grid.clone();
    let mut states = vec![];
    for i in order {
        let v = view(&p, &board, i)?;
        let d = (answer.as_bytes()[i] - b'0') as usize;
        if v.mask & bit(d) == 0 || v.mask != (v.raw & v.support) {
            return None;
        }
        states.push(format!(
            "{i}/{}/{}/{}/{}/{}/{}/{}/{}",
            v.row, v.column, v.square, v.available, v.left, v.target, v.support, v.mask
        ));
        board[i] = d;
    }
    states.reverse();
    Some(format!("undo {} {}", states.len(), states.join(" ")))
}
