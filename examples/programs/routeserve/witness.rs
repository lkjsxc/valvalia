use std::io::{self, Read, Write};
type Answer = Result<Vec<u8>, u16>;
fn inspect(stage: u8, option: u8, data: &[u8]) -> Answer {
    if stage >= 9 {
        return pipeline(data, option as usize);
    }
    if stage == 8 {
        return Ok(single(data, false)?.0);
    }
    if stage == 7 {
        return trace(data, option);
    }
    let i = data
        .iter()
        .position(|b| matches!(b, 10 | 13))
        .unwrap_or(data.len());
    if i > 256 {
        return Err(414);
    }
    if data.get(i..i + 2) != Some(b"\r\n") {
        return Err(400);
    }
    let line = std::str::from_utf8(&data[..i]).map_err(|_| 400u16)?;
    let fields: Vec<_> = line.split(' ').collect();
    let [method, target, version] = fields[..] else {
        return Err(400);
    };
    if method.is_empty()
        || !method
            .bytes()
            .all(|x| x.is_ascii_alphanumeric() || b"!#$%&'*+-.^_`|~".contains(&x))
        || !origin(target)
    {
        return Err(400);
    }
    if version != "HTTP/1.1" {
        return Err(505);
    }
    let end = i + 2;
    if stage >= 2 {
        let mut rest = &data[end..];
        let mut headers = Vec::new();
        loop {
            let j = rest.windows(2).position(|w| w == b"\r\n").ok_or(400u16)?;
            if j > 128 || data.len() - rest.len() + j + 2 - end > 512 {
                return Err(431);
            }
            let text = std::str::from_utf8(&rest[..j]).map_err(|_| 400u16)?;
            rest = &rest[j + 2..];
            if text.is_empty() {
                break;
            }
            if headers.len() == 8 {
                return Err(431);
            }
            let (name, val) = text.split_once(':').ok_or(400u16)?;
            if name.is_empty()
                || !name
                    .bytes()
                    .all(|x| x.is_ascii_alphanumeric() || b"!#$%&'*+-.^_`|~".contains(&x))
                || !val.bytes().all(|x| x == 9 || (32..127).contains(&x))
            {
                return Err(400);
            }
            headers.push((name.to_ascii_lowercase(), val.trim()));
        }
        let hosts: Vec<_> = headers
            .iter()
            .filter(|p| p.0 == "host")
            .map(|p| p.1)
            .collect();
        if hosts.len() != 1 || !host(hosts[0]) {
            return Err(400);
        }
        if stage >= 3 {
            let vals = |name: &str| {
                headers
                    .iter()
                    .filter(|(k, _)| k == name)
                    .map(|p| p.1)
                    .collect::<Vec<_>>()
            };
            if !vals("expect").is_empty() {
                return Err(417);
            }
            let lengths = vals("content-length");
            let close = vals("connection")
                .iter()
                .flat_map(|v| v.split(','))
                .any(|t| t.trim().eq_ignore_ascii_case("close"));
            let enc = vals("transfer-encoding");
            if lengths.len() > 1 {
                return Err(400);
            }
            if !enc.is_empty() {
                if enc.len() != 1 || !enc[0].eq_ignore_ascii_case("chunked") || !lengths.is_empty()
                {
                    return Err(400);
                }
                let mut body = Vec::<u8>::new();
                let mut count = 0;
                loop {
                    let i = rest.windows(2).position(|p| p == b"\r\n").ok_or(400u16)?;
                    let digits = std::str::from_utf8(&rest[..i]).map_err(|_| 400u16)?;
                    if i > 16 || i == 0 || !digits.bytes().all(|x| x.is_ascii_hexdigit()) {
                        return Err(400);
                    }
                    let n = usize::from_str_radix(digits, 16).map_err(|_| 413u16)?;
                    rest = &rest[i + 2..];
                    if n == 0 {
                        break;
                    }
                    count += 1;
                    if n > 2048 - body.len() || count > 128 {
                        return Err(413);
                    }
                    if rest.get(n..n + 2) != Some(b"\r\n") {
                        return Err(400);
                    }
                    body.extend(&rest[..n]);
                    rest = &rest[n + 2..];
                }
                let start = rest.len();
                for k in 0.. {
                    let i = rest.windows(2).position(|p| p == b"\r\n").ok_or(400u16)?;
                    let field = std::str::from_utf8(&rest[..i]).map_err(|_| 400u16)?;
                    rest = &rest[i + 2..];
                    if i > 128 || start - rest.len() > 512 || (i > 0 && k >= 8) {
                        return Err(431);
                    }
                    if i == 0 {
                        break;
                    }
                    let (name, _) = field.split_once(':').ok_or(400u16)?;
                    if matches!(
                        name.to_ascii_lowercase().as_str(),
                        "host" | "content-length" | "transfer-encoding" | "connection"
                    ) {
                        return Err(400);
                    }
                }
                let mut result =
                    format!("{} {close} {}\n", data.len() - rest.len(), body.len()).into_bytes();
                result.extend(body);
                result.extend(rest);
                return Ok(result);
            }
            let number = lengths.first().copied().unwrap_or("0");
            if number.is_empty() || !number.bytes().all(|x| x.is_ascii_digit()) {
                return Err(400);
            }
            let size = number.parse::<usize>().unwrap_or(2049);
            if size > 2048 {
                return Err(413);
            }
            if rest.len() < size {
                return Err(400);
            }
            if stage >= 5 {
                let (name, value) = route(method, target, option == 1)?;
                if stage >= 6 {
                    let (code, answer) = handle(name, value, &rest[..size]);
                    if code >= 400 {
                        return Ok([format!("{code} ").as_bytes(), &answer].concat());
                    }
                    return Ok(answer);
                }
                return Ok(format!("{name} {value}").into_bytes());
            }
            let mut result =
                format!("{} {close} {size}\n", data.len() - rest.len() + size).into_bytes();
            result.extend(rest);
            return Ok(result);
        }
        return Ok(headers
            .iter()
            .map(|(k, v)| format!("{k}:{v}\n"))
            .collect::<String>()
            .into_bytes());
    }
    Ok(format!("{end} {method} {target}").into_bytes())
}
fn main() {
    let mut all = vec![];
    io::stdin().read_to_end(&mut all).unwrap();
    let mut out = io::stdout().lock();
    let mut buf = &all[..];
    while !buf.is_empty() {
        let n = u16::from_be_bytes([buf[4], buf[5]]) as usize;
        let bytes =
            inspect(buf[0], buf[1], &buf[6..6 + n]).unwrap_or_else(|e| e.to_string().into_bytes());
        out.write_all(&(bytes.len() as u16).to_be_bytes()).unwrap();
        out.write_all(&bytes).unwrap();
        buf = &buf[6 + n..];
    }
}

