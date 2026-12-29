mod timing;
use std::io::{self, Read};
type Answer<T> = Result<T, String>;

fn fail<T>(code: &str, at: usize) -> Answer<T> {
    Err(format!("error {code} {at}\n"))
}

struct Head {
    body: usize,
    name: String,
    boundary: String,
    media: String,
    transfer: String,
}

fn param(v: &str, prefix: &str) -> Option<String> {
    if !v.to_ascii_lowercase().starts_with(prefix) {
        return None;
    }
    let s = v[prefix.len()..].strip_prefix('"')?.strip_suffix('"')?;
    (!s.is_empty() && !s.contains('"')).then(|| s.to_string())
}

fn header(raw: &[u8], mut pos: usize) -> Answer<Head> {
    let origin = pos;
    let mut fields = std::collections::HashSet::new();
    let mut h = Head {
        body: 0,
        name: String::new(),
        boundary: String::new(),
        media: "text/plain".into(),
        transfer: "7bit".into(),
    };
    loop {
        let start = pos;
        while !raw[pos..].starts_with(b"\r\n") {
            if pos == raw.len() {
                return fail("headers", pos);
            }
            if pos - start == 998 {
                return fail("line", pos);
            }
            if !(32..=126).contains(&raw[pos]) {
                return fail("ascii", pos);
            }
            pos += 1;
        }
        let line = std::str::from_utf8(&raw[start..pos]).unwrap();
        pos += 2;
        if line.is_empty() {
            if !h.boundary.is_empty() && (!h.name.is_empty() || h.transfer != "7bit") {
                return fail("group-field", origin);
            }
            h.body = pos;
            return Ok(h);
        }
        if line.starts_with(' ') {
            return fail("fold", start);
        }
        let Some((k, v)) = line.split_once(':') else {
            return fail("field", start);
        };
        if k.is_empty() || !k.bytes().all(|c| c.is_ascii_alphanumeric() || c == 45) {
            return fail("field", start);
        }
        let k = k.to_ascii_lowercase();
        if !matches!(
            k.as_str(),
            "content-type" | "content-transfer-encoding" | "content-disposition"
        ) {
            continue;
        }
        if !fields.insert(k.clone()) {
            return fail("duplicate", start);
        }
        let lower = v.trim().to_ascii_lowercase();
        match k.as_str() {
            "content-type" => match lower.as_str() {
                "application/octet-stream" | "text/plain" => h.media = lower,
                _ if lower.starts_with("multipart/mixed;") => {
                    h.boundary = param(v.trim(), "multipart/mixed; boundary=")
                        .filter(|s| s.bytes().all(|b| b.is_ascii_alphanumeric()))
                        .ok_or_else(|| format!("error boundary {start}\n"))?;
                    h.media = "multipart/mixed".into();
                }
                _ => return fail("type", start),
            },
            "content-transfer-encoding" if lower == "base64" || lower == "quoted-printable" => {
                h.transfer = lower
            }
            "content-transfer-encoding" if lower != "7bit" => return fail("encoding", start),
            "content-disposition" => {
                h.name = param(v.trim(), "attachment; filename=")
                    .ok_or_else(|| format!("error disposition {start}\n"))?
            }
            _ => (),
        }
    }
}

// Keep framing errors in source order with the alphabet errors. An
// illegal byte in an earlier quartet takes precedence over a later LF.
fn symbols(data: &[u8], base: usize) -> Vec<(usize, u8, usize)> {
    let mut symbols = vec![];
    let mut i = 0;
    let mut col = 0;
    while i < data.len() {
        if data[i..].starts_with(b"\r\n") {
            col = 0;
            i += 2;
            continue;
        }
        symbols.push((base + i, data[i], col));
        i += 1;
        col += 1;
    }
    symbols
}

