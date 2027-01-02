// Check posted proofs, then derive metrics recursively from the checked
// tree. The verifier consumes the supplied proofs without generating them.
use crate::{number, parse, proof};
use std::str::Split;

#[derive(Default)]
struct Score {
    naked: usize,
    cage: usize,
    hidden: usize,
    depth: usize,
    fanout: usize,
    necessary: usize,
}

impl Score {
    fn subtree(&mut self, words: &mut Split<'_, char>, depth: usize) -> Option<()> {
        let mut word = words.next()?;
        if word == "O" {
            return Some(());
        }
        self.depth = self.depth.max(depth);
        loop {
            match *word.as_bytes().first()? {
                b'N' => self.naked += 1,
                b'C' => self.cage += 1,
                b'H' => self.hidden += 1,
                b'B' => {
                    let bits = number(word.rsplit('/').next()?)?;
                    let n = bits.count_ones() as usize;
                    self.fanout = self.fanout.max(n);
                    for _ in 0..n {
                        words.next()?.strip_prefix("D/")?;
                        self.subtree(words, depth + 1)?;
                    }
                    return Some(());
                }
                b'G' | b'X' | b'Z' | b'W' => return Some(()),
                _ => return None,
            }
            word = words.next()?;
        }
    }

    fn summary(&self) -> String {
        format!(
            "{}/{}/{}/{}/{}/{}",
            self.naked, self.cage, self.hidden, self.depth, self.fanout, self.necessary
        )
    }
}

fn witness(proof: &str) -> Option<&str> {
    proof
        .rsplit('|')
        .next()?
        .split(' ')
        .find_map(|word| word.strip_prefix("W/"))
}

fn render(request: &str, mut evidence: impl FnMut(&str) -> Option<String>) -> Option<String> {
    let (cap, case) = request.split_once('\t')?;
    let cap = number(cap)?;
    if cap > 8 {
        return None;
    }
    let p = parse(case.as_bytes())?;
    let proof = evidence(case)?;
    let class = proof::verdict(case, &proof, proof::MAX_BYTES, 512, 81);
    if !matches!(class, "unique" | "none" | "multiple" | "incomplete") {
        return None;
    }
    let mut score = Score::default();
    let mut words = proof.rsplit('|').next()?.split(' ');
    score.subtree(&mut words, 0)?;
    if words.next().is_some() {
        return None;
    }

    let mut trials = vec![];
    let mut unknown = false;
    let mut redundant = false;
    if class == "unique" {
        let grid = witness(&proof)?;
        let tail = case.splitn(4, ' ').nth(3)?;
        for (i, &given) in p.grid.iter().enumerate() {
            if given == 0 {
                continue;
            }
            let cells: String = p
                .grid
                .iter()
                .enumerate()
                .map(|(j, &d)| {
                    if i == j || d == 0 {
                        '.'
                    } else {
                        (b'0' + d as u8) as char
                    }
                })
                .collect();
            let trial = format!("{} {cap} {cells} {tail}", p.n);
            let record = evidence(&trial)?;
            let tag = match proof::verdict(&trial, &record, proof::MAX_BYTES, 8, 81) {
                "multiple" => {
                    score.necessary += 1;
                    'N'
                }
                "unique" if witness(&record)? == grid => {
                    redundant = true;
                    'R'
                }
                "incomplete" => {
                    unknown = true;
                    'U'
                }
                _ => return None,
            };
            trials.push(format!("~{i}/{tag}/{record}"));
        }
    }
    let label = match class {
        "incomplete" => "unknown",
        "none" | "multiple" => "inapplicable",
        _ if redundant => "redundant",
        _ if unknown => "unknown",
        _ => "minimal",
    };
    let line = format!(
        "M1~{cap}~{}~{label}~{proof}{}",
        score.summary(),
        trials.concat()
    );
    (line.len() <= 4_000_000).then_some(line)
}

pub fn record(body: &[u8]) -> Option<String> {
    render(std::str::from_utf8(body).ok()?, |case| {
        proof::record(case.as_bytes())
    })
}

pub fn check(body: &[u8]) -> Option<&'static str> {
    let (request, report) = std::str::from_utf8(body).ok()?.rsplit_once('\t')?;
    if report.len() > 4_000_000 {
        return None;
    }
    let mut parts = report.split('~').skip(4).enumerate();
    let expected = render(request, |_| {
        let (i, part) = parts.next()?;
        let text = if i == 0 {
            part
        } else {
            part.splitn(3, '/').nth(2)?
        };
        Some(text.to_owned())
    })?;
    (report == expected).then_some("ok")
}
