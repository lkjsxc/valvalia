// Produce the comparison stream from immutable branch prefixes. The reader
// below consumes a submitted preorder traversal without invoking this emitter.
use crate::explain::{givens, next, Event};
use crate::{number, parse, valid, Puzzle};
use std::str::Split;

const MAX_NODES: usize = 512;
pub const MAX_BYTES: usize = 2_000_000;

fn cap(case: &str) -> Option<usize> {
    Some(number(case.split(' ').nth(1)?)?.min(MAX_NODES))
}

struct Output {
    tokens: Vec<String>,
    remaining: usize,
    count: usize,
    open: bool,
}

impl Output {
    fn enter(&mut self) -> bool {
        if self.remaining == 0 || self.count == 2 {
            self.tokens.push("O".into());
            self.open = true;
            false
        } else {
            self.remaining -= 1;
            true
        }
    }

    fn emit(&mut self, p: &Puzzle, mut g: Vec<usize>, mut prev: usize) -> Option<()> {
        if !self.enter() {
            return Some(());
        }
        loop {
            let event = next(p, &g, prev)?;
            self.tokens.push(event.word());
            match event {
                Event::Forced(_, i, d) => {
                    g[i] = d;
                    prev = i;
                }
                Event::Winner(_) => {
                    self.count += 1;
                    return Some(());
                }
                Event::Failure(_) => return Some(()),
                Event::Split(i, bits) => {
                    for d in 1..=p.n {
                        if bits & (1 << (d - 1)) != 0 {
                            self.tokens.push(format!("D/{d}"));
                            let mut child = g.clone();
                            child[i] = d;
                            self.emit(p, child, i)?;
                        }
                    }
                    return Some(());
                }
            }
        }
    }
}

pub fn record(body: &[u8]) -> Option<String> {
    let case = std::str::from_utf8(body).ok()?;
    let p = parse(body)?;
    let mut out = Output {
        tokens: vec![],
        remaining: cap(case)?,
        count: 0,
        open: false,
    };
    match givens(&p)? {
        Ok(g) => out.emit(&p, g, 81)?,
        Err(why) => {
            if out.enter() {
                out.tokens.push(why);
            }
        }
    }
    let class = if out.count == 2 {
        "multiple"
    } else if out.open {
        "incomplete"
    } else if out.count == 1 {
        "unique"
    } else {
        "none"
    };
    let text = format!("R1|{case}|{class}|{}", out.tokens.join(" "));
    (text.len() <= MAX_BYTES).then_some(text)
}

#[derive(Debug)]
enum Refusal {
    Invalid,
    Limit,
}

type Check<T> = Result<T, Refusal>;

fn require(ok: bool) -> Check<()> {
    ok.then_some(()).ok_or(Refusal::Invalid)
}

struct Reader<'a> {
    words: Split<'a, char>,
    producer_cap: usize,
    node_limit: usize,
    depth_limit: usize,
    nodes: usize,
    answers: Vec<String>,
    openings: usize,
}

impl Reader<'_> {
    fn take(&mut self, required: &str) -> Check<()> {
        require(self.words.next() == Some(required))
    }

    // Every expected child must be present, even when it carries open work.
    // A branch is reconstructed from its verified parent, never from a grid
    // supplied by the submitter. No token selects the recursive call count.
    fn subtree(
        &mut self,
        p: &Puzzle,
        prefix: &[usize],
        mut prev: usize,
        depth: usize,
        bad_given: Option<&str>,
    ) -> Check<()> {
        if depth > self.depth_limit {
            return Err(Refusal::Limit);
        }
        if self.nodes == self.producer_cap || self.answers.len() == 2 {
            self.take("O")?;
            self.openings += 1;
            return Ok(());
        }
        if self.nodes >= self.node_limit {
            return Err(Refusal::Limit);
        }
        self.nodes += 1;
        if let Some(word) = bad_given {
            return self.take(word);
        }
        let mut grid = prefix.to_vec();
        loop {
            let event = next(p, &grid, prev).ok_or(Refusal::Invalid)?;
            self.take(&event.word())?;
            match event {
                Event::Failure(_) => return Ok(()),
                Event::Winner(text) => {
                    require(valid(p, &text) && !self.answers.contains(&text))?;
                    self.answers.push(text);
                    return Ok(());
                }
                Event::Forced(_, i, d) => {
                    grid[i] = d;
                    prev = i;
                }
                Event::Split(cell, mut mask) => {
                    while mask != 0 {
                        let digit = mask.trailing_zeros() as usize + 1;
                        mask &= mask - 1;
                        self.take(&format!("D/{digit}"))?;
                        grid[cell] = digit;
                        self.subtree(p, &grid, cell, depth + 1, None)?;
                    }
                    return Ok(());
                }
            }
        }
    }
}

fn read(case: &str, record: &str, bytes: usize, nodes: usize, depth: usize) -> Check<&'static str> {
    if record.len() > bytes.min(MAX_BYTES) {
        return Err(Refusal::Limit);
    }
    let p = parse(case.as_bytes()).ok_or(Refusal::Invalid)?;
    let mut fields = record.splitn(4, '|');
    require(fields.next() == Some("R1") && fields.next() == Some(case))?;
    let claim = fields.next().ok_or(Refusal::Invalid)?;
    let text = fields.next().ok_or(Refusal::Invalid)?;
    let mut reader = Reader {
        words: text.split(' '),
        producer_cap: cap(case).ok_or(Refusal::Invalid)?,
        node_limit: nodes.min(MAX_NODES),
        depth_limit: depth.min(81),
        nodes: 0,
        openings: 0,
        answers: vec![],
    };
    match givens(&p).ok_or(Refusal::Invalid)? {
        Ok(g) => reader.subtree(&p, &g, 81, 0, None)?,
        Err(word) => reader.subtree(&p, &[], 81, 0, Some(&word))?,
    }
    require(reader.words.next().is_none())?;
    let result = match (reader.answers.len(), reader.openings) {
        (2, _) => "multiple",
        (1, 0) => "unique",
        (0, 0) => "none",
        _ => "incomplete",
    };
    require(claim == result)?;
    Ok(result)
}

pub fn verdict(case: &str, record: &str, bytes: usize, nodes: usize, depth: usize) -> &'static str {
    match read(case, record, bytes, nodes, depth) {
        Ok(class) => class,
        Err(Refusal::Invalid) => "invalid",
        Err(Refusal::Limit) => "limit",
    }
}

pub fn replay(line: &[u8]) -> &'static str {
    let Some((case, text)) = std::str::from_utf8(line)
        .ok()
        .and_then(|s| s.split_once('\t'))
    else {
        return "invalid";
    };
    verdict(case, text, MAX_BYTES, MAX_NODES, 81)
}
