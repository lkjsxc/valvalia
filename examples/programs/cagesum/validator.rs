// Independent reducer for V records. Check pairs of indices directly.
// This code does not use candidate masks, a search state or solver parsing.
use crate::number;

fn shape(at: usize) -> String {
    format!("shape {at}")
}

fn index(raw: &str) -> Result<usize, String> {
    number(raw).ok_or_else(|| shape(0))
}

fn check(case: &str, answer: &[u8]) -> Result<(), String> {
    let mut fields = case.split(' ');
    let n = index(fields.next().unwrap_or(""))?;
    let side = match n {
        4 => 2,
        9 => 3,
        _ => return Err(shape(0)),
    };
    index(fields.next().unwrap_or(""))?;
    let clues = fields.next().unwrap_or("").as_bytes();
    for (grid, partial) in [(clues, true), (answer, false)] {
        if grid.len() != n * n {
            return Err(shape(grid.len().min(n * n)));
        }
        if let Some(i) = grid
            .iter()
            .position(|&x| !(partial && x == b'.') && !(b'1'..=b'0' + n as u8).contains(&x))
        {
            return Err(shape(i));
        }
    }
    let mut partition = vec![];
    let mut cages = vec![];
    for raw in fields {
        let (target, members) = raw.split_once(':').ok_or_else(|| shape(0))?;
        let sum = index(target)?;
        if !(1..=n * (n + 1) / 2).contains(&sum) {
            return Err(shape(0));
        }
        let mut cells = vec![];
        for cell in members.split(',') {
            let i = index(cell)?;
            if i >= n * n || partition.contains(&i) || cells.len() == n {
                return Err(format!("partition {i}"));
            }
            partition.push(i);
            cells.push(i);
        }
        cages.push((sum, cells));
    }
    if let Some(missing) = (0..n * n).find(|i| !partition.contains(i)) {
        return Err(format!("partition {missing}"));
    }
    for (i, (&clue, &d)) in clues.iter().zip(answer).enumerate() {
        if clue != b'.' && clue != d {
            return Err(format!("given {i}"));
        }
    }
    for rule in ["row", "column", "box"] {
        for i in 0..answer.len() {
            for j in 0..i {
                if answer[i] != answer[j] {
                    continue;
                }
                let conflict = match rule {
                    "row" => i / n == j / n,
                    "column" => i % n == j % n,
                    _ => i / n / side == j / n / side && i % n / side == j % n / side,
                };
                if conflict {
                    return Err(format!("{rule} {i}"));
                }
            }
        }
    }
    for (_, cells) in &cages {
        for (pos, &i) in cells.iter().enumerate() {
            if cells[..pos].iter().any(|&j| answer[j] == answer[i]) {
                return Err(format!("repeat {i}"));
            }
        }
    }
    for (k, (target, cells)) in cages.iter().enumerate() {
        let total: usize = cells.iter().map(|&i| usize::from(answer[i] - b'0')).sum();
        if total != *target {
            return Err(format!("sum {k}"));
        }
    }
    Ok(())
}

pub fn reduce(data: &[u8]) -> String {
    let Some(tab) = data.iter().position(|&b| b == b'\t') else {
        return shape(0);
    };
    let Ok(case) = std::str::from_utf8(&data[..tab]) else {
        return shape(0);
    };
    match check(case, &data[tab + 1..]) {
        Ok(()) => "ok".to_owned(),
        Err(issue) => issue,
    }
}
