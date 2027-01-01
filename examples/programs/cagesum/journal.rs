// Generate J1 decisions from the independent proof engine. To check an
// incoming journal, reconstruct every trial and solve completed decisions
// again by exact cover on whole cage tuples.
use crate::{parse, proof, source, valid, Puzzle};

fn decision(case: &str, record: &str, solution: &[u8]) -> Option<char> {
    match proof::verdict(case, record, proof::MAX_BYTES, 8, 81) {
        "unique" => {
            let grid = record
                .rsplit_once("W/")?
                .1
                .split_ascii_whitespace()
                .next()?;
            (grid.as_bytes() == solution).then_some('A')
        }
        "multiple" => Some('R'),
        "incomplete" => Some('E'),
        _ => None,
    }
}

pub fn record(bytes: &[u8]) -> Option<String> {
    let src = source::generate(bytes)?;
    if src.limit > 8 {
        return None;
    }
    let mut grid = src.grid.clone();
    let mut entries = String::new();
    for &cell in &src.order {
        grid[cell] = b'.';
        let case = src.puzzle(&grid);
        let proof = proof::record(case.as_bytes())?;
        let tag = decision(&case, &proof, &src.grid)?;
        if tag != 'A' {
            grid[cell] = src.grid[cell];
        }
        entries.push_str(&format!("~{cell}/{tag}/{proof}"));
    }
    let text = format!("J1~{}~{}{entries}", src.encode(), src.puzzle(&grid));
    (text.len() <= 2_000_000).then_some(text)
}

struct Tuple {
    values: Vec<u8>,
    units: [u16; 27],
}

fn tuples(p: &Puzzle, members: &[usize], sum: usize, digits: &mut Vec<u8>, rows: &mut Vec<Tuple>) {
    if members.len() == digits.len() {
        if sum != 0 {
            return;
        }
        let mut units = [0; 27];
        for (&i, &digit) in members.iter().zip(digits.iter()) {
            let row = i / p.n;
            let col = i % p.n;
            let block = row / p.side * p.side + col / p.side;
            let bit = 1u16 << (digit - b'1');
            for k in [row, 9 + col, 18 + block] {
                units[k] |= bit;
            }
        }
        rows.push(Tuple {
            values: digits.clone(),
            units,
        });
        return;
    }
    for d in (1..=p.n.min(sum)).rev() {
        let digit = b'0' + d as u8;
        if !digits.contains(&digit) {
            digits.push(digit);
            tuples(p, members, sum - d, digits, rows);
            digits.pop();
        }
    }
}

struct Cover<'a> {
    puzzle: &'a Puzzle,
    rows: Vec<Vec<Tuple>>,
}

impl<'a> Cover<'a> {
    fn new(p: &'a Puzzle) -> Self {
        let rows = p
            .cages
            .iter()
            .map(|(sum, members)| {
                let mut rows = vec![];
                tuples(p, members, *sum, &mut vec![], &mut rows);
                rows
            })
            .collect();
        Self { puzzle: p, rows }
    }

    // Every solution chooses one tuple per cage and covers each unit-digit
    // once. Pick the outstanding cage with the fewest compatible tuples.
    fn enumerate(
        &self,
        choices: &[Vec<&Tuple>],
        grid: &mut [u8],
        used: [u16; 27],
        answers: &mut Vec<String>,
    ) {
        let remaining = choices
            .iter()
            .enumerate()
            .filter(|(k, _)| grid[self.puzzle.cages[*k].1[0]] == b'.');
        let mut best = None;
        let mut rows = vec![];
        for (k, candidates) in remaining {
            let mut possible = vec![];
            for &row in candidates {
                if used.iter().zip(&row.units).all(|(a, b)| a & b == 0) {
                    possible.push(row);
                    if best.is_some() && possible.len() == rows.len() {
                        break;
                    }
                }
            }
            if possible.is_empty() {
                return;
            }
            if best.is_none() || possible.len() < rows.len() {
                best = Some(k);
                rows = possible;
            }
        }
        let Some(k) = best else {
            answers.push(String::from_utf8(grid.to_vec()).unwrap());
            return;
        };
        let members = &self.puzzle.cages[k].1;
        for row in rows {
            for (&i, &digit) in members.iter().zip(&row.values) {
                grid[i] = digit;
            }
            let mut next = used;
            for (u, &v) in next.iter_mut().zip(&row.units) {
                *u |= v;
            }
            self.enumerate(choices, grid, next, answers);
            for &i in members {
                grid[i] = b'.';
            }
            if answers.len() == 2 {
                return;
            }
        }
    }

    fn agrees(&self, case: &str, trial: &[u8], source: &[u8], tag: char) -> bool {
        let choices: Vec<Vec<_>> = self
            .rows
            .iter()
            .zip(&self.puzzle.cages)
            .map(|(rows, (_, cells))| {
                rows.iter()
                    .filter(|row| {
                        cells
                            .iter()
                            .zip(&row.values)
                            .all(|(&i, &d)| trial[i] == b'.' || trial[i] == d)
                    })
                    .collect()
            })
            .collect();
        let mut found = vec![];
        self.enumerate(&choices, &mut vec![b'.'; trial.len()], [0; 27], &mut found);
        let Some(puzzle) = parse(case.as_bytes()) else {
            return false;
        };
        if !found.iter().all(|grid| valid(&puzzle, grid)) {
            return false;
        }
        match (tag, found.as_slice()) {
            ('A', [one]) => one.as_bytes() == source,
            ('R', [one, two]) => one != two,
            _ => false,
        }
    }
}

fn audit(line: &[u8]) -> Option<()> {
    let (request, text) = std::str::from_utf8(line).ok()?.rsplit_once('\t')?;
    let src = source::generate(request.as_bytes())?;
    if src.limit > 8 || text.len() > 2_000_000 {
        return None;
    }
    let mut entries = text.split('~');
    if entries.next()? != "J1" || entries.next()? != src.encode() {
        return None;
    }
    let final_case = entries.next()?;
    let initial = parse(src.puzzle(&src.grid).as_bytes())?;
    if !valid(&initial, std::str::from_utf8(&src.grid).ok()?)
        || initial.cages.iter().any(|(_, c)| c.len() > 4)
    {
        return None;
    }
    let cover = Cover::new(&initial);
    let mut grid = src.grid.clone();
    for &cell in &src.order {
        let entry = entries.next()?;
        let mut fields = entry.splitn(3, '/');
        if fields.next()? != cell.to_string() {
            return None;
        }
        let claimed = fields.next()?;
        let proof = fields.next()?;
        grid[cell] = b'.';
        let trial = src.puzzle(&grid);
        let tag = decision(&trial, proof, &src.grid)?;
        if claimed != tag.to_string()
            || (tag != 'E' && !cover.agrees(&trial, &grid, &src.grid, tag))
        {
            return None;
        }
        if tag != 'A' {
            grid[cell] = src.grid[cell];
        }
    }
    (entries.next().is_none() && final_case == src.puzzle(&grid)).then_some(())
}

pub fn check(line: &[u8]) -> bool {
    audit(line).is_some()
}
