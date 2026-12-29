use super::{apply, number, parse, Event, Stacks};
use std::fmt::Write;

pub fn read<'a>(lines: &[&'a str]) -> Result<(Vec<&'a str>, Vec<Event<'a>>, String), String> {
    if !lines.get(1).is_some_and(|s| s.starts_with("record ")) {
        let (names,events) = parse(lines)?;
        return Ok((names,events,String::new()))
    }
    let (names,mut events) = parse(&lines[..1])?;
    let cfg:Vec<_> = lines[1].split_whitespace().collect();
    if cfg.len()!=2 {return Err("error 2 2 record".into());}
    let id = number(cfg[1]).ok_or("error 2 2 number")?;
    let mut state: Stacks = Default::default();
    let mut answer = String::new();
    let mut seq = 1;
    let mut row = 2;
    while row < lines.len() {
        let header: Vec<_> = lines[row].split_whitespace().collect();
        if header.len()!=3 || header[0] != "batch" {return Err(format!("error {} 1 batch",row+1));}
        let tag = number(header[1]).ok_or_else(|| format!("error {} 2 number",row+1))?;
        let n = number(header[2]).ok_or_else(|| format!("error {} 3 number",row+1))?;
        row+=1;
        let mut group = vec![lines[0]];
        while row < lines.len() && !lines[row].starts_with("batch ") {
            group.push(lines[row]);
            row+=1;
        }
        let start = events.len()+1;
        let mut attempt = || -> Result<(),(usize,&str)> {
            if tag!=id {return Err((start,"recording"));}
            if n!=seq {return Err((start,"sequence"));}
            if events.len()+group.len()-1 > 4096 {return Err((start,"limit"));}
            let mut proposed = state.clone();
            let mut data = Vec::new();
            for &text in &group[1..] {
                let pos = start + data.len();
                let (_, single) = parse(&[lines[0],text]).map_err(|_| (pos,"event"))?;
                let mut e = single[0];
                e.id = pos;
                data.push(e);
                if let Err(why) = apply(&mut proposed,e) {
                    return Err((e.id, if why.ends_with("empty") {"empty"}
                       else if why.ends_with("depth") {"depth"} else {"live"}));
                }
            }
            state = proposed;
            events.extend(data);
            seq+=1;
            Ok(())
        };
        match attempt() {
            Ok(()) => writeln!(answer,"accepted {n} {}",events.len()).unwrap(),
            Err((at,why)) => writeln!(answer,"rejected {n} {at} {why}").unwrap(),
        }
    }
    Ok((names,events,answer))
}