fn base64(data: &[u8], base: usize) -> Answer<Vec<u8>> {
    const ABC: &[u8] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let symbols = symbols(data, base);
    let mut bytes = vec![];
    let mut ended = false;
    for group in symbols.chunks(4) {
        let mut n = 0;
        let mut v = [0u8; 4];
        for (i, &(at, b, col)) in group.iter().enumerate() {
            if matches!(b, 10 | 13) {
                return fail("crlf", at);
            }
            if col == 998 {
                return fail("line", at);
            }
            if ended {
                return fail("after-padding", at);
            }
            if b == b'=' {
                if i < 2 {
                    return fail("padding", at);
                }
                if i == 2 && v[1] % 16 != 0 {
                    return fail("bits", group[1].0);
                }
                if i == 3 && n == 3 && v[2] % 4 != 0 {
                    return fail("bits", group[2].0);
                }
            } else {
                if n != i {
                    return fail("padding", at);
                }
                let Some(d) = ABC.iter().position(|&c| c == b) else {
                    return fail("base64", at);
                };
                v[i] = d as u8;
                n += 1;
            }
        }
        if group.len() != 4 {
            return fail("quartet", group[0].0);
        }
        ended = n != 4;
        bytes.push(v[0] << 2 | v[1] >> 4);
        if n > 2 {
            bytes.push(v[1] << 4 | v[2] >> 2)
        }
        if n > 3 {
            bytes.push(v[2] << 6 | v[3])
        }
        if bytes.len() > 8192 {
            return fail("decoded-size", group[3].0);
        }
    }
    Ok(bytes)
}

fn quoted(data: &[u8], base: usize) -> Answer<Vec<u8>> {
    let mut out = Vec::new();
    let mut i = 0;
    let mut col = 0;
    while i < data.len() {
        let at = base + i;
        if data[i..].starts_with(b"=\r\n") {
            if col == 998 {
                return fail("line", at);
            }
            i += 3;
            col = 0;
        } else if data[i..].starts_with(b"\r\n") {
            i += 2;
            col = 0;
            out.extend(b"\r\n");
        } else if data[i] == 61 {
            if col == 998 {
                return fail("line", at);
            }
            let mut value = 0;
            for j in 1..=2 {
                let Some(&c) = data.get(i + j) else {
                    return fail("escape", at);
                };
                if c == 10 || (c == 13 && data.get(i + j + 1) != Some(&10)) {
                    return fail("crlf", at + j);
                }
                if c != 13 && !(32..=126).contains(&c) {
                    return fail("printable", at + j);
                }
                if c != 13 && col + j == 998 {
                    return fail("line", at + j);
                }
                let Some(d) = (c as char).to_digit(16) else {
                    return fail("hex", at + j);
                };
                value = value * 16 + d;
            }
            out.push(value as u8);
            i += 3;
            col += 3;
        } else {
            if matches!(data[i], 13 | 10) {
                return fail("crlf", at);
            }
            if !(32..=126).contains(&data[i]) {
                return fail("printable", at);
            }
            out.push(data[i]);
            i += 1;
            col += 1;
        }
        if col > 998 {
            return fail("line", at);
        }
        if out.len() > 8192 {
            return fail("decoded-size", base + i - 1);
        }
    }
    Ok(out)
}

fn decode(raw: &[u8], h: &Head, end: usize) -> Answer<Vec<u8>> {
    let bytes = &raw[h.body..end];
    if h.transfer == "quoted-printable" {
        return quoted(bytes, h.body);
    }
    if h.transfer == "base64" {
        return base64(bytes, h.body);
    }
    let mut col = 0;
    for (i, &b) in bytes.iter().enumerate() {
        match b {
            13 if bytes.get(i + 1) == Some(&10) => col = 0,
            10 if i > 0 && bytes[i - 1] == 13 => (),
            10 | 13 => return fail("7bit", h.body + i),
            _ if col == 998 => return fail("line", h.body + i),
            0 | 128..=255 => return fail("7bit", h.body + i),
            _ => col += 1,
        }
        if i >= 8192 && b != 13 {
            return fail("decoded-size", h.body + i);
        }
    }
    Ok(bytes.into())
}