fn route<'a>(method: &str, target: &'a str, reverse: bool) -> Result<(&'static str, &'a str), u16> {
    let mut table = [
        ("GET", "/echo/:", "echo"),
        ("POST", "/echo/:", "post"),
        ("GET", "/item/new", "new"),
        ("GET", "/empty", "empty"),
        ("GET", "/item/:", "lookup"),
    ];
    if reverse {
        table.reverse()
    }
    let path = target.split('?').next().unwrap();
    let mut matches = vec![];
    for (verb, pattern, name) in table {
        if pattern == path && !pattern.ends_with(':') {
            matches.push((2, verb, name, ""));
        } else if let Some(prefix) = pattern.strip_suffix(':') {
            if let Some(v) = path
                .strip_prefix(prefix)
                .filter(|x| !x.is_empty() && !x.contains('/'))
            {
                matches.push((1, verb, name, v));
            }
        }
    }
    let score = matches.iter().map(|x| x.0).max().ok_or(404u16)?;
    let verb = if method == "HEAD" { "GET" } else { method };
    let (_, _, name, value) = matches
        .into_iter()
        .find(|x| x.0 == score && x.1 == verb)
        .ok_or(405u16)?;
    Ok((name, value))
}

fn handle(name: &str, value: &str, body: &[u8]) -> (u16, Vec<u8>) {
    let answer = match name {
        "echo" => value.as_bytes(),
        "post" => body,
        "new" => b"create",
        "empty" => return (204, vec![]),
        _ => {
            for (i, c) in value.char_indices() {
                if !c.is_ascii_digit() {
                    return (400, format!("digit at {i}").into_bytes());
                }
                if value[..=i].trim_start_matches('0').len() > 3 {
                    return (400, format!("overflow at {i}").into_bytes());
                }
            }
            match value.parse::<u16>().unwrap() {
                1 => b"copper".as_slice(),
                2 => b"silver",
                3 => b"gold",
                _ => return (404, b"missing".to_vec()),
            }
        }
    };
    (200, answer.to_vec())
}

fn trace(mut data: &[u8], limit: u8) -> Answer {
    let mut counts = std::collections::HashMap::new();
    let mut trace = String::new();
    let mut seen = 0;
    while !data.is_empty() {
        let diag = inspect(3, 0, data)?;
        let meta = std::str::from_utf8(diag.split(|b| *b == 10).next().unwrap()).unwrap();
        let end = meta.split(' ').next().unwrap().parse::<usize>().unwrap();
        let size = meta.split(' ').last().unwrap().parse::<usize>().unwrap();
        let line = std::str::from_utf8(&data[..end - size]).unwrap();
        let mut parts = line.split(' ');
        let (name, value) = route(parts.next().unwrap(), parts.next().unwrap(), false)?;
        let count = counts.entry(name).or_insert(0);
        seen += 1;
        if size > limit as usize {
            trace += &format!("count {seen} limit {name} {count} 413\n");
        } else {
            *count += 1;
            let code = handle(name, value, &data[end - size..end]).0;
            trace += &format!("count {seen} limit {name} {count} handle {code}\n");
        }
        data = &data[end..];
    }
    Ok(trace.into_bytes())
}

