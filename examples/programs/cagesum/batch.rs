use crate::{journal, proof, source};

pub fn replay(data: &[u8]) -> Option<&'static str> {
    if data.len() > 4_000_064 {
        return None;
    }
    let line = std::str::from_utf8(data).ok()?;
    let (prefix, final_record) = line.rsplit_once('\t')?;
    let (key, journal) = prefix.rsplit_once('\t')?;
    let src = source::generate(key.as_bytes())?;
    if src.limit == 0 || src.limit > 8 || !journal::check(prefix.as_bytes()) {
        return None;
    }
    let case = journal.split('~').nth(2)?;
    if proof::verdict(case, final_record, proof::MAX_BYTES, 8, 81) != "unique" {
        return None;
    }
    let digit_string = final_record
        .rsplit('|')
        .next()?
        .split(' ')
        .find_map(|token| token.strip_prefix("W/"))?;
    (digit_string.as_bytes() == src.grid.as_slice()).then_some("ok")
}