fn row(path: &str, h: &Head, end: usize, len: usize) -> String {
    let name = if h.name.is_empty() {
        "-".into()
    } else {
        format!("{:?}", h.name)
    };
    format!("{path} {} {name} {}..{end} {len}\n", h.media, h.body)
}

fn hex(data: &[u8]) -> String {
    let mut out: String = data.iter().map(|x| format!("{x:02x}")).collect();
    out.push('\n');
    out
}

type Part = (String, Head, usize);

fn line(raw: &[u8], pos: usize) -> (&[u8], usize) {
    match raw[pos..].windows(2).position(|x| x == b"\r\n") {
        Some(n) => (&raw[pos..pos + n], pos + n + 2),
        None => (&raw[pos..], raw.len()),
    }
}

fn descend(
    raw: &[u8],
    h: Head,
    path: String,
    stack: &mut Vec<String>,
    parts: &mut Vec<Part>,
    count: &mut usize,
    start: usize,
) -> Answer<usize> {
    *count += 1;
    if *count > 64 {
        return fail("parts", start);
    }
    let mut pos = h.body;
    if h.boundary.is_empty() {
        if stack.is_empty() {
            pos = raw.len()
        }
        while pos < raw.len() {
            let (s, next) = line(raw, pos);
            if stack
                .iter()
                .any(|b| s == b.as_bytes() || s.strip_suffix(b"--") == Some(b.as_bytes()))
            {
                break;
            }
            pos = next;
        }
        let end = if !stack.is_empty() && raw[h.body..pos].ends_with(b"\r\n") {
            pos - 2
        } else {
            pos
        };
        parts.push((path, h, end));
        return Ok(pos);
    }
    if stack.len() >= 8 {
        return fail("depth", start);
    }
    let open = format!("--{}", h.boundary);
    let close = format!("{open}--");
    if stack.contains(&open) {
        return fail("boundary-reuse", start);
    }
    stack.push(open.clone());
    let mut n = 0;
    loop {
        let (s, next) = line(raw, pos);
        if s == close.as_bytes() && n > 0 {
            stack.pop();
            if stack.is_empty() && next != raw.len() {
                return fail("epilogue", next);
            }
            return Ok(next);
        }
        if s != open.as_bytes() || next == pos + s.len() {
            if stack[..stack.len() - 1]
                .iter()
                .any(|b| s == b.as_bytes() || s.strip_suffix(b"--") == Some(b.as_bytes()))
            {
                return fail("parent", pos);
            }
            if n == 0 {
                return fail("open", pos);
            }
            if pos < raw.len() {
                return fail("epilogue", pos);
            }
            return fail("close", pos);
        }
        n += 1;
        pos = descend(
            raw,
            header(raw, next)?,
            format!("{path}.{n}"),
            stack,
            parts,
            count,
            next,
        )?;
    }
}

// The witness uses recursive descent and whole-body jobs, independent of
// the number or placement of chunk boundaries in the tested implementation.
fn schedule(parts: &[Part], width: usize, script: &str, backward: bool) -> Answer<()> {
    let mut pending = parts.iter().map(|(_, h, end)| end - h.body);
    let mut slots = vec![None; width];
    for (pass, line) in script.split('/').enumerate() {
        for i in 0..width {
            let slot = if backward { width - 1 - i } else { i };
            if slots[slot].is_none() {
                slots[slot] = pending.next();
            }
        }
        for (slot, action) in slots.iter_mut().zip(line.split(',')) {
            let Some(left) = slot else { continue };
            if action == "F" {
                if *left != 0 {
                    return fail("early-finish", pass);
                }
                *slot = None;
            } else {
                *left = left.saturating_sub(action.parse().unwrap());
            }
        }
        if slots.iter().all(Option::is_none) && pending.len() == 0 {
            return Ok(());
        }
    }
    fail("incomplete", script.split('/').count())
}