fn status(n: u16) -> &'static str {
    match n {
        200 => "OK",
        204 => "No Content",
        400 => "Bad Request",
        404 => "Not Found",
        405 => "Method Not Allowed",
        413 => "Content Too Large",
        414 => "URI Too Long",
        417 => "Expectation Failed",
        431 => "Request Header Fields Too Large",
        505 => "HTTP Version Not Supported",
        _ => panic!(),
    }
}
fn response(code: u16, bytes: &[u8], head: bool, close: bool) -> Vec<u8> {
    let mut text = format!("HTTP/1.1 {code} {}\r\n", status(code));
    if code != 204 {
        text += &format!(
            "Content-Length: {}\r\nContent-Type: application/octet-stream\r\n",
            bytes.len()
        );
    }
    text += if close {
        "Connection: close\r\n\r\n"
    } else {
        "Connection: keep-alive\r\n\r\n"
    };
    let mut wire = text.into_bytes();
    if !head && code != 204 {
        wire.extend(bytes)
    }
    wire
}
fn single(data: &[u8], last: bool) -> Result<(Vec<u8>, usize, bool), u16> {
    let diag = inspect(3, 0, data)?;
    let i = diag.iter().position(|&x| x == 10).unwrap();
    let meta: Vec<_> = std::str::from_utf8(&diag[..i])
        .unwrap()
        .split(' ')
        .collect();
    let end = meta[0].parse::<usize>().unwrap();
    let close = meta[1] == "true" || last;
    let size = meta[2].parse::<usize>().unwrap();
    let mut fields = std::str::from_utf8(data.split(|&x| x == 13).next().unwrap())
        .unwrap()
        .split(' ');
    let verb = fields.next().unwrap();
    let path = fields.next().unwrap();
    let (code, payload) = match route(verb, path, false) {
        Err(e) => (e, status(e).as_bytes().to_vec()),
        Ok(_) if size > 1024 => (413, status(413).as_bytes().to_vec()),
        Ok((name, param)) => handle(name, param, &diag[i + 1..i + 1 + size]),
    };
    let mut bytes = response(code, &payload, verb == "HEAD", close);
    if code == 405 {
        let at = bytes.windows(11).position(|x| x == b"Connection:").unwrap();
        let allow = if path.starts_with("/echo/") {
            "GET, HEAD, POST"
        } else {
            "GET, HEAD"
        };
        bytes.splice(at..at, format!("Allow: {allow}\r\n").bytes());
    }
    Ok((bytes, end, close))
}

fn pipeline(mut input: &[u8], budget: usize) -> Answer {
    let mut wire = vec![];
    let mut closed = budget == 0;
    let mut count = 0;
    while !input.is_empty() && !closed {
        match single(input, count + 1 == budget) {
            Ok((out, used, close)) => {
                wire.extend(out);
                count += 1;
                closed = close;
                input = &input[used..];
            }
            Err(code) => {
                wire.extend(response(
                    code,
                    status(code).as_bytes(),
                    input.starts_with(b"HEAD "),
                    true,
                ));
                closed = true;
            }
        }
    }
    let mut result = format!("{count} {closed} {}\n", wire.len()).into_bytes();
    result.extend(wire);
    result.extend(input);
    Ok(result)
}

fn origin(path: &str) -> bool {
    if !path.starts_with('/') {
        return false;
    }
    let mut bytes = path.bytes();
    while let Some(c) = bytes.next() {
        if c == b'%' {
            if !(0..2).all(|_| bytes.next().is_some_and(|d| d.is_ascii_hexdigit())) {
                return false;
            }
        } else if !(c.is_ascii_alphanumeric() || b"-._~!$&'()*+,;=:@/?".contains(&c)) {
            return false;
        }
    }
    true
}

fn host(authority: &str) -> bool {
    if authority.starts_with('[') {
        return authority.parse::<std::net::SocketAddrV6>().is_ok()
            || authority
                .strip_prefix('[')
                .and_then(|s| s.strip_suffix(']'))
                .is_some_and(|s| s.parse::<std::net::Ipv6Addr>().is_ok());
    }
    let name = if let Some((name, port)) = authority.split_once(':') {
        if !port.bytes().all(|b| b.is_ascii_digit()) || port.parse::<u16>().is_err() {
            return false;
        }
        name
    } else {
        authority
    };
    name.strip_suffix('.').unwrap_or(name).split('.').all(|s| {
        (1..=63).contains(&s.len())
            && !s.starts_with('-')
            && !s.ends_with('-')
            && s.bytes().all(|b| b == 45 || b.is_ascii_alphanumeric())
    })
}
