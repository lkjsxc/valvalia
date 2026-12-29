// Separate streaming control for the benchmark. The whole-body parser
// and decoder in witness.rs supply the untimed reference values.
use super::{decode, descend, header, Part};
use std::time::Instant;

fn unfold(parts: &[Part], raw: &[u8], budget: usize) -> (Vec<Vec<u8>>, [usize; 7]) {
    let mut result = Vec::new();
    let (mut total, mut produced, mut batches, mut empty) = (0, 0, 0, 0);
    for (_, head, end) in parts {
        let mut decoded = Vec::new();
        let mut pending = Vec::new();
        let mut base = head.body;
        for block in raw[head.body..*end].chunks(budget) {
            batches += 1;
            total += block.len();
            pending.extend_from_slice(block);
            // Decode the longest prefix ending on a complete token. The
            // benchmark contains no base64 padding and no soft breaks.
            let mut cut = pending.len();
            if head.transfer == "base64" {
                while cut > 0 && pending[cut - 1] == 13 {
                    cut -= 1
                }
                let symbols = pending[..cut]
                    .iter()
                    .filter(|b| !matches!(b, 10 | 13))
                    .count();
                cut -= symbols % 4;
            } else {
                if pending.ends_with(b"\r") || pending.ends_with(b"=") {
                    cut -= 1
                } else if cut >= 2 && pending[cut - 2] == 61 {
                    cut -= 2
                }
            }
            let h = super::Head {
                name: String::new(),
                body: 0,
                media: String::new(),
                boundary: String::new(),
                transfer: head.transfer.clone(),
            };
            let bytes = decode(&pending, &h, cut).unwrap();
            if bytes.is_empty() {
                empty += 1
            }
            produced += bytes.len();
            decoded.extend(bytes);
            pending.drain(..cut);
            base += cut;
        }
        assert!(pending.is_empty() && base == *end);
        result.push(decoded);
    }
    let leaves = parts.len();
    (
        result,
        [
            total,
            produced,
            batches + leaves,
            batches,
            empty,
            leaves,
            produced,
        ],
    )
}

pub fn run(mut data: &[u8]) {
    while !data.is_empty() {
        let pos = data.iter().position(|b| *b == 10).unwrap();
        let (size, label) = std::str::from_utf8(&data[..pos])
            .unwrap()
            .split_once(' ')
            .unwrap();
        let (raw, next) = data[pos + 1..].split_at(size.parse().unwrap());
        data = next;
        let mut parts = vec![];
        descend(
            raw,
            header(raw, 0).unwrap(),
            "1".into(),
            &mut vec![],
            &mut parts,
            &mut 0,
            0,
        )
        .unwrap();
        let reference: Vec<_> = parts
            .iter()
            .map(|(_, h, end)| decode(raw, h, *end).unwrap())
            .collect();
        for budget in [65536, 64, 4096] {
            let start = Instant::now();
            let (bodies, stats) = unfold(&parts, raw, budget);
            let ns = start.elapsed().as_nanos();
            assert_eq!(reference, bodies);
            let digest = bodies
                .iter()
                .flatten()
                .fold(0usize, |v, &b| (v * 131 + b as usize) % 1000000007);
            let values = stats
                .iter()
                .map(usize::to_string)
                .collect::<Vec<_>>()
                .join(" ");
            println!("{label} {budget} {values} {digest} {ns}");
        }
    }
}
