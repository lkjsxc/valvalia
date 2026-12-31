// A little-endian decimal integer with no fixed limb count. The wire format
// makes a separate decision about whether the exact result fits in a u64.
use std::fmt;

#[derive(Clone, Debug)]
pub struct Ways(Vec<u8>);

impl Ways {
    pub fn one() -> Self {
        Self(vec![1])
    }

    pub fn product(&self, rhs: &Self) -> Self {
        let mut result = Self(vec![0]);
        for (shift, digit) in rhs.0.iter().enumerate() {
            let mut term = Self(vec![0; shift]);
            term.0.extend_from_slice(&self.0);
            for _ in 0..*digit {
                result.add(&term);
            }
        }
        result
    }

    pub fn add(&mut self, rhs: &Self) {
        let mut carry = 0;
        let mut i = 0;
        while i < rhs.0.len() || carry > 0 {
            if i == self.0.len() {
                self.0.push(0);
            }
            let digit = self.0[i] + rhs.0.get(i).copied().unwrap_or(0) + carry;
            self.0[i] = digit % 10;
            carry = digit / 10;
            i += 1;
        }
    }
}

impl fmt::Display for Ways {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let text: String = self.0.iter().rev().map(|&d| char::from(b'0' + d)).collect();
        f.write_str(if text.parse::<u64>().is_ok() {
            &text
        } else {
            "overflow"
        })
    }
}
