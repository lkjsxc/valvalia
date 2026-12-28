mod reference;
// Independent byte-stream witness, built with rustc, no dependencies.
use std::io::{Read, Write};
type Bytes = Vec<u8>;
type Args = Vec<Bytes>;
type Parse<T> = Result<T, Option<usize>>;

fn line<'a>(s: &'a [u8], i: &mut usize) -> Parse<&'a [u8]> {
    let begin = *i;
    let end = begin
        + s[begin..]
            .iter()
            .position(|b| matches!(b, 10 | 13))
            .ok_or(None)?;
    expect(s, end, 13)?;
    expect(s, end + 1, 10)?;
    *i = end + 2;
    Ok(&s[begin..end])
}
fn expect(s: &[u8], i: usize, ch: u8) -> Parse<()> {
    if *s.get(i).ok_or(None)? == ch {
        Ok(())
    } else {
        Err(Some(i))
    }
}
fn decimal(b: &[u8]) -> Option<i64> {
    if b.starts_with(b"+") {
        return None;
    }
    std::str::from_utf8(b).ok()?.parse().ok()
}
fn count(s: &[u8], i: &mut usize, limit: usize) -> Parse<Option<usize>> {
    let start = *i;
    let b = line(s, i)?;
    if b == b"-1" {
        return Ok(None);
    }
    if b.is_empty() {
        return Err(Some(start));
    }
    for j in 0..b.len() {
        if !b[j].is_ascii_digit() || decimal(&b[..=j]).unwrap_or(i64::MAX) > limit as i64 {
            return Err(Some(start + j));
        }
    }
    Ok(Some(decimal(b).unwrap() as usize))
}
fn blob<'a>(s: &'a [u8], i: &mut usize) -> Parse<Option<&'a [u8]>> {
    let Some(n) = count(s, i, 1048576)? else {
        return Ok(None);
    };
    let start = *i;
    expect(s, start + n, 13)?;
    expect(s, start + n + 1, 10)?;
    *i += n + 2;
    Ok(Some(&s[start..start + n]))
}
fn event(s: &[u8], i: &mut usize, depth: usize) -> Parse<()> {
    if depth > 16 {
        return Err(Some(*i));
    }
    let tag = *s.get(*i).ok_or(None)?;
    *i += 1;
    match tag {
        b'+' | b'-' => {
            line(s, i)?;
        }
        b':' => {
            let start = *i;
            decimal(line(s, i)?).ok_or(Some(start))?;
        }
        b'$' => {
            blob(s, i)?;
        }
        b'*' => {
            for _ in 0..count(s, i, 65536)?.unwrap_or(0) {
                event(s, i, depth + 1)?;
            }
        }
        _ => return Err(Some(*i - 1)),
    }
    Ok(())
}
fn request(s: &[u8], i: &mut usize) -> Parse<Args> {
    let start = *i;
    if s[*i] != b'*' {
        let text = line(s, i)?;
        let mut begin = 0;
        for (offset, &ch) in text.iter().enumerate() {
            if ch == 32 {
                begin = offset + 1
            } else if offset - begin == 1048576 {
                return Err(Some(start + offset));
            }
        }
        let args: Args = text
            .split(|&x| x == 32)
            .filter(|b| !b.is_empty())
            .map(|b| b.to_vec())
            .collect();
        return if (1..=1024).contains(&args.len()) {
            Ok(args)
        } else {
            Err(Some(start))
        };
    }
    *i += 1;
    let n = count(s, i, 1024)?.unwrap_or(0);
    if n == 0 {
        return Err(Some(start + 1));
    }
    (0..n)
        .map(|_| {
            expect(s, *i, b'$')?;
            *i += 1;
            let pos = *i;
            Ok(blob(s, i)?.ok_or(Some(pos))?.to_vec())
        })
        .collect()
}
fn bulk(out: &mut Bytes, b: &[u8]) {
    write!(out, "${}\r\n", b.len()).unwrap();
    out.extend(b);
    out.extend(b"\r\n");
}
fn array(out: &mut Bytes, a: &Args) {
    write!(out, "*{}\r\n", a.len()).unwrap();
    for b in a {
        bulk(out, b)
    }
}
#[derive(Default)]
struct Client {
    buf: Bytes,
    cursor: usize,
    failed: bool,
}

fn main() {
    let mut s = vec![];
    std::io::stdin().read_to_end(&mut s).unwrap();
    let mut stream = &s[..];
    let mut db = reference::Database::default();
    let mut clients: [Client; 10] = Default::default();
    let mut out = vec![];
    while !stream.is_empty() {
        let id = stream[0] as usize;
        let len = u32::from_be_bytes(stream[1..5].try_into().unwrap()) as usize;
        let c = &mut clients[id];
        c.buf.extend(&stream[5..5 + len]);
        stream = &stream[5 + len..];
        while c.cursor < c.buf.len() && !c.failed {
            let mut i = c.cursor;
            let result = if id == 0 {
                event(&c.buf, &mut i, 0).map(|_| {
                    write!(out, ":{}\r\n", c.cursor).unwrap();
                    bulk(&mut out, &c.buf[c.cursor..i]);
                })
            } else {
                request(&c.buf, &mut i).map(|a| {
                    if id == 9 {
                        array(&mut out, &a)
                    } else {
                        db.run(id, a, &mut out)
                    }
                })
            };
            match result {
                Ok(()) => c.cursor = i,
                Err(None) if len > 0 => break,
                Err(pos) => {
                    write!(out, "-WIRE {}\r\n", pos.unwrap_or(c.buf.len())).unwrap();
                    c.failed = true;
                }
            }
        }
        if len == 0 {
            db.disconnect(id);
            *c = Client::default();
        }
    }
    std::io::stdout().write_all(&out).unwrap();
}
