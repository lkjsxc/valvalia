use std::io::{self,Read,Write};
type Answer = Result<Vec<u8>,u16>;
fn inspect(stage:u8, option:u8, data:&[u8])->Answer {
    let i=data.iter().position(|b|matches!(b,10|13)).unwrap_or(data.len());
    if i>256 {return Err(414)}
    if data.get(i..i+2)!=Some(b"\r\n"){return Err(400)}
    let line=std::str::from_utf8(&data[..i]).map_err(|_|400u16)?;
    let fields:Vec<_>=line.split(' ').collect();
    let [method,target,version]=fields[..] else{return Err(400)};
    if method.is_empty() || !method.bytes().all(|x|x.is_ascii_alphanumeric()||b"!#$%&'*+-.^_`|~".contains(&x))
        || !target.starts_with('/') || target.bytes().any(|x|!(33..127).contains(&x)||x==35){return Err(400)}
    if version!="HTTP/1.1"{return Err(505)}
    let end=i+2;
    if stage >= 2 {
        let mut rest=&data[end..];
        let mut headers=Vec::new();
        loop {
            let j=rest.windows(2).position(|w|w==b"\r\n").ok_or(400u16)?;
            if j>128 || data.len()-rest.len()+j+2-end>512 {return Err(431)}
            let text=std::str::from_utf8(&rest[..j]).map_err(|_|400u16)?;
            rest=&rest[j+2..];
            if text.is_empty(){break}
            if headers.len()==8{return Err(431)}
            let (name,val)=text.split_once(':').ok_or(400u16)?;
            if name.is_empty() || !name.bytes().all(|x|x.is_ascii_alphanumeric()||b"!#$%&'*+-.^_`|~".contains(&x)) ||
                !val.bytes().all(|x| x==9||(32..127).contains(&x)){return Err(400)}
            headers.push((name.to_ascii_lowercase(), val.trim()));
        }
        let hosts:Vec<_>=headers.iter().filter(|p|p.0=="host").map(|p|p.1).collect();
        if hosts.len()!=1 || hosts[0].is_empty() || hosts[0].contains([' ', ',', '\t']){return Err(400)}
        return Ok(headers.iter().map(|(k,v)|format!("{k}:{v}\n")).collect::<String>().into_bytes())
    }
    Ok(format!("{end} {method} {target}").into_bytes())
}
fn main(){
    let mut all=vec![];
    io::stdin().read_to_end(&mut all).unwrap();
    let mut out=io::stdout().lock();
    let mut buf=&all[..];
    while !buf.is_empty(){
        let n=u16::from_be_bytes([buf[4],buf[5]])as usize;
        let bytes=inspect(buf[0],buf[1],&buf[6..6+n]).unwrap_or_else(|e|e.to_string().into_bytes());
        out.write_all(&(bytes.len()as u16).to_be_bytes()).unwrap();
        out.write_all(&bytes).unwrap();
        buf=&buf[6+n..];
    }
}