fn workers(raw: &[u8], parts: &[Part], width: usize) -> Vec<Answer<Vec<u8>>> {
    std::thread::scope(|scope| {
        let jobs: Vec<_> = (0..width)
            .map(|slot| {
                scope.spawn(move || {
                    (slot..parts.len())
                        .step_by(width)
                        .map(|i| {
                            let (_, h, end) = &parts[i];
                            (i, decode(raw, h, *end))
                        })
                        .collect::<Vec<_>>()
                })
            })
            .collect();
        let mut ordered: Vec<_> = jobs.into_iter().flat_map(|j| j.join().unwrap()).collect();
        ordered.sort_by_key(|p| p.0);
        ordered.into_iter().map(|p| p.1).collect()
    })
}

fn run(raw: &[u8], cmd: &str) -> Answer<String> {
    if raw.len() > 65536 {
        return fail("message-size", 65536);
    }
    let (cmd, spec) = cmd.split_once('|').unwrap_or((cmd, ""));
    let cmd = cmd.split('@').next().unwrap();
    let h = header(raw, 0)?;
    if cmd == "headers" {
        return Ok(format!(
            "headers 0..{} {} {}\n",
            h.body, h.media, h.transfer
        ));
    }
    let mut parts = Vec::new();
    descend(raw, h, "1".into(), &mut vec![], &mut parts, &mut 0, 0)?;
    let mut text = String::new();
    let mut found = false;
    let group = parts
        .iter()
        .any(|(p, _, _)| p.starts_with(&format!("{cmd}.")));
    let validated: Vec<_> = if spec.is_empty() {
        parts
            .iter()
            .map(|(_, h, end)| decode(raw, h, *end))
            .collect()
    } else {
        let width: usize = spec.split('|').next().unwrap().parse().unwrap();
        if !(1..=4).contains(&width) {
            return fail("plan", 0);
        }
        let flag = |word: &str| {
            spec.split('|')
                .nth(3)
                .unwrap_or("")
                .split(',')
                .any(|x| x == word)
        };
        if let Some(script) = spec.split('|').nth(2) {
            if !script.is_empty() {
                schedule(&parts, width, script, flag("backward"))?
            }
        }
        if flag("cancel") {
            return fail("cancelled", 2);
        }
        workers(raw, &parts, width)
    };
    let bodies: Vec<_> = validated.into_iter().collect::<Answer<_>>()?;
    for ((path, h, end), bytes) in parts.into_iter().zip(bodies) {
        if cmd == "list" {
            text += &row(&path, &h, end, bytes.len())
        } else if cmd == path {
            if h.name.is_empty() {
                return fail("attachment", 0);
            }
            found = true;
            text = hex(&bytes);
        }
    }
    if group {
        return fail("group", 0);
    }
    if cmd != "list" && !found {
        return fail("missing", 0);
    }
    Ok(text)
}

fn main() {
    let mut input = Vec::new();
    io::stdin().read_to_end(&mut input).unwrap();
    let mut raw = &input[..];
    let cmd = std::env::args().nth(1).unwrap_or_else(|| "list".into());
    if cmd == "timing" {
        return timing::run(raw);
    }
    if cmd != "batch" {
        print!("{}", run(raw, &cmd).unwrap_or_else(|e| e));
        return;
    }
    while !raw.is_empty() {
        let i = raw.iter().position(|b| *b == 10).unwrap();
        let (n, mode) = std::str::from_utf8(&raw[..i])
            .unwrap()
            .split_once(' ')
            .unwrap();
        let (item, rest) = raw[i + 1..].split_at(n.parse().unwrap());
        print!("{}.\n", run(item, mode).unwrap_or_else(|e| e));
        raw = rest;
    }
}
