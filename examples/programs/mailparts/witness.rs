use std::io::{self, Read};
type Answer<T> = Result<T, String>;

fn fail<T>(code: &str, at: usize) -> Answer<T> {
    Err(format!("error {code} {at}\n"))
}

struct Head {
    body: usize,
    media: String,
    transfer: String,
}

fn header(raw: &[u8], mut pos: usize) -> Answer<Head> {
    let mut fields = std::collections::HashSet::new();
    let mut h = Head {body: 0, media: "text/plain".into(), transfer: "7bit".into()};
    loop {
        let start = pos;
        while !raw[pos..].starts_with(b"\r\n") {
            if pos == raw.len() { return fail("headers", pos); }
            if pos - start == 998 { return fail("line", pos); }
            if !(32..=126).contains(&raw[pos]) { return fail("ascii", pos); }
            pos += 1;
        }
        let line = std::str::from_utf8(&raw[start..pos]).unwrap();
        pos += 2;
        if line.is_empty() { h.body = pos; return Ok(h); }
        if line.starts_with(' ') { return fail("fold", start); }
        let Some((k,v)) = line.split_once(':') else { return fail("field", start); };
        if k.is_empty() || !k.bytes().all(|c| c.is_ascii_alphanumeric() || c == 45) {
            return fail("field", start);
        }
        let k = k.to_ascii_lowercase();
        if !matches!(k.as_str(),"content-type"|"content-transfer-encoding"|"content-disposition") {continue}
        if !fields.insert(k.clone()) {return fail("duplicate",start)}
        let lower = v.trim().to_ascii_lowercase();
        match k.as_str() {
            "content-type" => match lower.as_str() {
                "application/octet-stream" | "text/plain" => h.media = lower,
                _ => return fail("type",start)
            },
            "content-transfer-encoding" if lower != "7bit" => return fail("encoding",start),
            "content-disposition" => return fail("disposition",start),
            _ => ()
        }
    }
}

fn run(raw: &[u8], cmd: &str) -> Answer<String> {
    if raw.len()>65536 {return fail("message-size",65536)}
    let h=header(raw,0)?;
    if cmd=="headers" {
        return Ok(format!("headers 0..{} {} {}\n",h.body,h.media,h.transfer))
    }
    fail("command",0)
}

fn main(){
    let mut input=Vec::new();
    io::stdin().read_to_end(&mut input).unwrap();
    let mut raw=&input[..];
    let cmd=std::env::args().nth(1).unwrap_or_else(||"headers".into());
    if cmd!="batch" { print!("{}",run(raw,&cmd).unwrap_or_else(|e|e));return }
    while !raw.is_empty(){
        let i=raw.iter().position(|b|*b==10).unwrap();
        let (n,mode)=std::str::from_utf8(&raw[..i]).unwrap().split_once(' ').unwrap();
        let (item,rest)=raw[i+1..].split_at(n.parse().unwrap());
        print!("{}.\n",run(item,mode).unwrap_or_else(|e|e));
        raw=rest;
    }
}
