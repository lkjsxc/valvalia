// Independent trace reducer. The grid is the entire mathematical state.
// Every precondition is derived again with the combination existence test.
use crate::residual::{view, View};
use crate::{parse, valid, Puzzle};

pub enum Event {
    Forced(String, usize, usize),
    Failure(String),
    Winner(String),
    Split(usize, usize),
}

impl Event {
    pub fn word(&self) -> String {
        match self {
            Self::Forced(s, ..) | Self::Failure(s) => s.to_owned(),
            Self::Winner(grid) => format!("W/{grid}"),
            Self::Split(i, mask) => format!("B/{i}/{mask}"),
        }
    }
}

fn reason(tag: char, prev: usize, i: usize, digit: usize, v: &View) -> String {
    format!(
        "{tag}/{prev}/{i}/{digit}/{}/{}/{}/{}",
        v.raw, v.target, v.support, v.mask
    )
}

// A bad given is a complete mathematical contradiction, distinct from
// failure to decode a record or compute a precondition.
pub fn givens(p: &Puzzle) -> Option<Result<Vec<usize>, String>> {
    let mut g = vec![0; p.grid.len()];
    for (i, &digit) in p.grid.iter().enumerate() {
        if digit == 0 {
            continue;
        }
        let before = view(p, &g, i)?;
        if before.mask & (1 << (digit - 1)) == 0 {
            return Some(Err(reason('G', 81, i, digit, &before)));
        }
        g[i] = digit;
    }
    Some(Ok(g))
}

fn in_unit(p: &Puzzle, i: usize, unit: usize) -> bool {
    let row = i / p.n;
    let col = i % p.n;
    match unit / p.n {
        0 => row == unit,
        1 => col == unit - p.n,
        _ => row / p.side * p.side + col / p.side == unit - 2 * p.n,
    }
}

pub fn next(p: &Puzzle, g: &[usize], prev: usize) -> Option<Event> {
    let mut choices = vec![];
    for (i, &cell) in g.iter().enumerate() {
        if cell != 0 {
            continue;
        }
        let v = view(p, g, i)?;
        if v.mask == 0 {
            return Some(Event::Failure(reason('Z', prev, i, 0, &v)));
        }
        if v.mask.count_ones() == 1 {
            let digit = v.mask.trailing_zeros() as usize + 1;
            let tag = if v.raw == v.mask { 'N' } else { 'C' };
            return Some(Event::Forced(reason(tag, prev, i, digit, &v), i, digit));
        }
        choices.push((i, v));
    }
    if choices.is_empty() {
        let text: String = g.iter().map(|&d| char::from(b'0' + d as u8)).collect();
        return valid(p, &text).then_some(Event::Winner(text));
    }
    for unit in 0..3 * p.n {
        for digit in 1..=p.n {
            if g.iter()
                .enumerate()
                .any(|(i, &d)| d == digit && in_unit(p, i, unit))
            {
                continue;
            }
            let mut locations = choices
                .iter()
                .filter(|(i, v)| v.mask & (1 << (digit - 1)) != 0 && in_unit(p, *i, unit));
            let Some((i, v)) = locations.next() else {
                return Some(Event::Failure(format!("X/{prev}/{unit}/{digit}")));
            };
            if locations.next().is_none() {
                let prefix = reason('H', prev, *i, digit, v);
                return Some(Event::Forced(format!("{prefix}/{unit}"), *i, digit));
            }
        }
    }
    let (i, v) = choices
        .iter()
        .min_by_key(|(i, v)| (v.mask.count_ones(), *i))?;
    Some(Event::Split(*i, v.mask))
}

// Consume a token only if it is justified by the grid obtained from the
// preceding verified tokens. A terminal event must consume the final token.
fn walk(p: &Puzzle, mut accept: impl FnMut(&str) -> bool) -> Option<()> {
    let mut g = match givens(p)? {
        Ok(g) => g,
        Err(reason) => return accept(&reason).then_some(()),
    };
    let mut prev = 81;
    loop {
        let event = next(p, &g, prev)?;
        if !accept(&event.word()) {
            return None;
        }
        match event {
            Event::Forced(_, i, d) => {
                g[i] = d;
                prev = i;
            }
            _ => return Some(()),
        }
    }
}

pub fn show(body: &[u8]) -> Option<String> {
    let p = parse(body)?;
    let mut steps = vec![];
    walk(&p, |s| {
        steps.push(s.to_owned());
        true
    })?;
    Some(steps.join(" "))
}

pub fn replay(line: &[u8]) -> bool {
    let Some((puzzle, text)) = std::str::from_utf8(line)
        .ok()
        .and_then(|s| s.split_once('\t'))
    else {
        return false;
    };
    let Some(p) = parse(puzzle.as_bytes()) else {
        return false;
    };
    let mut tokens = text.split(' ');
    walk(&p, |s| tokens.next() == Some(s)).is_some() && tokens.next().is_none()
}
