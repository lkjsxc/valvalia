// Bounded public operation. The independent replay is in proof::verdict.
use crate::{number, proof};

pub fn check(bytes: &[u8]) -> &'static str {
    fn parse(data: &[u8]) -> Option<&'static str> {
        let mut fields = data.splitn(5, |&b| b == b'\t');
        let mut limit = || number(std::str::from_utf8(fields.next()?).ok()?);
        let size = limit()?;
        let nodes = limit()?;
        let depth = limit()?;
        let input = fields.next()?;
        let record = fields.next()?;
        if record.len() > size.min(proof::MAX_BYTES) {
            return Some("limit");
        }
        let case = std::str::from_utf8(input).ok()?;
        let text = std::str::from_utf8(record).ok()?;
        Some(proof::verdict(case, text, size, nodes, depth))
    }
    parse(bytes).unwrap_or("invalid")
}
