// Test-only reference. Use wide arithmetic and range checks instead of
// the product's partial-byte masks, including on signed final bytes.
use std::io::{self, Read};
type Fault = (&'static str, usize);
type Answer<T> = Result<T, Fault>;

struct Input<'a> {
    data: &'a [u8],
    offset: usize,
}
impl<'a> Input<'a> {
    fn take(&mut self, n: usize) -> Answer<&'a [u8]> {
        if n > self.data.len() {
            return Err(("Eof", self.offset + self.data.len()));
        }
        let (a, b) = self.data.split_at(n);
        self.data = b;
        self.offset += n;
        Ok(a)
    }
    fn byte(&mut self) -> Answer<u8> { Ok(self.take(1)?[0]) }
    fn int(&mut self, width: usize, signed: bool) -> Answer<i128> {
        let limit = 1i128 << (width - signed as usize);
        let mut value = 0i128;
        for shift in (0..width).step_by(7) {
            let b = self.byte()?;
            value += i128::from(b % 128) << shift;
            if b < 128 {
                if signed && b & 64 != 0 { value -= 128i128 << shift; }
                if value >= limit || value < -limit {
                    return Err(("Overflow", self.offset - 1));
                }
                return Ok(value);
            }
        }
        Err(("Overlong", self.offset - 1))
    }
    fn size(&mut self) -> Answer<usize> { Ok(self.int(32, false)? as usize) }
}
fn request(tag: u8, data: &[u8]) -> Answer<String> {
    let mut r = Input { data, offset: 0 };
    match tag {
        0..=3 => Ok(format!("{} {}", r.int(32 << (tag / 2), tag % 2 == 1)?, r.offset)),
        4 => Ok(sections(data)?.iter().fold("sections".to_owned(), |s, (id, r)|
            format!("{s} {id}@{}+{}", r.offset, r.data.len()))),
        _ => Err(("Request", 0)),
    }
}
fn main() {
    let mut bytes = Vec::new();
    io::stdin().read_to_end(&mut bytes).unwrap();
    let mut r = Input { data: &bytes, offset: 0 };
    while !r.data.is_empty() {
        let tag = r.byte().unwrap();
        let len = r.size().unwrap();
        match request(tag, r.take(len).unwrap()) {
            Ok(s) => println!("{s}"),
            Err((kind, at)) => println!("! {kind} {at}"),
        }
    }
}

fn sections(data: &[u8]) -> Answer<Vec<(u8, Input<'_>)>> {
    let mut r = Input { data, offset: 0 };
    for (i, b) in b"\0asm\x01\0\0\0".iter().enumerate() {
        if r.byte()? != *b { return Err(("Header", i)); }
    }
    let mut list = vec![];
    let mut allowed = 1;
    while !r.data.is_empty() {
        let id = r.byte()?;
        let at = r.offset - 1;
        match id {
            0 => (),
            12.. => return Err(("Section", at)),
            _ if id < allowed => return Err(("Order", at)),
            _ => allowed = id + 1,
        }
        if list.len() >= 64 { return Err(("Limit", at)); }
        let len = r.size()?;
        list.push((id, Input { offset: r.offset, data: r.take(len)? }));
    }
    Ok(list)
}
